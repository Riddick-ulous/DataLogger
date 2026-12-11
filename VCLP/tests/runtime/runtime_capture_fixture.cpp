#include <thread>
#include <bit>
#include <chrono>
#include "core/lifecycle/host.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/scheduler/host.hpp"
#include "generated_runtime_bindings.hpp"
#include "services/capture/committed.hpp"

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <iomanip>
#include <iostream>

extern "C" const vclp_app_desc_v1_t* replacement_app(void);

extern "C" vclp_status_t fanout_step(vclp_ctx_t*);

extern "C" vclp_status_t lookup_cost_step(vclp_ctx_t*);
extern "C" vclp_status_t lookup_cost_baseline(vclp_ctx_t*);
extern "C" double lookup_cost_checksum(void);

extern "C" vclp_status_t paced_fanout_step(vclp_ctx_t*);
extern "C" vclp_status_t paced_capacity_step(vclp_ctx_t*);

static void check(bool result) { if (!result) std::abort(); }

static void export_batch(std::span<const vclp::runtime::Output> values,
                         const vclp::runtime::CommitIdentity& identity) {
    for (const auto& output : values) {
        for (auto byte : identity.source.boot)
            std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
        const auto& v = output.value;
        std::cout << std::dec << ',' << unsigned(identity.source.node) << ','
                  << unsigned(identity.source.core) << ',' << identity.source.task << ','
                  << identity.source.time_domain << ',' << identity.release_sequence << ','
                  << identity.commit_sequence << ',' << identity.dispatch_ns << ','
                  << identity.generation << ',' << identity.capture_dropped_before << ',' << output.slot << ',' << v.bits << ','
                  << v.source_ns << ',' << v.source_seq << ',' << v.epoch << ','
                  << unsigned(v.quality) << ',' << unsigned(v.type) << '\n';
    }
}

// Host-only capacity and publication profile. Each release passes through
// the same native ABI, StoreReceiver and nonblocking Capture queue as the
// normal runtime fixture.
static int run_fanout(bool export_rows) {
    using namespace vclp::runtime;
    using std::chrono::steady_clock;
    constexpr unsigned channels = 32768, fanout = 512;
    const unsigned releases = export_rows ? 20 : 2000;
    vclp::signal_store::Store store(channels);
    for (unsigned slot = 0; slot < channels; ++slot)
        check(store.configure(slot, slot ? 2 : 1, 5));
    check(store.publish(channels - 1, 2, {.bits = 32768, .source_seq = 1,
                                        .generation = 3, .quality = 1, .type = 5}));
    std::vector<Binding> bindings;
    for (unsigned slot = 0; slot <= fanout; ++slot)
        bindings.push_back({0x30000 + slot, 5, slot == 0, slot != 0});
    BatchRing ring(2, fanout);
    const SourceIdentity source{{1}, 10, 1, 0, 9};
    HostContext context(3, bindings, store, ring, {.inputs = 1, .outputs = fanout,
                                                  .attempts = fanout}, source);
    StoreReceiver receiver(store, ring, 2, 3, source);
    vclp::capture::CommittedQueue capture(2, fanout);
    std::size_t recorded = 0;
    std::vector<double> durations;
    durations.reserve(releases);
    const auto start = steady_clock::now();
    for (unsigned seq = 1; seq <= releases; ++seq) {
        const auto begin = steady_clock::now();
        check(store.publish(0, 1, {.bits = seq, .source_ns = seq, .source_seq = seq,
                                  .generation = 3, .quality = 1, .type = 5}));
        check(context.invoke(fanout_step, Phase::step, seq) == VCLP_OK);
        check(receiver.receive_commit([&](auto values, const auto& id) noexcept {
            capture.submit(values, id);
        }) == VCLP_OK);
        check(capture.receive([&](auto rows, const auto& id) {
            check(rows.size() == fanout && id.commit_sequence == seq);
            check(rows.front().value.bits == seq + 1 && rows.back().value.bits == seq + fanout);
            recorded += rows.size();
            if (export_rows) export_batch(rows, id);
        }));
        durations.push_back(std::chrono::duration<double, std::micro>(steady_clock::now() - begin).count());
    }
    const auto elapsed = std::chrono::duration<double>(steady_clock::now() - start).count();
    std::sort(durations.begin(), durations.end());
    auto& report = export_rows ? std::cerr : std::cout;
    report << "{\"store_slots\":" << channels << ",\"native_releases\":" << releases
              << ",\"values_drained\":" << recorded << ",\"capture_rejected\":" << capture.rejected()
              << ",\"seconds\":" << elapsed << ",\"values_per_second\":" << recorded / elapsed
              << ",\"release_p50_us\":" << durations[releases / 2]
              << ",\"release_p99_us\":" << durations[releases * 99 / 100]
              << ",\"release_max_us\":" << durations.back() << "}\n";
    return 0;
}

