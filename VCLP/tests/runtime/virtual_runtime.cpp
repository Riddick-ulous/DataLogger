#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "generated_virtual_bindings.hpp"
#include "services/capture/committed.hpp"
#include "services/capture/host_profile_b.hpp"
#include "services/capture/host_lookup_capture.hpp"
#include "services/capture/host_raw_can.hpp"
#include <csignal>

#include <algorithm>
#include <charconv>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <string>
#include <source_location>

using namespace vclp::runtime;
extern "C" vclp_status_t virtual_slow_step(vclp_ctx_t*);

static void check(bool result, std::source_location location = std::source_location::current()) {
    if (!result) {
        std::cerr << location.file_name() << ":" << location.line() << "\n";
        std::abort();
    }
}

static bool hex_bytes(std::string_view text, std::span<std::uint8_t> bytes) {
    if (text.size() != bytes.size() * 2) return false;
    for (auto& byte : bytes) {
        unsigned value = 0;
        const auto result = std::from_chars(text.data(), text.data() + 2, value, 16);
        if (result.ec != std::errc{} || result.ptr != text.data() + 2) return false;
        byte = value;
        text.remove_prefix(2);
    }
    return true;
}

static void export_batch(std::span<const Output> values, const CommitIdentity& id) {
    for (const auto& output : values) {
        std::cout << "data ";
        for (auto byte : id.source.boot)
            std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
        const auto& v = output.value;
        std::cout << std::dec << ',' << unsigned(id.source.node) << ',' << unsigned(id.source.core)
                  << ',' << id.source.task << ',' << id.source.time_domain << ','
                  << id.release_sequence << ',' << id.commit_sequence << ',' << id.dispatch_ns << ','
                  << id.generation << ',' << id.capture_dropped_before << ',' << output.slot << ','
                  << v.bits << ',' << v.source_ns << ',' << v.source_seq << ',' << v.epoch << ','
                  << unsigned(v.quality) << ',' << unsigned(v.type);
        if (id.parameter_revision) {
            std::cout << ';';
            for (auto byte : *id.parameter_revision)
                std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
        }
        std::cout << std::dec << '\n';
    }
}

// A boot boundary resets the native context and rebinds the admitted source
// before the process accepts the next frame.
extern "C" const vclp_app_desc_v1_t* virtual_peer_group_app(void);

extern "C" const vclp_app_desc_v1_t* virtual_state_app(void);
extern "C" std::uint64_t virtual_state_read(void);
extern "C" void virtual_state_restore(std::uint64_t);