// Host fixture pipe protocol. Little endian, independent of the native ABI
// layout. The batch header and values preserve the committed metadata.
template<class Integer>
static void encode_le(auto& buffer, std::size_t& offset, Integer value) {
    for (unsigned i = 0; i < sizeof(value); ++i) {
        buffer[offset++] = static_cast<char>(value & 0xff);
        value >>= 8;
    }
}

static int paced_fanout(unsigned hz, unsigned seconds, unsigned recording_depth = 0,
                        std::FILE* second_origin = nullptr, unsigned second_interval = 1,
                        bool capacity = false) {
    using namespace vclp::runtime;
    using Clock = std::chrono::steady_clock;
    using Ns = std::chrono::nanoseconds;
    constexpr unsigned max_tasks = 2;
    const unsigned fanout = capacity ? 32768 : 512;
    const unsigned tasks = capacity ? 1 : max_tasks;
    const auto step = capacity ? paced_capacity_step : paced_fanout_step;
    const auto initialization = Clock::now();
    check(hz >= 1 && hz <= 2000 && seconds >= 1 && seconds <= 60);
    vclp::signal_store::Store store(fanout * tasks + 1);
    check(store.configure(0, 1, 7));
    BatchRing ring0(2, fanout), ring1(2, capacity ? 1 : fanout);
    std::array<BatchRing*, max_tasks> rings{&ring0, &ring1};
    std::array<std::unique_ptr<HostContext>, max_tasks> contexts;
    std::array<std::unique_ptr<StoreReceiver>, max_tasks> receivers;
    vclp::capture::CommittedQueue capture(recording_depth ? recording_depth : 2, fanout);
    for (unsigned task = 0; task < tasks; ++task) {
        const unsigned first = task * fanout + 1;
        std::vector<Binding> bindings(first + fanout);
        bindings[0] = {0x30000, 7, true, false};
        for (unsigned slot = first; slot < first + fanout; ++slot) {
            check(store.configure(slot, 2, 5));
            bindings[slot] = {0x30000 + slot, 5, false, true};
        }
        SourceIdentity source{{1}, 10, 1, static_cast<std::uint8_t>(task), 9 + task};
        contexts[task] = std::make_unique<HostContext>(3, std::move(bindings), store, *rings[task],
            TaskLimits{.inputs = 1, .outputs = fanout, .attempts = fanout}, source);
        receivers[task] = std::make_unique<StoreReceiver>(store, *rings[task], 2, 3, source);
    }
    std::unique_ptr<vclp::capture::CommittedQueue> second_queue;
    if (second_origin)
        second_queue = std::make_unique<vclp::capture::CommittedQueue>(recording_depth, fanout);
    std::vector<double> latency;
    latency.reserve(hz * seconds * tasks);
    double native_s = 0, receiver_s = 0, export_s = 0;
    const auto elapsed = [](auto a, auto b) { return std::chrono::duration<double>(b - a).count(); };
    std::array<std::vector<char>, max_tasks> packets;
    for (unsigned task = 0; task < tasks; ++task) packets[task].resize(91 + fanout * 28);
    const auto export_commit = [&](auto rows, const auto& id, std::FILE* stream, unsigned origin) {
        auto& packet = packets[origin];
        std::size_t offset = 0;
        for (auto byte : id.source.boot) encode_le(packet, offset, byte);
        encode_le(packet, offset, id.source.node);
        encode_le(packet, offset, id.source.core);
        encode_le(packet, offset, id.source.task);
        encode_le(packet, offset, id.source.time_domain);
        encode_le(packet, offset, id.release_sequence);
        encode_le(packet, offset, id.commit_sequence);
        encode_le(packet, offset, id.dispatch_ns);
        encode_le(packet, offset, id.generation);
        encode_le(packet, offset, id.capture_dropped_before);
        encode_le(packet, offset, static_cast<std::uint16_t>(rows.size()));
        encode_le(packet, offset, std::uint8_t(id.parameter_revision.has_value()));
        for (auto byte : id.parameter_revision.value_or(ParameterRevision{}))
            encode_le(packet, offset, byte);
        for (const auto& row : rows) {
            const auto& v = row.value;
            encode_le(packet, offset, row.slot);
            encode_le(packet, offset, v.bits);
            encode_le(packet, offset, v.source_ns);
            encode_le(packet, offset, v.source_seq);
            encode_le(packet, offset, v.epoch);
            encode_le(packet, offset, v.quality);
            encode_le(packet, offset, v.type);
        }
        return std::fwrite(packet.data(), 1, offset, stream) == offset;
    };
    std::atomic<bool> stop_recording{false};
    std::array<std::thread, max_tasks> recorders;
    std::array<bool, max_tasks> export_ok{true, true};
    std::array<std::uint64_t, max_tasks> exported{};
    std::array<double, max_tasks> export_wall_s{};
    if (recording_depth) {
        // Each origin owns a queue and worker. A stalled pipe cannot hold
        // a slot or the writer thread of the other admitted origin.
        std::signal(SIGPIPE, SIG_IGN);
        const auto start_recorder = [&](unsigned origin, auto& queue, std::FILE* stream) {
            recorders[origin] = std::thread([&, origin, stream] {
                const auto drain = [&](auto rows, const auto& id) {
                    if (!export_ok[origin]) return;
                    const auto begin = Clock::now();
                    export_ok[origin] = export_commit(rows, id, stream, origin);
                    export_wall_s[origin] += elapsed(begin, Clock::now());
                    if (export_ok[origin]) ++exported[origin];
                };
                while (!stop_recording.load(std::memory_order_acquire)) {
                    if (!queue.receive(drain))
                        std::this_thread::sleep_for(std::chrono::microseconds(100));
                }
                while (queue.receive(drain)) {}
                if (std::fflush(stream)) export_ok[origin] = false;
            });
        };
        start_recorder(0, capture, stdout);
        if (second_queue) start_recorder(1, *second_queue, second_origin);
    }
    const auto start = Clock::now();
    for (unsigned seq = 1; seq <= hz * seconds; ++seq) {
        const std::uint64_t time = std::uint64_t(seq - 1) * 1000000000 / hz;
        std::this_thread::sleep_until(start + Ns(time));
        for (unsigned task = 0; task < tasks; ++task) {
            if (task == 1 && (seq - 1) % second_interval) continue;
            const auto begin = Clock::now();
            check(store.publish(0, 1, {.bits = (std::uint64_t(task * fanout + 1) << 32) | seq,
                .source_ns = time, .source_seq = seq * tasks + task, .generation = 3,
                .quality = 1, .type = 7}));
            check(contexts[task]->invoke(step, Phase::step, time) == VCLP_OK);
            const auto published = Clock::now();
            check(receivers[task]->receive_commit([&](auto values, const auto& id) noexcept {
                if (!recording_depth || task == 0) capture.submit(values, id);
                else if (second_queue) second_queue->submit(values, id);
            }) == VCLP_OK);
            const auto received = Clock::now();
            if (!recording_depth) check(capture.receive([&](auto rows, const auto& id) {
                export_ok[0] = export_ok[0] && export_commit(rows, id, stdout, 0);
            }));
            const auto done = Clock::now();
            native_s += elapsed(begin, published);
            receiver_s += elapsed(published, received);
            export_s += elapsed(received, done);
            latency.push_back(elapsed(begin, done) * 1e6);
        }
    }
    const auto wall = elapsed(start, Clock::now());
    if (recording_depth) {
        stop_recording.store(true, std::memory_order_release);
        for (auto& recorder : recorders) if (recorder.joinable()) recorder.join();
    } else {
        if (std::fflush(stdout)) export_ok[0] = false;
    }
    const auto rejected_second = second_queue ? second_queue->rejected() : 0;
    const auto terminal_second = second_queue ? second_queue->terminal_loss_after_drain() : 0;
    const bool exported_ok = export_ok[0] && export_ok[1];
    std::sort(latency.begin(), latency.end());
    std::cerr << "{\"tasks\":" << tasks << ",\"rate_hz_per_task\":" << hz
              << ",\"values_published\":" << (hz * seconds + (tasks == 2 ? (hz * seconds - 1) / second_interval + 1 : 0)) * fanout
              << ",\"runtime_initialization_s\":" << elapsed(initialization, start)
              << ",\"native_wall_s\":" << wall << ",\"capture_rejected\":" << capture.rejected() + rejected_second
              << ",\"recording_depth\":" << recording_depth
              << ",\"terminal_recording_loss\":" << capture.terminal_loss_after_drain() + terminal_second
              << ",\"export_ok\":" << (exported_ok ? "true" : "false")
              << ",\"origin_rejected\":[" << capture.rejected() << ',' << rejected_second << ']'
              << ",\"origin_terminal_loss\":[" << capture.terminal_loss_after_drain() << ',' << terminal_second << ']'
              << ",\"origin_queue_high_water\":[" << capture.high_water_after_drain() << ','
              << (second_queue ? second_queue->high_water_after_drain() : 0) << ']'
              << ",\"origin_exported_commits\":[" << exported[0] << ',' << exported[1] << ']'
              << ",\"origin_export_wall_s\":[" << export_wall_s[0] << ',' << export_wall_s[1] << ']'
              << ",\"scheduled_value_bytes_per_origin\":" << recording_depth * fanout * sizeof(Output)
              << ",\"native_application_and_staging_s\":" << native_s
              << ",\"spsc_store_capture_s\":" << receiver_s
              << (recording_depth ? ",\"producer_post_enqueue_s\":" : ",\"binary_export_and_pipe_s\":")
              << export_s
              << ",\"release_p50_us\":" << latency[latency.size() / 2]
              << ",\"release_p99_us\":" << latency[latency.size() * 99 / 100]
              << ",\"release_max_us\":" << latency.back() << "}\n";
    return !exported_ok || capture.rejected() || rejected_second ? 1 : 0;
}

static int lookup_cost() {
    using namespace vclp::runtime;
    using std::chrono::steady_clock;
    constexpr unsigned n = 64, iterations = 20000;
    constexpr unsigned value_offset = 32 + 16 * n, bytes = value_offset + 8 * n * n;
    std::vector<std::uint64_t> image(bytes / 8);
    image[0] = (std::uint64_t(n) << 32) | 0x20001;
    image[1] = (std::uint64_t(32) << 32) | n;
    image[2] = (std::uint64_t(value_offset) << 32) | (32 + 8 * n);
    image[3] = bytes;
    for (unsigned i = 0; i < n; ++i) {
        image[4 + i] = image[4 + n + i] = std::bit_cast<std::uint64_t>(double(i));
        for (unsigned j = 0; j < n; ++j)
            image[value_offset / 8 + n * i + j] = std::bit_cast<std::uint64_t>(double(i + j));
    }
    vclp::signal_store::Store store(1);
    BatchRing ring(2, 1);
    HostContext context(3, {{.token = 0x30000, .type = 10, .parameter = true,
                             .structured_kind = 2, .max_x = n, .max_y = n}},
                        store, ring, {.outputs = 1});
    const ParameterValue value{0x30000, 10, 0, image};
    check(context.prepare_parameters({}, ParameterRevision{1}, {&value, 1}) == VCLP_OK);
    check(context.activate_parameters() == VCLP_OK);
    std::vector<double> samples;
    samples.reserve(iterations);
    std::vector<double> baseline;
    baseline.reserve(iterations);
    for (unsigned i = 0; i < iterations; ++i) {
        const auto start = steady_clock::now();
        check(context.invoke(lookup_cost_step, Phase::step, i) == VCLP_OK);
        const auto middle = steady_clock::now();
        check(context.invoke(lookup_cost_baseline, Phase::step, i) == VCLP_OK);
        const auto end = steady_clock::now();
        samples.push_back(std::chrono::duration<double, std::nano>(middle - start).count());
        baseline.push_back(std::chrono::duration<double, std::nano>(end - middle).count());
    }
    std::sort(baseline.begin(), baseline.end());
    std::sort(samples.begin(), samples.end());
    std::cout << "{\"axis_length\":" << n << ",\"releases\":" << iterations
              << ",\"lookups_per_release\":16,\"release_p50_ns\":" << samples[iterations / 2]
              << ",\"release_p95_ns\":" << samples[iterations * 95 / 100]
              << ",\"release_p99_ns\":" << samples[iterations * 99 / 100]
              << ",\"release_max_ns\":" << samples.back()
              << ",\"baseline_p50_ns\":" << baseline[iterations / 2]
              << ",\"externally_consumed_checksum\":" << lookup_cost_checksum() << "}\n";
    return 0;
}