static void run_boot(std::string_view boot_hex, bool trace, bool group_mode, bool state_mode) {
    using namespace vclp::can;
    SourceIdentity source{{}, 10, 1, 0, 9};
    check(hex_bytes(boot_hex, source.boot));
    vclp::signal_store::Store store(std::max(std::size(generated_bindings), std::size_t((slow_output.token & 0xFFFF) + 1)));
    check(store.configure(0, 1, 10) && store.configure(1, 2, 10));
    static_assert(peer_secondary_slot == 0x405);
    check(store.configure(peer_secondary_slot, 1, 10));
    const auto* descriptor = state_mode ? virtual_state_app()
                             : (group_mode ? virtual_peer_group_app() : vclp_get_app_v1());
    for (unsigned slot = 5; slot < std::size(generated_bindings); ++slot)
        if (generated_bindings[slot].writable) check(store.configure(slot, 2, generated_bindings[slot].type));
    auto routes = std::array{make_route_0(store), make_route_1(store),
                             make_route_2(store), make_route_3(store)};
    BatchRing ring(2, 1024);
    StaticLoader loader;
    check(loader.load_initialized({generated_generation, 3, 1, 2, sizeof(vclp_api_v1_t)},
                                  descriptor, generated_bindings, store, ring,
                                  {.outputs = 1024, .attempts = 1024, .trace_records = trace ? 8U : 0U},
                                  source, initial_revision, {}) == VCLP_INVALID);
    check(loader.load_initialized({generated_generation, 3, 1, 2, sizeof(vclp_api_v1_t)},
                                  descriptor, generated_bindings, store, ring,
                                  {.outputs = 1024, .attempts = 1024, .trace_records = trace ? 8U : 0U},
                                  source, initial_revision, initial_parameters) == VCLP_OK);
    auto& app = loader.app();
    check(app.init() == VCLP_OK && app.start() == VCLP_OK);
    auto slow_source = source;
    slow_source.core = 1;
    slow_source.task = 10;
    const auto slow_slot = slow_output.token & 0xFFFF;
    check(store.configure(slow_slot, 3, slow_output.type));
    std::vector<Binding> slow_bindings(slow_slot + 1);
    slow_bindings[0] = generated_bindings[0];
    slow_bindings[slow_slot] = slow_output;
    BatchRing slow_ring(2, 1);
    HostContext slow(generated_generation, std::move(slow_bindings), store, slow_ring,
                     {.outputs = 1}, slow_source);
    StoreReceiver slow_receiver(store, slow_ring, 3, generated_generation, slow_source);
    unsigned release_count = 0;
    StoreReceiver receiver(store, ring, 2, 3, source);
    vclp::capture::CommittedQueue capture(1, 1);
    constexpr std::size_t measurement_limit = 128;
    std::array<unsigned, measurement_limit> measurement_slots{};
    std::array<Output, measurement_limit> measurement_values{};
    std::size_t measurement_count = 0;
    vclp::capture::CommittedQueue measurements(2, measurement_limit);
    const auto observe_measurements = [&](std::span<const Output> values, const CommitIdentity& id) noexcept {
        if (measurement_count == 0) return;
        const auto slots = std::span(measurement_slots).first(measurement_count);
        std::size_t count = 0;
        for (const auto& value : values)
            if (std::binary_search(slots.begin(), slots.end(), value.slot)) measurement_values[count++] = value;
        if (count != 0) measurements.submit(std::span(measurement_values).first(count), id);
    };
#if defined(__linux__)
    std::array<vclp::capture::HostProfileB, 4> recordings;
    std::array<vclp::capture::HostLookupCapture, 2> lookup_recorders;
    vclp::capture::HostRawCan raw_recording;
#endif
    BatchRing mirror_ring(1, 2);
    StoreReceiver mirror(store, mirror_ring, 1, generated_generation);
    SourceIdentity mirror_source{};
    bool mirror_valid = false;
    bool use_can = false, use_peer = false;
    std::array<std::uint64_t, 4> ingress_count{};
    vclp_status_t last_release = VCLP_NOT_FOUND;
#if defined(__linux__)
    std::array<bool, 4> periodic_capture{};
#endif
    const auto release = [&](std::uint64_t time, bool deadline_met, bool allow_empty = false) {
        const auto status = last_release = app.step(9, time, deadline_met);
        if (status == VCLP_OK) {
            const auto received = receiver.receive_commit([&](auto values, const auto& id) noexcept {
                for (const auto& value : values)
                    if (value.slot == 1) capture.submit({&value, 1}, id);
                observe_measurements(values, id);
#if defined(__linux__)
                for (auto& recording : recordings) recording.observe(values, id);
                lookup_recorders[0].publish(loader.lookup_observations(), id, status, false);
                lookup_recorders[1].publish(loader.lookup_observations(), id, status, true);
#endif
            });
            check(received == VCLP_OK || (allow_empty && received == VCLP_NOT_FOUND));
            if (received == VCLP_OK) {
                if (release_count++ % 2 == 0) {
                    check(slow.invoke(virtual_slow_step, Phase::step, time) == VCLP_OK);
                    check(slow_receiver.receive_commit([&](auto values, const auto& id) noexcept {
                        observe_measurements(values, id);
#if defined(__linux__)
                        for (auto& recording : recordings) recording.observe(values, id);
#endif
                    }) == VCLP_OK);
                }
#if defined(__linux__)
                for (std::size_t group = 0; group < recordings.size(); ++group)
                    if (!periodic_capture[group]) recordings[group].sample(time);
#endif
            }
        }
        return status;
    };
    std::uint64_t stimulation_id = 0;
    unsigned action;
    while (std::cin >> action) {
        if (action == 3) break;
        // The serialized host owner is outside app dispatch here. The
        // fixture exports only the declared scalar, never app memory.
        if (state_mode && action == 30) {
            std::cout << "state " << virtual_state_read() << '\n' << std::flush;
            continue;
        }
        if (state_mode && action == 31) {
            std::uint64_t value;
            check(bool(std::cin >> value));
            check(app.stop() == VCLP_OK);
            virtual_state_restore(value);
            check(app.start() == VCLP_OK);
            std::cout << "state restored\n" << std::flush;
            continue;
        }
        if (action == 34) {
            vclp::signal_store::Replacement replacement{};
            check(bool(std::cin >> replacement.source_id >> replacement.value.source_ns
                                >> replacement.valid_until_ns >> replacement.value.bits));
            replacement.value.type = 10;
            replacement.value.quality = vclp::signal_store::kQualityValid;
            check(!replacement.source_id || (replacement.value.source_ns <= replacement.valid_until_ns &&
                  std::isfinite(std::bit_cast<double>(replacement.value.bits))));
            stimulation_id = replacement.source_id;
            check(loader.select_input(0, stimulation_id ? std::optional{replacement} : std::nullopt));
            std::cout << "stimulation selected\n" << std::flush;
            continue;
        }
        if (action == 2) {
            capture.receive(export_batch);
            std::cout << "drained\n" << std::flush;
            continue;
        }
        if (action == 32) {
            // Host-only, owner-serialized selector for the existing Store receiver.
            check(bool(std::cin >> measurement_count) && measurement_count <= measurement_limit);
            for (std::size_t i = 0; i < measurement_count; ++i) {
                unsigned slot;
                check(bool(std::cin >> slot) && (slot == slow_slot ||
                      (slot < std::size(generated_bindings) && generated_bindings[slot].writable)) &&
                      (i == 0 || slot > measurement_slots[i - 1]));
                measurement_slots[i] = slot;
            }
            std::cout << "measurement selected\n" << std::flush;
            continue;
        }
        if (action == 33) {
            while (measurements.receive(export_batch)) {}
            std::cout << "measurement drained\n" << std::flush;
            continue;
        }
#if defined(__linux__)
        if (action == 12) {
            std::string hex;
            std::uint64_t interval;
            unsigned count, fifo_bytes, coherent, periodic, group, block_count;
            check(bool(std::cin >> group >> hex >> interval >> fifo_bytes >> coherent >> periodic >> block_count >> count) && group < recordings.size() && count > 0 && count <= vclp::capture::HostProfileB::max_channels && fifo_bytes >= 4096 && fifo_bytes <= 65536 &&
                  std::has_single_bit(fifo_bytes) && coherent <= 1 && periodic <= 1 && !(coherent && periodic));
            std::array<vclp::capture::HostProfileB::Binding, vclp::capture::HostProfileB::max_channels> selection{};
            for (unsigned i = 0; i < count; ++i) {
                unsigned slot;
                check(bool(std::cin >> slot));
                if (slot == slow_slot) {
                    selection[i] = {static_cast<std::uint16_t>(slot), slow_output.type, 2};
                } else {
                    check(slot < std::size(generated_bindings) && generated_bindings[slot].writable &&
                          !generated_bindings[slot].parameter);
                    selection[i] = {static_cast<std::uint16_t>(slot), generated_bindings[slot].type, 1};
                }
            }

            std::string path(hex.size() / 2, '\0');
            const bool valid = hex.size() <= 8192 &&
                hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                path.find('\0') == std::string::npos;
            periodic_capture[group] = periodic != 0;
            std::cout << "record " << (valid && recordings[group].start(path.c_str(), interval, source, slow_source, generated_generation,
                                                           std::span(selection).first(count), fifo_bytes, coherent != 0, block_count))
                      << '\n' << std::flush;
            continue;
        }
        if (action == 21) {
            std::uint64_t time;
            unsigned group;
            check(bool(std::cin >> group >> time) && group < recordings.size());
            auto& recording = recordings[group];
            const auto prior = recording.accepted + recording.lost;
            if (periodic_capture[group]) recording.sample(time);
            std::cout << "record sampled " << (recording.accepted + recording.lost != prior) << '\n' << std::flush;
            continue;
        }
        if (action == 22 || action == 23) {
            unsigned kind;
            check(bool(std::cin >> kind) && (kind == 3 || kind == 4));
            auto& diagnostic = lookup_recorders[kind - 3];
            if (action == 22) {
                std::string hex;
                check(bool(std::cin >> hex));
                std::string path(hex.size() / 2, '\0');
                const bool valid = trace && hex.size() <= 8192 &&
                    hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                    path.find('\0') == std::string::npos;
                std::cout << "diagnostic " << (valid && diagnostic.start(path.c_str()))
                          << '\n' << std::flush;
            } else {
                diagnostic.stop();
                std::cout << "diagnostic " << diagnostic.accepted << ' ' << diagnostic.lost
                          << '\n' << std::flush;
            }
            continue;
        }
        if (action == 17) {
            std::string hex;
            check(bool(std::cin >> hex));
            std::string path(hex.size() / 2, '\0');
            const bool valid = hex.size() <= 8192 &&
                hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                path.find('\0') == std::string::npos;
            std::cout << "raw " << (valid && raw_recording.start(path.c_str()))
                      << '\n' << std::flush;
            continue;
        }
        if (action == 18) {
            raw_recording.stop();
            std::cout << "raw " << raw_recording.accepted << ' ' << raw_recording.lost << ' ' << raw_recording.terminal_loss() << '\n' << std::flush;
            continue;
        }
        if (action == 13 || action == 14) {
            unsigned group;
            check(bool(std::cin >> group) && group < recordings.size());
            auto& recording = recordings[group];
            if (action == 14) recording.stop();
            std::cout << "record " << recording.accepted << ' ' << recording.lost
                      << ' ' << recording.pending_bytes() << ' ' << recording.pipe_bytes << ' ' << recording.pool_peak() << ' ' << recording.block_bytes << '\n' << std::flush;
            continue;
        }
        if (action == 15) {
            unsigned group;
            std::string hex;
            ParameterRevision revision{};
            check(bool(std::cin >> group >> hex) && group < recordings.size());
            std::cout << "record " << (hex_bytes(hex, revision) && recordings[group].revision(revision))
                      << '\n' << std::flush;
            continue;
        }
#endif
        if (action == 20) {
            std::cout << "core";
            for (auto count : ingress_count) std::cout << ' ' << count;
            std::cout << '\n' << std::flush;
            continue;
        }
        if (action == 11) {
            for (const auto& entry : loader.lookup_observations()) {
                std::cout << "trace " << entry.token << ' ' << entry.ordinal << ' ' << last_release << ' ';
                for (auto byte : std::as_bytes(std::span{&entry.trace, 1}))
                    std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
                std::cout << std::dec << '\n';
            }
            std::cout << "traces " << loader.trace_drops() << '\n' << std::flush;
            continue;
        }
        if (action == 7) {
            std::string base_hex, target_hex;
            ParameterRevision base{}, target{};
            auto gain = initial_parameters[0];
            check(bool(std::cin >> base_hex >> target_hex >> gain.bits));
            check(hex_bytes(base_hex, base) && hex_bytes(target_hex, target));
            std::array parameters{gain, initial_parameters[1], initial_parameters[2]};
            std::array<std::vector<std::uint64_t>, 2> images;
            for (std::size_t i = 0; i < images.size(); ++i) {
                unsigned words;
                check(bool(std::cin >> words) && words == parameters[i + 1].image.size());
                images[i].resize(words);
                for (auto& word : images[i]) check(bool(std::cin >> word));
                parameters[i + 1].image = images[i];
            }
            std::cout << "cal " << loader.prepare_parameters(base, target, parameters)
                      << '\n' << std::flush;
            continue;
        }
        if (action == 8 || action == 9) {
            const auto result = action == 8 ? loader.activate_parameters() : loader.abort_parameters();
            std::cout << "cal " << result << '\n' << std::flush;
            continue;
        }
        if (action == 10) {
            const auto revision = loader.parameter_revision();
            check(revision.has_value());
            std::cout << "revision ";
            for (auto byte : *revision)
                std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
            std::cout << std::dec << '\n' << std::flush;
            continue;
        }
        // Fixture-local bridge. ICD-04 admission is handled by the virtual
        // receiver before these typed, already validated fields cross stdin.
        if (action >= 4 && action <= 6) {
            check(!use_can);
            use_peer = true;
            std::uint64_t dispatch_ns;
            check(bool(std::cin >> dispatch_ns));
            if (action == 4) {
                unsigned baseline, quality, node;
                std::string peer_boot;
                std::uint64_t commit;
                const std::uint16_t group[] = {0, peer_secondary_slot};
                std::array<Output, 2> samples{};
                auto& v = samples[0].value;
                v.type = 10;
                v.generation = generated_generation;
                check(bool(std::cin >> baseline >> peer_boot >> node >> commit >> v.source_seq
                                    >> v.epoch >> v.source_ns >> quality >> v.bits));
                check(node > 0 && node <= 255 && quality <= 127 && baseline <= 1);
                SourceIdentity peer{.time_domain = 9, .node = static_cast<std::uint8_t>(node)};
                check(hex_bytes(peer_boot, peer.boot));
                v.quality = quality;
                if (group_mode) {
                    samples[1] = {peer_secondary_slot, v};
                    auto& other = samples[1].value;
                    check(bool(std::cin >> other.source_ns >> quality >> other.bits) && quality <= 127);
                    other.quality = quality;
                }
                const std::size_t count = group_mode ? 2 : 1;
                if (baseline) {
                    check(mirror.install_snapshot(peer, commit, {group, count}, {samples.data(), count}));
                    mirror_source = peer;
                    mirror_valid = true;
                } else {
                    check(mirror_valid && peer == mirror_source);
                    check(mirror_ring.submit({samples.data(), count}, {.source = peer,
                          .commit_sequence = commit, .generation = generated_generation}));
                    check(mirror.receive([](auto) noexcept {}) == VCLP_OK);
                }
            } else if (action == 5 && mirror_valid) {
                const vclp::signal_store::Store::Update invalid{0, 1, {
                    0, 0, 0, 0, 0, generated_generation,
                    vclp::signal_store::kQualitySourceReset, 10}};
                const vclp::signal_store::Store::Update group[] = {
                    invalid, {peer_secondary_slot, 1, invalid.value}};
                check(store.publish_batch({group, group_mode ? 2U : 1U}));
                mirror_valid = false;
            }
            const auto status = release(dispatch_ns, true, true);
            std::cout << "peer " << status << '\n' << std::flush;
            continue;
        }
        check(!use_peer);
        use_can = true;
        check(action == 1 || action == 0 || action == 16 || action == 36 || action == 37);
        Frame frame{.id = 0x321, .length = 8, .extended = false};
        unsigned bus, quality;
        std::string payload, frame_boot;
        check(bool(std::cin >> bus >> frame.sequence >> frame.epoch >> frame.source_ns
                            >> frame.rx_ns >> quality >> frame_boot >> payload));
        unsigned dlc = 8, length = 8, flags = 0;
        if (action == 16 || action == 36 || action == 37) check(bool(std::cin >> frame.id >> dlc >> length >> flags));
        constexpr std::array<unsigned, 16> lengths{0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
        check(bus < routes.size() && quality <= 127 && flags < 32 && dlc < lengths.size() &&
              length == lengths[dlc] && (length <= 8 || (flags & 4)) &&
              (!(flags & 24) || (flags & 4)) &&
              frame.id <= ((flags & 1) ? 0x1fffffffU : 0x7ffU) &&
              (length == 0 ? payload == "-" : hex_bytes(payload, std::span{frame.payload}.first(length))));
        frame.length = length;
        frame.extended = flags & 1;
        std::array<std::uint8_t, 16> decoded_boot;
        check(hex_bytes(frame_boot, decoded_boot));
        if (decoded_boot != source.boot) {
            std::cout << "rx 4\n" << std::flush;  // stale boot
            continue;
        }
        frame.bus = bus;
        frame.quality = quality;
        if (!(flags & 2)) ++ingress_count[bus];
#if defined(__linux__)
        raw_recording.publish(frame, decoded_boot, dlc, flags);
#endif
        const auto outcome = action == 37 ? Result::unmatched : routes[bus].decode(frame);
        std::cout << "rx " << static_cast<unsigned>(outcome) << '\n' << std::flush;
        if (outcome != Result::decoded || action == 16) continue;
        check(release(frame.rx_ns, action != 0) == (action == 0 ? VCLP_TIMEOUT : VCLP_OK));
        if (action == 36) {
            vclp::signal_store::Value original;
            check(store.read(0, original));
            std::cout << "original " << original.bits << ' ' << original.source_ns << ' '
                      << unsigned(original.quality) << ' ' << stimulation_id << '\n' << std::flush;
        }
    }
    while (capture.receive(export_batch)) {}
    std::cout << "terminal " << capture.terminal_loss_after_drain() << '\n' << std::flush;
    check(app.stop() == VCLP_OK && app.shutdown() == VCLP_OK && loader.unload() == VCLP_OK);
}


int main(int argc, char** argv) {
#if defined(__linux__)
    std::signal(SIGPIPE, SIG_IGN);
#endif
    const bool trace = argc == 2 && std::string_view(argv[1]) == "--calibration-trace";
    std::string boot_hex;
    const bool group_mode = argc == 2 && std::string_view(argv[1]) == "--peer-group";
    const bool state_mode = argc == 2 && std::string_view(argv[1]) == "--state-fixture";
    while (std::cin >> boot_hex) run_boot(boot_hex, trace, group_mode, state_mode);
    check(std::cin.eof());
}