int main(int argc, char** argv) {
    if (argc == 3 && std::string_view(argv[1]) == "--live-capacity")
        return paced_fanout(1, std::stoul(argv[2]), 4, nullptr, 1, true);
    if ((argc >= 5 && argc <= 7) && std::string_view(argv[1]) == "--live-recording") {
        const auto depth = std::stoul(argv[4]);
        if (depth < 2 || depth > 1024 || !std::has_single_bit(depth)) return 2;
        if (argc == 5) return paced_fanout(std::stoul(argv[2]), std::stoul(argv[3]), depth);
#if defined(__linux__)
        const int fd = std::stoi(argv[5]);
        if (fd <= 2) return 2;
        const auto close = [](std::FILE* file) { std::fclose(file); };
        std::unique_ptr<std::FILE, decltype(close)> output(fdopen(fd, "wb"), close);
        const auto interval = argc == 7 ? std::stoul(argv[6]) : 1;
        if (output && interval >= 1 && interval <= 2000)
            return paced_fanout(std::stoul(argv[2]), std::stoul(argv[3]), depth, output.get(), interval);
#endif
        return 2;
    }
    if (argc == 4 && std::string_view(argv[1]) == "--paced-fanout")
        return paced_fanout(std::stoul(argv[2]), std::stoul(argv[3]));
    if (argc == 2) {
        const std::string_view mode(argv[1]);
        if (mode == "--lookup-cost") return lookup_cost();
        if (mode == "--fanout" || mode == "--fanout-export") return run_fanout(mode == "--fanout-export");
    }
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    check(store.configure(0, 1, 5) && store.configure(1, 1, 5));
    check(store.publish(0, 1, {.bits = 42, .source_ns = 101001, .source_seq = 1,
                              .epoch = 7, .generation = 3, .quality = 1, .type = 5}));
    const SourceIdentity source{{0x12, 0x34, 0x56}, 10, 1, 0, 9};
    BatchRing ring(2, 2);
    StaticLoader loader;
    const StaticManifest manifest{generated_generation, 3};
    check(!loader.load({generated_generation, 3, 1, 3}, vclp_get_app_v1(),
                       generated_bindings, store, ring, {.outputs = 2}, source));
    check(loader.load(manifest, vclp_get_app_v1(), generated_bindings, store,
                      ring, {.outputs = 2}, source));
    auto& app = loader.app();
    check(app.init() == VCLP_OK && app.start() == VCLP_OK);
    StoreReceiver receiver(store, ring, 1, 3, source);
    vclp::capture::CommittedQueue capture(1, 2);
    vclp::scheduler::HostScheduler scheduler;
    scheduler.add({9, 0, 1, 500, 0, 300, 100, nullptr,
                   reinterpret_cast<vclp_ctx_t*>(&app), nullptr,
                   [](vclp_ctx_t* state, std::uint32_t task, std::uint64_t start, bool commit) noexcept {
                       return reinterpret_cast<vclp::lifecycle::HostApp*>(state)->step(task, start, commit);
                   }});
    const auto observe = [&](auto values, const CommitIdentity& identity) noexcept {
        capture.submit(values, identity);
    };
    check(scheduler.run_until(0).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK);
    // This release stages a value, then misses its commit deadline.
    check(app.step(9, 250, false) == VCLP_TIMEOUT);
    check(receiver.receive_commit(observe) == VCLP_NOT_FOUND);
    check(scheduler.run_until(500).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK && capture.rejected() == 1);
    check(capture.receive(export_batch));
    check(scheduler.run_until(1000).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK && capture.receive(export_batch));
    check(loader.unload() == VCLP_BUSY);
    StaticLoader candidate;
    auto next = std::vector<Binding>(std::begin(generated_bindings), std::end(generated_bindings));
    for (auto& binding : next) binding.token += 1U << 16;
    BatchRing next_ring(2, 2);
    check(!candidate.load({4, 4, 1, 3}, replacement_app(), next, store, next_ring,
                          {.outputs = 2}, source));
    check(loader.app().state() == vclp::lifecycle::State::running);
    check(candidate.load({4, 4, 1, 2, sizeof(vclp_api_v1_t)}, replacement_app(),
                         next, store, next_ring, {.outputs = 2}, source));
    check(loader.replace_at_boundary(candidate) == VCLP_OK);
    check(loader.app().step(9, 1500) == VCLP_OK);
    check(next_ring.consume_commit([](auto values, const auto& id) {
        check(id.generation == 4 && values.size() == 1 && values[0].value.bits == 128);
    }));
    check(loader.app().stop() == VCLP_OK && loader.app().shutdown() == VCLP_OK &&
          loader.unload() == VCLP_OK);
    check(!loader.load(manifest, vclp_get_app_v1(), generated_bindings, store,
                       ring, {.outputs = 2}, source));
}
