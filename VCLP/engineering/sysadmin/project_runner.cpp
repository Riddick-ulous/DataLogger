#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/scheduler/host.hpp"
#include "services/capture/host_profile_b.hpp"
#include "services/capture/host_publication.hpp"
#include "services/capture/host_raw_can.hpp"

struct ProjectAppSpec {
    const vclp_app_desc_v1_t* (*descriptor)();
    std::span<const vclp::runtime::Binding> bindings;
    std::span<const vclp::runtime::ParameterValue> parameters;
    unsigned tag, task;
    std::uint8_t core;
    std::uint64_t period;
};
struct ProjectTaskSpec {
    std::span<const vclp::runtime::Binding> bindings;
    std::span<const vclp::runtime::ParameterValue> parameters;
    unsigned application, task;
    std::uint64_t period;
};
struct ProjectPeerSpec {
    unsigned destination, source, stream, slot;
    std::uint8_t type;
};
struct ProjectTxSpec {
    unsigned task;
    vclp::can::TxRoute route;
};
#include "project_bindings.hpp"

#include <bit>
#include <charconv>
#include <cmath>
#include <csignal>
#include <cstdlib>
#include <cstdio>
#include <cerrno>
#if defined(__linux__)
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>
#endif
#include <sstream>
#include <string_view>
#include <time.h>
#include <cstring>

namespace {

using namespace vclp::runtime;

struct TimingAggregate {
    std::uint64_t count = 0, total_ns = 0, max_ns = 0;
    void add(std::uint64_t duration) noexcept {
        ++count;
        total_ns += duration;
        max_ns = std::max(max_ns, duration);
    }
};

struct NativeTimingBreakdown {
    std::uint64_t sequence = 0;
    TimingAggregate application, commit, capture;
};

bool hex_bytes(std::string_view text, std::span<std::uint8_t> bytes) {
    if (text.size() != bytes.size() * 2) return false;
    for (auto& byte : bytes) {
        const auto [end, error] = std::from_chars(text.data(), text.data() + 2, byte, 16);
        if (error != std::errc{} || end != text.data() + 2) return false;
        text.remove_prefix(2);
    }
    return true;
}

bool monotonic_ns(std::uint64_t& value) noexcept {
    timespec stamp{};
    if (clock_gettime(CLOCK_MONOTONIC, &stamp)) return false;
    value = static_cast<std::uint64_t>(stamp.tv_sec) * 1'000'000'000ULL +
            static_cast<std::uint64_t>(stamp.tv_nsec);
    return true;
}

bool sleep_until_monotonic(std::uint64_t deadline_ns) noexcept {
    const timespec deadline{static_cast<time_t>(deadline_ns / 1'000'000'000ULL),
                            static_cast<long>(deadline_ns % 1'000'000'000ULL)};
    int rc;
    do { rc = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &deadline, nullptr); }
    while (rc == EINTR);
    return rc == 0;
}

// Scheduler callback for an independently loaded native application. Commit
// publication runs on the same host dispatch strand before a dependent release.
class ScheduledApplication {
public:
    ScheduledApplication(vclp::signal_store::Store& store, SourceIdentity source, unsigned owner,
                         std::span<const Binding> bindings, std::span<const ParameterValue> parameters)
        : source(source), parameters(parameters),
          published(std::count_if(bindings.begin(), bindings.end(), [](const auto& entry) { return entry.writable; })),
          ring(2, published.size()), receiver(store, ring, owner, 1, source) {
        outputs.reserve(published.size());
        for (const auto& binding : bindings)
            if (binding.writable) outputs.emplace_back(binding.token & 65535, binding.type);
    }

    bool start_capture(const char* fifo, std::span<const vclp::capture::HostProfileB::Binding> selection,
                       unsigned block_count, const ParameterRevision& revision) {
        reap_capture();
        if (capture || retired_capture) return false;
        if (selection.empty() || selection.size() > outputs.size()) return false;
        for (const auto& selected : selection)
            if (selected.context != 1 || std::find(outputs.begin(), outputs.end(),
                    std::pair{selected.slot, selected.type}) == outputs.end()) return false;
        auto candidate = std::make_unique<vclp::capture::HostProfileB>();
        if (!candidate->start(fifo, 0, source, {}, 1, selection, 65536, true, block_count) ||
            !candidate->revision(revision)) return false;
        capture = std::move(candidate);
        capture_status_valid = false;
        return true;
    }

    void stop_capture() noexcept {
        if (!capture || retired_capture) return;
        capture->detach();
        retired_capture = std::move(capture);
        save_capture_status(false);
    }

    bool capture_status(std::uint64_t& accepted, std::uint64_t& lost, unsigned& high_water,
                        std::size_t& pool_bytes, bool& drained, bool& failed) noexcept {
        reap_capture();
        const auto* endpoint = capture ? capture.get() : retired_capture.get();
        if (endpoint) {
            accepted = endpoint->accepted;
            lost = endpoint->lost;
            high_water = endpoint->pool_peak();
            pool_bytes = endpoint->block_bytes;
            drained = !retired_capture || capture_drained;
            failed = endpoint->transport_failed();
            save_capture_status(drained);
            return true;
        }
        if (!capture_status_valid) return false;
        accepted = last_capture_accepted;
        lost = last_capture_lost;
        high_water = last_capture_high_water;
        pool_bytes = last_capture_bytes;
        drained = capture_drained;
        failed = last_capture_failed;
        return true;
    }

    void save_capture_status(bool drained) noexcept {
        if (!capture && !retired_capture) return;
        const auto& endpoint = capture ? capture : retired_capture;
        last_capture_accepted = endpoint->accepted;
        last_capture_lost = endpoint->lost;
        last_capture_high_water = endpoint->pool_peak();
        last_capture_bytes = endpoint->block_bytes;
        last_capture_failed = endpoint->transport_failed();
        capture_drained = drained;
        capture_status_valid = true;
    }

    void reap_capture() noexcept {
        if (!retired_capture || !retired_capture->finish_if_ready()) return;
        save_capture_status(true);
        retired_capture.reset();
    }

    TaskLimits limits() const {
        const auto admitted = std::any_of(project_tx_routes.begin(), project_tx_routes.end(),
                                          [&](const auto& decl) { return decl.task == source.task; });
        return {.outputs = ring.capacity(), .attempts = std::max(TaskLimits{}.attempts, ring.capacity()),
                .trace_records = project_trace_records,
                .can_requests = admitted ? 1U : 0U};
    }

    bool bind_tx() {
        std::vector<vclp::can::TxRoute> owned;
        for (const auto& entry : project_tx_routes)
            if (entry.task == source.task) owned.push_back(entry.route);
        if (owned.empty()) return true;
        tx = std::make_unique<vclp::can::TxPort>(1, project_tx_depth, owned);
        return loader.attach_can(*tx);
    }

    static bool configure_outputs(vclp::signal_store::Store& store, unsigned owner,
                                  std::span<const Binding> bindings) {
        for (const auto& entry : bindings)
            if (entry.writable && !store.configure(entry.token & 65535, owner, entry.type)) return false;
        return true;
    }

    bool prepare(std::istream& input, const ParameterRevision& base, const ParameterRevision& target) {
        std::vector<std::vector<std::uint64_t>> images(parameters.size());
        std::vector<ParameterValue> values;
        values.reserve(parameters.size());
        for (std::size_t index = 0; index < parameters.size(); ++index) {
            const auto& original = parameters[index];
            unsigned count;
            if (!(input >> count) || count != std::max<std::size_t>(1, original.image.size())) return false;
            if (original.image.empty()) {
                std::uint64_t bits;
                if (!(input >> bits)) return false;
                values.push_back({original.handle, original.type, bits});
            } else {
                auto& words = images[index];
                words.resize(count);
                for (auto& word : words)
                    if (!(input >> word)) return false;
                values.push_back({original.handle, original.type, 0, words});
            }
        }
        prepared = loader.prepare_parameters(base, target, values) == VCLP_OK;
        return prepared;
    }

    bool abort() {
        if (!prepared) return true;
        prepared = false;
        return loader.abort_parameters() == VCLP_OK;
    }

    bool activate() {
        if (!prepared) return false;
        prepared = false;
        return loader.activate_parameters() == VCLP_OK;
    }

    bool start(vclp::scheduler::HostScheduler& scheduler, std::uint64_t period,
               NativeTimingBreakdown* timing_breakdown = nullptr) {
        if (loader.app().init() != VCLP_OK) return false;
        if (loader.app().start() != VCLP_OK) {
            if (loader.app().shutdown_after_failed_start() == VCLP_OK) loader.unload();
            return false;
        }
        schedule(scheduler, period, nullptr, timing_breakdown);
        return true;
    }

    void schedule(vclp::scheduler::HostScheduler& scheduler, std::uint64_t period,
                  StaticLoader* owner = nullptr, NativeTimingBreakdown* timing_breakdown = nullptr) {
        lifecycle = owner;
        timing = timing_breakdown;
        scheduler.add({.id = source.task, .core = source.core, .period_ns = period,
                       .deadline_ns = period, .context = reinterpret_cast<vclp_ctx_t*>(this),
                       .dispatch = [](vclp_ctx_t* context, std::uint32_t task, std::uint64_t time,
                                      bool met) noexcept {
                           auto& app = *reinterpret_cast<ScheduledApplication*>(context);
                           const bool sample_timing = app.timing && (++app.timing->sequence % 64 == 0);
                           std::uint64_t app_start = 0, app_finish = 0;
                           const bool measure_application = sample_timing && monotonic_ns(app_start);
                           const auto status = app.lifecycle
                               ? app.loader.dispatch_shared(*app.lifecycle, task, time, met)
                               : app.loader.app().step(task, time, met);
                           if (measure_application && monotonic_ns(app_finish) && app_finish >= app_start)
                               app.timing->application.add(app_finish - app_start);
                           if (status != VCLP_OK) return status;
                           std::uint64_t commit_start = 0, commit_finish = 0;
                           const bool measure_commit = sample_timing && monotonic_ns(commit_start);
                           const auto received = app.receiver.receive_commit([&](auto batch, const CommitIdentity& identity) noexcept {
                               std::uint64_t capture_start = 0, capture_finish = 0;
                               const bool measure_capture = sample_timing && app.capture && monotonic_ns(capture_start);
                               if (app.capture) (void)app.capture->capture_commit(batch, identity);
                               if (measure_capture && monotonic_ns(capture_finish) && capture_finish >= capture_start)
                                   app.timing->capture.add(capture_finish - capture_start);
#if defined(__linux__)
                               if (app.publication) (void)app.publication->publish(batch, identity);
                               for (auto* group : app.profile_b_groups)
                                   if (group) group->observe(batch, identity);
#endif
                               app.latest = identity;
                               ++app.accepted_commits;
                               app.accepted_values += batch.size();
                               app.published_count = batch.size();
                               for (std::size_t i = 0; i < batch.size(); ++i) {
                                   app.published[i] = batch[i].slot;
                                   if (batch[i].slot == output_slot)
                                       app.valid_primary_output =
                                           batch[i].value.quality == vclp::signal_store::kQualityValid;
                               }
                           });
                           if (measure_commit && monotonic_ns(commit_finish) && commit_finish >= commit_start)
                               app.timing->commit.add(commit_finish - commit_start);
                           return received == VCLP_NOT_FOUND ? VCLP_OK : received;
                       }});
    }

    bool stop() {
        return loader.app().stop() == VCLP_OK && loader.app().shutdown() == VCLP_OK &&
               loader.unload() == VCLP_OK;
    }

    SourceIdentity source;
    std::span<const ParameterValue> parameters;
    bool prepared = false;
    std::unique_ptr<vclp::can::TxPort> tx;
    StaticLoader loader;
    StaticLoader* lifecycle = nullptr;
    std::vector<std::uint16_t> published;
    std::size_t published_count = 0;
    BatchRing ring;
    StoreReceiver receiver;
    std::optional<CommitIdentity> latest;
    bool valid_primary_output = false;
    NativeTimingBreakdown* timing = nullptr;
    std::vector<std::pair<std::uint16_t, std::uint8_t>> outputs;
    std::unique_ptr<vclp::capture::HostProfileB> capture;
    std::unique_ptr<vclp::capture::HostProfileB> retired_capture;
    std::uint64_t last_capture_accepted = 0, last_capture_lost = 0;
    unsigned last_capture_high_water = 0;
    std::size_t last_capture_bytes = 0;
    bool capture_status_valid = false, capture_drained = false, last_capture_failed = false;
    std::uint64_t accepted_commits = 0, accepted_values = 0;
#if defined(__linux__)
    vclp::capture::HostPublication* publication = nullptr;
    std::array<vclp::capture::HostProfileB*, 4> profile_b_groups{};
#endif
};

class ProjectRuntime {
public:
    struct ProfileBSelection {
        std::uint16_t slot;
        std::uint8_t type;
        std::uint32_t context;
        unsigned task;
        vclp::capture::HostProfileB::SamplingMode mode =
            vclp::capture::HostProfileB::SamplingMode::periodic;
        std::uint64_t interval_ns = 0;
        std::uint64_t delta_bits = 0;
        std::uint64_t hysteresis_bits = 0;
        std::uint32_t condition = UINT32_MAX;
    };
    struct ProfileBStatus {
        bool active = false, failed = false, drained = false;
        std::uint64_t accepted = 0, lost = 0;
        unsigned high_water = 0;
        std::size_t pool_bytes = 0;
        std::uint64_t event_suppressed = 0;
        std::uint64_t conditional_suppressed = 0;
    };
    struct PeriodicCaptureStatus {
        bool active = false;
        std::uint64_t interval_ns = 0, scheduled = 0, missed = 0, unavailable = 0;
        std::uint64_t next_capture_ns = 0, last_capture_ns = 0, last_lateness_ns = 0, max_lateness_ns = 0;
        std::uint64_t last_capture_monotonic_ns = 0;
        std::uint64_t fresh_values = 0, distinct_source_commits = 0;
    };
    struct AutonomousStatus {
        bool running = false, faulted = false;
        std::uint64_t logical_time_ns = 0, elapsed_ns = 0, executed = 0, missed = 0;
        std::uint64_t last_dispatch_lateness_ns = 0, max_dispatch_lateness_ns = 0;
        std::uint64_t next_deadline_monotonic_ns = 0;
        std::uint64_t logical_origin_ns = 0;
        std::uint32_t failed_task = 0;
        unsigned failed_status = 0;
    };

    explicit ProjectRuntime(const SourceIdentity& identity, unsigned node = 0, std::uint64_t anchor = 0,
                            std::uint32_t deployment_generation = 0)
        : primary(store, identity, 2, project_bindings, project_parameters),
          scheduler(node ? anchor : project_period_ns), node(node), deployment_generation(deployment_generation),
          epoch_anchor(anchor), time(anchor), timing_enabled([] {
              const auto* enabled = std::getenv("VCLP_NATIVE_TIMING");
              return enabled && std::string_view(enabled) == "1";
          }()) {}

    void show_deployment() const {
        if (!node || !started) {
            std::puts("deployment unavailable");
            return;
        }
        std::printf("deployment %u %u\n", node, deployment_generation);
    }

    bool local(std::uint8_t core) const { return !node || 1U + core / 2 == node; }
    const auto& source_boot() const { return primary.source.boot; }
    std::uint32_t deployment_generation_value() const { return deployment_generation; }
    const auto& rx_counts_value() const { return rx_counts; }
    std::string core_snapshot_v1() const {
        std::uint64_t monotonic = 0;
        if (!monotonic_ns(monotonic)) return "core-snapshot unavailable";
        auto owner_time = autonomous.running ? autonomous_time_at(monotonic) : time;
        std::string result = "core-snapshot 1 " + std::to_string(node) + " " +
            std::to_string(started ? 1 : 0) + " " + std::to_string(autonomous.running ? 1 : 0) + " " +
            std::to_string(autonomous.faulted || calibration_fault || last_failed_status ? 1 : 0) + " ";
        static constexpr char digits[] = "0123456789abcdef";
        for (const auto byte : primary.source.boot) {
            result.push_back(digits[byte >> 4]);
            result.push_back(digits[byte & 15]);
        }
        // StoreReceiver's admitted publication generation remains distinct
        // from the deployment generation carried by this ProjectRuntime.
        result += " " + std::to_string(deployment_generation) + " 1 " + std::to_string(owner_time) + " " +
                  std::to_string(monotonic) + " " + std::to_string(owner_dispatches) + " " +
                  std::to_string(autonomous.executed) + " " +
                  std::to_string(autonomous.missed) + " " + std::to_string(last_failed_task) + " " +
                  std::to_string(last_failed_status);
        for (const auto count : scheduler_release_counts) result += " " + std::to_string(count);
        for (const auto count : scheduler_miss_counts) result += " " + std::to_string(count);
        for (const auto count : rx_counts) result += " " + std::to_string(count);
        for (const auto stamp : rx_last_ns) result += " " + std::to_string(stamp);
        std::size_t count = started && local(project_core) ? 1 : 0;
        for (const auto& app : applications) count += app ? 1 : 0;
        count += tasks.size();
        result += " " + std::to_string(count);
        const auto append_task = [&](const ScheduledApplication& app) {
            result += " " + std::to_string(app.source.task) + " " + std::to_string(app.source.core);
        };
        if (started && local(project_core)) append_task(primary);
        for (const auto& app : applications) if (app) append_task(*app);
        for (const auto& task : tasks) append_task(*task);
        return result;
    }
    bool valid_primary_output() noexcept {
        vclp::signal_store::Value output{};
        return store.read(output_slot, output) &&
               (output.quality & vclp::signal_store::kQualityValid) != 0;
    }
    std::string revision_hex() const {
        static constexpr char digits[] = "0123456789abcdef";
        std::string output;
        output.reserve(revision.size() * 2);
        for (const auto byte : revision) {
            output.push_back(digits[byte >> 4]);
            output.push_back(digits[byte & 15]);
        }
        return output;
    }

    bool autonomous_start() {
        if (node || !started || autonomous.running || autonomous_ever_started || calibration_fault) return false;
        std::uint64_t now = 0;
        if (!monotonic_ns(now) || project_tick_ns > UINT64_MAX - now) return false;
        autonomous = {};
        autonomous.running = true;
        autonomous_ever_started = true;
        autonomous_start_ns = now;
        autonomous.logical_origin_ns = time;
        last_dispatch_monotonic_ns = now;
        next_owner_deadline_ns = now + project_tick_ns;
        autonomous.next_deadline_monotonic_ns = next_owner_deadline_ns;
        for (std::size_t group = 0; group < periodic_capture.size(); ++group) {
            auto& capture = periodic_capture[group];
            if (capture.reported.active && !capture.next_set) {
                capture.next_deadline_ns = now + capture.phase_ns;
                capture.next_set = true;
            }
            if (profile_b_groups[group]) profile_b_groups[group]->use_external_schedule();
        }
        return true;
    }

    void autonomous_stop() noexcept {
        if (autonomous.running) {
            std::uint64_t now = 0;
            if (monotonic_ns(now) && now >= autonomous_start_ns)
                autonomous.elapsed_ns = now - autonomous_start_ns;
            autonomous.running = false;
        }
    }

    const AutonomousStatus& autonomous_status() {
        std::uint64_t now = autonomous_start_ns;
        if (autonomous.running && monotonic_ns(now))
            autonomous.elapsed_ns = now >= autonomous_start_ns ? now - autonomous_start_ns : 0;
        autonomous.logical_time_ns = time;
        autonomous.next_deadline_monotonic_ns = autonomous.running ? next_autonomous_deadline_ns() : 0;
        return autonomous;
    }

    std::array<std::uint64_t, 2> native_publication_counts() const noexcept {
        std::array<std::uint64_t, 2> counts{};
        each_application([&](const auto& app) {
            counts[0] += app.accepted_commits;
            counts[1] += app.accepted_values;
        });
        return counts;
    }

    std::array<std::uint64_t, 3> native_timing_counts() const noexcept {
        return {dispatch_timing_count, dispatch_timing_total_ns, dispatch_timing_max_ns};
    }
    bool timing_enabled_value() const noexcept { return timing_enabled; }
    std::array<std::uint64_t, 9> native_timing_breakdown() const noexcept {
        return {native_timing.application.count, native_timing.application.total_ns,
                native_timing.application.max_ns, native_timing.commit.count,
                native_timing.commit.total_ns, native_timing.commit.max_ns,
                native_timing.capture.count, native_timing.capture.total_ns,
                native_timing.capture.max_ns};
    }

    bool autonomous_step_if_due(std::uint64_t now) {
        if (!autonomous.running || now < next_owner_deadline_ns) return true;
        const auto due = next_owner_deadline_ns;
        const auto skipped = (now - due) / project_tick_ns;
        autonomous.missed += skipped;
        if (skipped + 1 > (UINT64_MAX - next_owner_deadline_ns) / project_tick_ns ||
            project_tick_ns > UINT64_MAX - time) {
            autonomous.running = false;
            autonomous.faulted = true;
            return false;
        }
        next_owner_deadline_ns += (skipped + 1) * project_tick_ns;
        autonomous.next_deadline_monotonic_ns = next_owner_deadline_ns;
        time += project_tick_ns;
        autonomous.last_dispatch_lateness_ns = now - due;
        autonomous.max_dispatch_lateness_ns = std::max(autonomous.max_dispatch_lateness_ns,
                                                        autonomous.last_dispatch_lateness_ns);
        if (!dispatch()) {
            autonomous.running = false;
            autonomous.faulted = true;
            autonomous.failed_task = last_failed_task;
            autonomous.failed_status = last_failed_status;
            return false;
        }
        ++autonomous.executed;
        if (!monotonic_ns(last_dispatch_monotonic_ns)) last_dispatch_monotonic_ns = now;
        return true;
    }

    std::uint64_t autonomous_time_at(std::uint64_t actual_monotonic_ns) const noexcept {
        if (!autonomous.running || actual_monotonic_ns <= last_dispatch_monotonic_ns) return time;
        const auto elapsed = actual_monotonic_ns - last_dispatch_monotonic_ns;
        return time + std::min(elapsed, project_tick_ns);
    }

    std::uint64_t next_autonomous_deadline_ns() const noexcept {
        auto deadline = autonomous.running ? next_owner_deadline_ns : UINT64_MAX;
        for (const auto& capture : periodic_capture)
            if (autonomous.running && capture.reported.active && capture.next_set)
                deadline = std::min(deadline, capture.next_deadline_ns);
        return deadline;
    }

    void autonomous_sample_if_due(std::uint64_t actual_monotonic_ns) {
        if (!autonomous.running) return;
        std::uint64_t capture_ns = time;
        if (actual_monotonic_ns > last_dispatch_monotonic_ns)
            capture_ns += std::min(actual_monotonic_ns - last_dispatch_monotonic_ns, project_tick_ns);
        sample_periodic_groups(actual_monotonic_ns, capture_ns);
    }
#if defined(__linux__)
    bool publication_start(const char* fifo,
                           std::span<const vclp::capture::HostPublication::Selection> selection,
                           unsigned depth) {
        reap_publication();
        if (retired_publication) return false;
        if (!started || publication || !valid_publication_selection(selection)) return false;
        auto candidate = std::make_unique<vclp::capture::HostPublication>();
        if (!candidate->start(fifo, selection, depth)) return false;
        publication = std::move(candidate);
        each_application([&](auto& app) { app.publication = publication.get(); });
        return true;
    }
    bool publication_select(std::span<const vclp::capture::HostPublication::Selection> selection) {
        if (!publication || !started || !valid_publication_selection(selection)) return false;
        return publication->replace_selection(selection);
    }
    vclp::capture::HostPublication::Status publication_status() const {
        if (publication) return publication->status();
        if (retired_publication) return retired_publication->status();
        return last_publication_status;
    }
    void publication_stop() {
        if (!publication) return;
        each_application([&](auto& app) { app.publication = nullptr; });
        publication->detach();
        last_publication_status = publication->status();
        retired_publication = std::move(publication);
    }
    bool raw_start(const char* fifo) {
        if (raw_capture_active || !raw_capture.start(fifo)) return false;
        raw_capture_active = true;
        return true;
    }
    std::array<std::uint64_t, 3> raw_stop() {
        if (!raw_capture_active) return {};
        raw_capture.stop();
        raw_capture_active = false;
        return {raw_capture.accepted, raw_capture.lost, raw_capture.terminal_loss()};
    }
#endif

    bool advance(std::uint64_t stamp) {
#if defined(__linux__)
        reap_publication();
        reap_profile_b_groups();
#endif
        if (!node || !started || calibration_fault || stamp < time ||
            stamp - time != (advanced ? project_tick_ns : 0) ||
            (armed && stamp >= *armed) || calibration_pause) return false;
        advanced = true;
        time = stamp;
        if (!dispatch()) return false;
        std::printf("node %llu", static_cast<unsigned long long>(time));
        if (local(project_core)) export_outputs(primary);
        for (const auto& app : applications) if (app) export_outputs(*app);
        for (const auto& task : tasks) export_outputs(*task);
        std::putchar('\n');
        return true;
    }

    bool snapshot() {
        if (!node || !started || !advanced || calibration_fault) return false;
        std::printf("snapshot");
        if (local(project_core)) export_outputs(primary, UINT32_MAX, false);
        for (const auto& app : applications) if (app) export_outputs(*app, UINT32_MAX, false);
        for (const auto& task : tasks) export_outputs(*task, UINT32_MAX, false);
        std::putchar('\n');
        return true;
    }

    bool substitute(unsigned task, unsigned slot, unsigned type, const vclp::signal_store::Replacement& value) {
        auto* app = local_task(task);
        if (!app || slot > UINT16_MAX || type < 1 || type > 12) return false;
        auto typed = value;
        typed.value.type = static_cast<std::uint8_t>(type);
        return app->loader.select_input(static_cast<std::uint16_t>(slot),
                                        value.source_id ? std::optional{typed} : std::nullopt);
    }

    bool input_view(unsigned task, unsigned slot) {
        const auto* app = local_task(task);
        if (!app || slot > UINT16_MAX || !app->latest || app->latest->dispatch_ns != time) return false;
        const auto view = app->loader.captured_input_view(static_cast<std::uint16_t>(slot));
        if (!view) return false;
        const auto& original = view->original;
        const auto& effective = view->effective;
        std::printf("input-view %llu %llu %u %u %u %llu %llu %u %llu\n",
                    static_cast<unsigned long long>(original.bits),
                    static_cast<unsigned long long>(original.source_ns), unsigned(original.quality),
                    original.source_seq, original.epoch,
                    static_cast<unsigned long long>(effective.bits),
                    static_cast<unsigned long long>(effective.source_ns), unsigned(effective.quality),
                    static_cast<unsigned long long>(view->replacement_source_id));
        return true;
    }

    bool capture_start(unsigned task, const char* fifo,
                       std::span<const vclp::capture::HostProfileB::Binding> selection,
                       unsigned block_count, const ParameterRevision& revision) {
        if (calibration_fault) return false;
        auto* app = find_task(task);
        return app && app->start_capture(fifo, selection, block_count, revision);
    }

    bool capture_stop(unsigned task) {
        auto* app = find_task(task);
        if (!app || !app->capture) return false;
        app->stop_capture();
        return true;
    }

    bool capture_revision(unsigned task, const ParameterRevision& revision) {
        auto* app = find_task(task);
        return app && app->capture && app->capture->revision(revision);
    }

#if defined(__linux__)
    bool capture_group_start(unsigned group, const char* fifo, std::uint64_t interval,
                             std::uint64_t phase, unsigned fifo_bytes, unsigned block_count,
                             std::span<const ProfileBSelection> selection,
                             std::span<const vclp::capture::HostProfileB::ConditionBinding> conditions = {},
                             std::uint64_t burst_interval = 0, std::uint64_t burst_duration = 0) {
        if (group >= profile_b_groups.size() || !started || calibration_fault ||
            !block_count || block_count > 64 ||
            selection.empty() || selection.size() > vclp::capture::HostProfileB::max_channels)
            return false;
        const auto mode = selection.front().mode;
        if (std::any_of(selection.begin(), selection.end(), [mode](const auto& item) {
                return item.mode != mode;
            })) return false;
        const bool periodic = mode == vclp::capture::HostProfileB::SamplingMode::periodic;
        if ((periodic && (interval < 500'000 || phase >= interval)) || (!periodic && (interval || phase)))
            return false;
        if ((burst_interval || burst_duration) &&
            (!periodic || !burst_interval || burst_interval >= interval ||
             burst_duration < burst_interval || burst_duration > 60'000'000'000ULL)) return false;
        reap_profile_b_group(group);
        if (profile_b_groups[group] || retired_profile_b_groups[group]) return false;

        std::vector<vclp::capture::HostProfileB::Binding> bindings;
        std::vector<vclp::capture::HostProfileB::SourceContext> contexts;
        try {
            bindings.reserve(selection.size());
            contexts.reserve(selection.size());
            for (const auto& item : selection) {
                if (!item.context || !item.task || !item.type || item.type > 12 ||
                    (item.mode != vclp::capture::HostProfileB::SamplingMode::periodic && !item.interval_ns))
                    return false;
                const auto* app = find_task(item.task);
                if (!app || std::find(app->outputs.begin(), app->outputs.end(),
                                      std::pair{item.slot, item.type}) == app->outputs.end()) return false;
                auto found = std::find_if(contexts.begin(), contexts.end(), [&](const auto& context) {
                    return context.reference == item.context || context.source == app->source;
                });
                if (found == contexts.end()) contexts.push_back({item.context, app->source, 1});
                else if (found->reference != item.context || found->source != app->source) return false;
                bindings.push_back({item.slot, item.type, item.context, item.mode,
                                    item.interval_ns, item.delta_bits, item.hysteresis_bits, item.condition});
            }
        } catch (...) {
            return false;
        }

        auto candidate = std::make_unique<vclp::capture::HostProfileB>();
        // The native owner is the sole periodic deadline authority in
        // autonomous mode. Keep HostProfileB's snapshot and row implementation
        // but disable its compatibility-side second interval gate.
        const auto endpoint_interval = autonomous.running ? 0 : interval;
        if (!candidate->start(fifo, endpoint_interval, contexts, bindings,
                              fifo_bytes, false, block_count, conditions)) return false;
        if (autonomous.running) candidate->use_external_schedule();
        profile_b_groups[group] = candidate.get();
        each_application([&](auto& app) { app.profile_b_groups[group] = candidate.get(); });
        owned_profile_b_groups[group] = std::move(candidate);
        profile_b_retired_status[group] = {};
        periodic_capture[group] = {};
        periodic_capture[group].reported.active = periodic;
        periodic_capture[group].reported.interval_ns = interval;
        periodic_capture[group].nominal_interval_ns = interval;
        periodic_capture[group].burst_interval_ns = burst_interval;
        periodic_capture[group].burst_duration_ns = burst_duration;
        periodic_capture[group].burst_end_ns = 0;
        periodic_capture[group].phase_ns = phase;
        if (autonomous.running) {
            std::uint64_t now = 0;
            if (!monotonic_ns(now) || phase > UINT64_MAX - now) {
                capture_group_stop(group);
                return false;
            }
            periodic_capture[group].next_deadline_ns = now + phase;
            periodic_capture[group].next_set = true;
            if (phase == 0) autonomous_sample_if_due(now);
        }
        return true;
    }

    bool capture_group_sample(unsigned group, std::uint64_t time,
                              vclp::capture::HostProfileB::SampleResult& result) {
        if (group >= profile_b_groups.size() || !profile_b_groups[group]) return false;
        result = profile_b_groups[group]->sample(time);
        return true;
    }

    bool capture_group_burst(unsigned group, std::uint64_t trigger_ns) {
        if (!autonomous.running || group >= periodic_capture.size() || !profile_b_groups[group]) return false;
        auto& capture = periodic_capture[group];
        if (!capture.reported.active || !capture.burst_interval_ns || !capture.burst_duration_ns ||
            trigger_ns > UINT64_MAX - capture.burst_duration_ns) return false;
        const auto proposed_end = trigger_ns + capture.burst_duration_ns;
        if (proposed_end > capture.burst_end_ns) capture.burst_end_ns = proposed_end;
        if (capture.reported.interval_ns != capture.burst_interval_ns) {
            capture.reported.interval_ns = capture.burst_interval_ns;
            if (trigger_ns > UINT64_MAX - capture.burst_interval_ns) return false;
            capture.next_deadline_ns = trigger_ns + capture.burst_interval_ns;
            capture.next_set = true;
        }
        return true;
    }

    bool capture_group_revision(unsigned group, const ParameterRevision& revision) {
        return group < profile_b_groups.size() && profile_b_groups[group] &&
               profile_b_groups[group]->revision(revision);
    }

    bool capture_group_stop(unsigned group) {
        if (group >= profile_b_groups.size() || !profile_b_groups[group]) return false;
        profile_b_retired_status[group] = profile_b_status(*profile_b_groups[group], false);
        each_application([&](auto& app) {
            if (app.profile_b_groups[group] == profile_b_groups[group]) app.profile_b_groups[group] = nullptr;
        });
        profile_b_groups[group]->detach();
        retired_profile_b_groups[group] = std::move(owned_profile_b_groups[group]);
        profile_b_groups[group] = nullptr;
        periodic_capture[group].reported.active = false;
        return true;
    }

    const PeriodicCaptureStatus& periodic_capture_status(unsigned group) const {
        static const PeriodicCaptureStatus unavailable{};
        return group < periodic_capture.size() ? periodic_capture[group].reported : unavailable;
    }

    bool capture_group_status(unsigned group, ProfileBStatus& status) {
        if (group >= profile_b_groups.size()) return false;
        reap_profile_b_group(group);
        if (profile_b_groups[group]) {
            status = profile_b_status(*profile_b_groups[group], true);
            return true;
        }
        if (retired_profile_b_groups[group]) {
            status = profile_b_status(*retired_profile_b_groups[group], false);
            return true;
        }
        status = profile_b_retired_status[group];
        return status.accepted || status.lost || status.pool_bytes;
    }
#endif

    bool capture_stats(unsigned task, std::uint64_t& accepted, std::uint64_t& lost,
                       unsigned& high_water, std::size_t& pool_bytes, bool& drained, bool& failed) {
        auto* app = find_task(task);
        return app && app->capture_status(accepted, lost, high_water, pool_bytes, drained, failed);
    }

    bool controller(unsigned bus, bool off) {
        if (!node || !started || bus >= 4 || node != 1 + bus / 2) return false;
        each_tx([&](auto& app) { app.tx->controller(bus, off); });
        return true;
    }

    void transmit(bool drain) {
        std::printf(drain ? "tx" : "tx-stats");
        each_tx([&](auto& app) {
            if (drain) {
                while (app.tx->drain(1, [&](const auto& req) {
                    std::printf("|%u %u %u %llu ", app.source.task, deployment_generation, req.generation,
                                static_cast<unsigned long long>(req.accepted_ns));
                    for (auto byte : req.bytes) std::printf("%02x", unsigned(byte));
                })) {}
            } else {
                const auto& d = app.tx->diagnostics;
                std::printf("|%u %u %u %u %u %u %u %u %u", app.source.task, d.accepted.load(),
                            d.invalid.load(), d.denied.load(), d.expired.load(), d.full.load(),
                            d.off.load(), d.stale.load(), d.peak.load());
            }
        });
        std::putchar('\n');
    }

    bool peer(unsigned source, unsigned stream, unsigned generation, unsigned epoch, unsigned seq, std::istream& input) {
        if (!node || !started || source == node || source < 1 || source > 2 || generation != 1) return false;
        std::array<vclp::signal_store::Store::Update, project_peer_imports.size()> batch{};
        std::size_t count = 0;
        for (const auto& spec : project_peer_imports) {
            if (spec.destination != node || spec.source != source || spec.stream != stream) continue;
            vclp::signal_store::Value value{.source_seq=seq, .epoch=epoch, .generation=generation, .type=spec.type};
            unsigned slot, quality;
            if (!(input >> slot >> value.source_ns >> quality >> value.bits) || slot != spec.slot ||
                quality > 127) return false;
            value.quality = quality;
            batch[count++] = {slot, source + 100, value};
        }
        std::string extra;
        return count && !(input >> extra) && store.publish_batch(std::span(batch).first(count));
    }
    bool load() {
        if (!node && !project_tx_routes.empty()) return false;
        for (auto slot : project_input_slots)
            if (!store.configure(slot, 1, 10)) return false;
        bind_project_routes(store, routes);
        for (const auto& spec : project_peer_imports)
            if (spec.destination == node && !store.configure(spec.slot, spec.source + 100, spec.type)) return false;
        if (local(project_core) && (!ScheduledApplication::configure_outputs(store, 2, project_bindings) ||
            primary.loader.load_initialized({1, 1}, vclp_get_app_v1(), project_bindings, store, primary.ring,
                                            primary.limits(), primary.source, project_revision, project_parameters) != VCLP_OK ||
            !bind_freshness(primary.loader, project_bindings) || !primary.bind_tx())) return false;
        for (const auto& spec : project_aux_specs) {
            if (!local(spec.core)) {
                applications.push_back(nullptr);
                continue;
            }
            auto identity = primary.source;
            identity.task = spec.task;
            identity.core = spec.core;
            const auto owner = spec.tag + 1;
            if (!ScheduledApplication::configure_outputs(store, owner, spec.bindings)) return false;
            auto app = std::make_unique<ScheduledApplication>(store, identity, owner, spec.bindings, spec.parameters);
            const StaticManifest manifest{1, static_cast<std::uint16_t>(spec.tag)};
            const bool loaded = spec.parameters.empty()
                ? app->loader.load(manifest, spec.descriptor(), spec.bindings, store, app->ring, app->limits(), identity)
                : app->loader.load_initialized(manifest, spec.descriptor(), spec.bindings, store, app->ring,
                                               app->limits(), identity, project_revision, spec.parameters) == VCLP_OK;
            if (!loaded || !bind_freshness(app->loader, spec.bindings) || !app->bind_tx()) return false;
            applications.push_back(std::move(app));
        }
        for (const auto& spec : project_tasks) {
            if (!local(spec.application ? project_aux_specs[spec.application - 1].core : project_core)) continue;
            auto& owner = spec.application ? *applications[spec.application - 1] : primary;
            auto identity = owner.source;
            identity.task = spec.task;
            const auto tag = spec.application + 1;
            const auto descriptor = spec.application ? project_aux_specs[spec.application - 1].descriptor : vclp_get_app_v1;
            if (!ScheduledApplication::configure_outputs(store, tag + 1, spec.bindings)) return false;
            auto task = std::make_unique<ScheduledApplication>(store, identity, tag + 1, spec.bindings, spec.parameters);
            const StaticManifest manifest{1, static_cast<std::uint16_t>(tag)};
            const auto limits = task->limits();
            const bool loaded = spec.parameters.empty()
                ? task->loader.load(manifest, descriptor(), spec.bindings, store, task->ring, limits, identity)
                : task->loader.load_initialized(manifest, descriptor(), spec.bindings, store, task->ring,
                                                limits, identity, project_revision, spec.parameters) == VCLP_OK;
            if (!loaded || !bind_freshness(task->loader, spec.bindings) || !task->bind_tx()) return false;
            tasks.push_back(std::move(task));
        }
        return true;
    }

    bool start() {
        if (started || calibration_fault || pending || !has_revision(revision)) return false;
        if (local(project_core)) {
            if (!primary.start(scheduler, project_period_ns, timing_enabled ? &native_timing : nullptr)) return false;
            primary_started = true;
        }
        for (std::size_t i = 0; i < applications.size(); ++i) {
            auto& app = applications[i];
            if (app && !app->start(scheduler, project_aux_specs[i].period,
                                   timing_enabled ? &native_timing : nullptr)) return false;
            ++aux_started;
        }
        for (auto& task : tasks) {
            const auto spec = std::find_if(project_tasks.begin(), project_tasks.end(),
                                           [&](const auto& item) { return item.task == task->source.task; });
            auto& owner = spec->application ? applications[spec->application - 1]->loader : primary.loader;
            task->schedule(scheduler, spec->period, &owner,
                           timing_enabled ? &native_timing : nullptr);
        }
        started = true;
        return true;
    }

    bool ingest(std::string_view payload, unsigned bus, unsigned id,
                unsigned flags, std::uint64_t stamp, bool require_match = false) {
        if (!started || calibration_fault || (node && node != 1U + bus / 2) || stamp < time || stamp < last_rx || stamp - time > (!time ? project_period_ns : project_tick_ns) ||
            payload.empty() || payload.size() > 128 || (payload != "-" && payload.size() % 2)) return false;
        const auto length = static_cast<std::uint8_t>(payload == "-" ? 0 : payload.size() / 2);
        const bool fd = (flags & 4) != 0;
        static constexpr std::array<std::uint8_t, 16> dlc_lengths{
            0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64};
        const bool canonical_length = length <= 8 ||
            std::find(dlc_lengths.begin() + 9, dlc_lengths.end(), length) != dlc_lengths.end();
        if (bus >= 4 || (flags & ~13U) || id > ((flags & 1U) ? 0x1fffffffU : 0x7ffU) ||
            ((flags & 8U) && !fd) || (!fd && length > 8) || (fd && !canonical_length)) return false;
        vclp::can::Frame frame{.id = id, .sequence = sequence + 1,
                              .source_ns = stamp, .rx_ns = stamp,
                              .bus = static_cast<std::uint8_t>(bus), .length = length, .quality = 1,
                              .extended = (flags & 1) != 0};
        if (payload != "-" && !hex_bytes(payload, std::span(frame.payload).first(frame.length))) return false;
        bool decoded = false;
        for (std::size_t i = 0; i < routes.size(); ++i) {
            if (project_wires[i].length != length || project_wires[i].fd != fd) continue;
            const auto outcome = routes[i].decode(frame);
            decoded |= outcome == vclp::can::Result::decoded;
        }
        if (require_match && !decoded) return false;
        ++sequence;
        ++rx_counts[bus];
        if (raw_capture_active) {
            std::uint8_t dlc = 15;
            for (std::uint8_t candidate = 0; candidate < dlc_lengths.size(); ++candidate)
                if (dlc_lengths[candidate] == length) { dlc = candidate; break; }
            raw_capture.publish(frame, primary.source.boot, dlc,
                                static_cast<std::uint8_t>(flags & 13U));
        }
        last_rx = stamp;
        rx_last_ns[bus] = stamp;
        return true;
    }

    bool frame(std::string_view payload, bool status_line, bool snapshot = false,
               unsigned bus = project_bus, unsigned id = project_rx_id,
               unsigned flags = project_rx_flags, bool emit_value = true) {
        if (node || !started || calibration_fault) return false;
        const auto next = time + (!time ? project_period_ns : project_tick_ns);
        if (payload != "-" && !ingest(payload, bus, id, flags, next, !snapshot)) return false;
        time = next;
        if (!dispatch()) return false;
        if (snapshot && !tasks.empty() && time % project_period_ns != 0) {
            if (emit_value) {
                std::printf("delta %llu", static_cast<unsigned long long>(time));
                for (const auto& app : applications) export_outputs(*app);
                for (const auto& task : tasks) export_outputs(*task);
                std::putchar('\n');
            }
            return true;
        }
        vclp::signal_store::Value output;
        const auto& report = primary.latest;
        const auto primary_slots = std::span(primary.published).first(primary.published_count);
        if (!report || report->dispatch_ns != time ||
            std::find(primary_slots.begin(), primary_slots.end(), output_slot) == primary_slots.end() ||
            !store.read(output_slot, output)) return false;
        const auto value = std::bit_cast<double>(output.bits);
        if (!std::isfinite(value)) return false;
        if (status_line) {
            std::printf("data ");
            print_row(*report, primary.source.task, output_slot, output, report->parameter_revision);
            if (snapshot) {
                for (auto slot : project_input_slots) {
                    const auto input = primary.loader.captured_input(slot).value_or(vclp::signal_store::Value{.type = 10});
                    std::putchar('|');
                    print_row(*report, 0, slot, input, std::nullopt);
                }
            }
            if (snapshot) {
                export_outputs(primary, output_slot);
                for (const auto& app : applications) export_outputs(*app);
                for (const auto& task : tasks) export_outputs(*task);
            }
            std::putchar('\n');
        } else if (emit_value) {
            std::printf("%.17g\n", value);
        }
        return true;
    }

    bool tick(std::string_view payload, unsigned bus, unsigned id, unsigned flags) {
        if (node || !started || calibration_fault) return false;
        const auto next = time + (!time ? project_period_ns : project_tick_ns);
        if (payload != "-" && !ingest(payload, bus, id, flags, next, false)) return false;
        time = next;
        return dispatch();
    }

    bool run_paced(std::uint64_t duration, std::uint64_t& releases,
                   std::uint64_t& late, std::uint64_t& max_late_ns,
                   std::uint64_t& elapsed_ns, std::uint64_t& failed_at,
                   std::uint32_t& failed_task, unsigned& failed_status) {
        if (node || !started || !duration || duration % project_tick_ns ||
            duration > 600ULL * 1000000000ULL || duration > UINT64_MAX - time || calibration_fault)
            return false;
        std::uint64_t start_ns = 0;
        if (!monotonic_ns(start_ns)) return false;
        const auto count = duration / project_tick_ns;
        const auto spin_guard_ns = std::min<std::uint64_t>(50'000, project_tick_ns / 4);
        releases = late = max_late_ns = 0;
        for (std::uint64_t index = 1; index <= count; ++index) {
            const auto deadline_ns = start_ns + index * project_tick_ns;
            const auto sleep_until_ns = deadline_ns - spin_guard_ns;
            if (!sleep_until_monotonic(sleep_until_ns)) {
                failed_at = index;
                return false;
            }
            std::uint64_t actual_ns = 0;
            if (!monotonic_ns(actual_ns)) return false;
            while (actual_ns < deadline_ns) {
                if (!monotonic_ns(actual_ns)) return false;
            }
            time += project_tick_ns;
            if (!dispatch()) {
                failed_at = index;
                failed_task = last_failed_task;
                failed_status = last_failed_status;
                return false;
            }
            ++releases;
            if (!monotonic_ns(actual_ns)) return false;
            if (actual_ns > deadline_ns) {
                const auto lateness = actual_ns - deadline_ns;
                if (lateness > max_late_ns) max_late_ns = lateness;
                if (lateness >= project_tick_ns) ++late;
            }
        }
        std::uint64_t finish_ns = 0;
        if (!monotonic_ns(finish_ns) || finish_ns < start_ns) return false;
        elapsed_ns = finish_ns - start_ns;
        return true;
    }

    bool prepare(std::string_view base_hex, std::string_view target_hex, std::istream& input) {
        ParameterRevision base{}, target{};
        if (calibration_fault || calibration_pause || pending || !hex_bytes(base_hex, base) ||
            !hex_bytes(target_hex, target) || base != revision || target == base ||
            (local(project_core) && !primary.prepare(input, base, target))) return false;
        for (const auto& app : applications) {
            if (app && !app->parameters.empty() && !app->prepare(input, base, target)) {
                calibration_fault = !abort_prepared() || !has_revision(revision);
                return false;
            }
        }
        for (const auto& task : tasks) {
            if (!task->parameters.empty() && !task->prepare(input, base, target)) {
                calibration_fault = !abort_prepared() || !has_revision(revision);
                return false;
            }
        }
        std::string extra;
        if (input >> extra) {
            calibration_fault = !abort_prepared() || !has_revision(revision);
            return false;
        }
        pending = target;
        return true;
    }

    bool at_task_boundary(std::uint64_t stamp) const {
        if (!node || !started || !advanced || stamp <= time || (stamp - epoch_anchor) % project_tick_ns)
            return false;
        const auto elapsed = stamp - epoch_anchor;
        if (local(project_core) && elapsed % project_period_ns) return false;
        for (const auto& app : project_aux_specs)
            if (local(app.core) && elapsed % app.period) return false;
        for (const auto& spec : project_tasks)
            if (local(spec.application ? project_aux_specs[spec.application - 1].core : project_core)
                && elapsed % spec.period) return false;
        return true;
    }

    bool arm(std::uint64_t stamp) {
        if (!pending || armed || calibration_fault || !at_task_boundary(stamp)) return false;
        armed = stamp;
        return true;
    }

    bool apply_armed(std::uint64_t stamp) {
        if (!armed || *armed != stamp || stamp <= time || stamp - time != project_tick_ns)
            return false;
        calibration_pause = true;
        if (!activate(true)) return false;
        armed.reset();
        return true;
    }

    bool resume(std::string_view digest) {
        ParameterRevision expected{};
        if (!node || !calibration_pause || calibration_fault || !hex_bytes(digest, expected) ||
            expected != revision || !has_revision(expected)) return false;
        calibration_pause = false;
        return true;
    }

    bool activate(bool scheduled = false) {
        if (calibration_fault || !pending || bool(node) != scheduled) return false;
        // The pipe command and scheduler dispatch share one owner strand.
        // Fence the scheduler until every participating bank is verified.
        calibration_fault = true;
        if (local(project_core) && !primary.activate()) return false;
        for (const auto& app : applications)
            if (app && !app->parameters.empty() && !app->activate()) return false;
        for (const auto& task : tasks)
            if (!task->parameters.empty() && !task->activate()) return false;
        if (!has_revision(*pending)) return false;
        revision = *pending;
        pending.reset();
        calibration_fault = false;
        return true;
    }

    bool abort() {
        if (calibration_fault || !pending) return false;
        pending.reset();
        armed.reset();
        calibration_fault = !abort_prepared() || !has_revision(revision);
        return !calibration_fault;
    }

    void show_revision() const {
        if (calibration_fault || !has_revision(revision)) {
            std::puts("revision unavailable");
            return;
        }
        std::printf("revision ");
        print_revision(revision);
    }

    void show_lookups() const {
        std::printf("lookups");
        if (started && !calibration_fault) {
            if (local(project_core)) print_lookups(primary);
            for (const auto& app : applications) if (app) print_lookups(*app);
            for (const auto& task : tasks) print_lookups(*task);
        }
        std::putchar('\n');
    }

    bool stop() {
#if defined(__linux__)
        publication_stop();
        for (unsigned group = 0; group < profile_b_groups.size(); ++group)
            if (profile_b_groups[group]) capture_group_stop(group);
#endif
        bool stopped = true;
        while (aux_started) {
            const auto& app = applications[--aux_started];
            if (app) stopped = app->stop() && stopped;
        }
        return (!primary_started || primary.stop()) && stopped;
    }

private:
    struct PeriodicCapture {
        PeriodicCaptureStatus reported{};
        std::uint64_t next_deadline_ns = 0;
        std::uint64_t phase_ns = 0;
        std::uint64_t nominal_interval_ns = 0, burst_interval_ns = 0;
        std::uint64_t burst_duration_ns = 0, burst_end_ns = 0;
        bool next_set = false;
    };

    void sample_periodic_groups(std::uint64_t actual_monotonic_ns, std::uint64_t capture_ns) {
#if defined(__linux__)
        for (std::size_t group = 0; group < periodic_capture.size(); ++group) {
            auto& capture = periodic_capture[group];
            if (capture.burst_end_ns && actual_monotonic_ns >= capture.burst_end_ns) {
                capture.burst_end_ns = 0;
                capture.reported.interval_ns = capture.nominal_interval_ns;
                if (capture.nominal_interval_ns && actual_monotonic_ns <= UINT64_MAX - capture.nominal_interval_ns)
                    capture.next_deadline_ns = actual_monotonic_ns + capture.nominal_interval_ns;
            }
            if (!capture.reported.active || !profile_b_groups[group] || !capture.next_set ||
                actual_monotonic_ns < capture.next_deadline_ns) continue;
            const auto due_count = (actual_monotonic_ns - capture.next_deadline_ns) /
                                   capture.reported.interval_ns + 1;
            if (due_count > UINT64_MAX - capture.reported.scheduled ||
                due_count - 1 > UINT64_MAX - capture.reported.missed ||
                due_count > (UINT64_MAX - capture.next_deadline_ns) / capture.reported.interval_ns) {
                capture.reported.active = false;
                continue;
            }
            capture.reported.scheduled += due_count;
            capture.reported.missed += due_count - 1;
            const auto scheduled_ns = capture.next_deadline_ns + (due_count - 1) * capture.reported.interval_ns;
            capture.next_deadline_ns += due_count * capture.reported.interval_ns;
            capture.reported.next_capture_ns = capture_ns + capture.reported.interval_ns;
            capture.reported.last_capture_ns = capture_ns;
            capture.reported.last_capture_monotonic_ns = actual_monotonic_ns;
            capture.reported.last_lateness_ns = actual_monotonic_ns - scheduled_ns;
            capture.reported.max_lateness_ns = std::max(capture.reported.max_lateness_ns,
                                                         capture.reported.last_lateness_ns);
            const auto result = profile_b_groups[group]->sample(capture_ns);
            if (result == vclp::capture::HostProfileB::SampleResult::accepted) {
                capture.reported.fresh_values += profile_b_groups[group]->last_fresh_values();
                capture.reported.distinct_source_commits += profile_b_groups[group]->last_fresh_commits();
            }
            if (result == vclp::capture::HostProfileB::SampleResult::unavailable ||
                result == vclp::capture::HostProfileB::SampleResult::not_due)
                ++capture.reported.unavailable;
        }
#endif
    }

#if defined(__linux__)
    static ProfileBStatus profile_b_status(const vclp::capture::HostProfileB& capture, bool active) {
        return {active, capture.transport_failed(), false, capture.accepted, capture.lost,
                capture.pool_peak(), capture.block_bytes, capture.event_suppressed(),
                capture.conditional_suppressed()};
    }

    void reap_profile_b_group(unsigned group) {
        if (group >= retired_profile_b_groups.size() || !retired_profile_b_groups[group] ||
            !retired_profile_b_groups[group]->finish_if_ready()) return;
        profile_b_retired_status[group] = profile_b_status(*retired_profile_b_groups[group], false);
        profile_b_retired_status[group].drained = true;
        retired_profile_b_groups[group].reset();
    }

    void reap_profile_b_groups() {
        for (unsigned group = 0; group < retired_profile_b_groups.size(); ++group)
            reap_profile_b_group(group);
    }

    void reap_publication() {
        if (!retired_publication || !retired_publication->finish_if_ready()) return;
        last_publication_status = retired_publication->status();
        retired_publication.reset();
    }

    bool valid_publication_selection(
        std::span<const vclp::capture::HostPublication::Selection> selection) const {
        if (selection.empty() || selection.size() > vclp::capture::HostPublication::max_selected_slots)
            return false;
        for (const auto& item : selection) {
            unsigned matches = 0;
            each_application([&](const auto& app) {
                if (std::find(app.outputs.begin(), app.outputs.end(),
                              std::pair{item.slot, item.type}) != app.outputs.end()) ++matches;
            });
            if (matches != 1) return false;
        }
        bool admitted = true;
        each_application([&](const auto& app) {
            unsigned selected_count = 0;
            for (const auto& item : selection)
                if (std::find(app.outputs.begin(), app.outputs.end(),
                              std::pair{item.slot, item.type}) != app.outputs.end()) ++selected_count;
            if (selected_count > vclp::capture::HostPublication::max_observations_per_commit)
                admitted = false;
        });
        return admitted;
    }
#endif

    template<class Function> void each_application(Function&& function) {
        if (local(project_core)) function(primary);
        for (auto& app : applications) if (app) function(*app);
        for (auto& task : tasks) function(*task);
    }
    template<class Function> void each_application(Function&& function) const {
        if (local(project_core)) function(primary);
        for (const auto& app : applications) if (app) function(*app);
        for (const auto& task : tasks) function(*task);
    }
    ScheduledApplication* find_task(unsigned task) {
        if (!started) return nullptr;
        if (primary.source.task == task) return &primary;
        for (auto& app : applications) if (app && app->source.task == task) return app.get();
        for (auto& entry : tasks) if (entry->source.task == task) return entry.get();
        return nullptr;
    }
    const ScheduledApplication* find_task(unsigned task) const {
        if (!started) return nullptr;
        if (primary.source.task == task) return &primary;
        for (const auto& app : applications) if (app && app->source.task == task) return app.get();
        for (const auto& entry : tasks) if (entry->source.task == task) return entry.get();
        return nullptr;
    }
    ScheduledApplication* local_task(unsigned task) {
        if (!node || !started || calibration_fault) return nullptr;
        if (local(project_core) && primary.source.task == task) return &primary;
        for (auto& app : applications) if (app && app->source.task == task) return app.get();
        for (auto& entry : tasks) if (entry->source.task == task) return entry.get();
        return nullptr;
    }

    template<class Visit>
    void each_tx(Visit visit) {
        if (primary.tx) visit(primary);
        for (auto& app : applications) if (app && app->tx) visit(*app);
        for (auto& task : tasks) if (task->tx) visit(*task);
    }

    bool dispatch() {
        std::uint64_t dispatch_start = 0, dispatch_end = 0;
        ++owner_dispatches;
        // Optional profiling samples one in 64 dispatches to bound clock-read
        // overhead while retaining useful stage totals and maxima.
        const bool sample_dispatch = timing_enabled && (++dispatch_timing_sequence % 64 == 0);
        const bool measure_dispatch = sample_dispatch && monotonic_ns(dispatch_start);
        const auto& releases = scheduler.run_until(time);
        bool ok = true;
        for (const auto& release : releases) {
            if (release.core < scheduler_release_counts.size()) {
                ++scheduler_release_counts[release.core];
                if (release.deadline_missed) ++scheduler_miss_counts[release.core];
            }
            if (release.status != VCLP_OK) {
                if (ok) {
                    last_failed_task = release.task_id;
                    last_failed_status = static_cast<unsigned>(release.status);
                }
                ok = false;
            }
        }
        scheduler.clear_release_history();
        if (measure_dispatch && monotonic_ns(dispatch_end) && dispatch_end >= dispatch_start) {
            ++dispatch_timing_count;
            dispatch_timing_total_ns += dispatch_end - dispatch_start;
            dispatch_timing_max_ns = std::max(dispatch_timing_max_ns, dispatch_end - dispatch_start);
        }
        return ok;
    }

    bool has_revision(const ParameterRevision& expected) const {
        const auto verified = [&](const auto& task) {
            return !task || task->parameters.empty() || task->loader.parameter_revision() == expected;
        };
        return (!local(project_core) || primary.loader.parameter_revision() == expected) &&
            std::all_of(applications.begin(), applications.end(), verified) &&
            std::all_of(tasks.begin(), tasks.end(), verified);
    }

    bool abort_prepared() {
        bool ok = primary.abort();
        for (const auto& app : applications)
            if (app) ok = app->abort() && ok;
        for (const auto& task : tasks)
            ok = task->abort() && ok;
        return ok;
    }

    static bool bind_freshness(StaticLoader& loader, std::span<const Binding> bindings) {
        for (auto slot : project_input_slots)
            if (slot < bindings.size() && bindings[slot].readable &&
                !loader.set_input_freshness(slot, {project_max_age_ns, project_invalidate_stale})) return false;
        return true;
    }

    void print_lookups(const ScheduledApplication& app) const {
        if (!app.latest || app.latest->dispatch_ns != time) return;
        std::printf("|%u,%zu", app.source.task, app.loader.trace_drops());
        for (const auto& observation : app.loader.lookup_observations()) {
            std::printf("|%u,%u,%zu,", app.source.task, observation.token, observation.ordinal);
            for (auto byte : std::as_bytes(std::span{&observation.trace, 1}))
                std::printf("%02x", unsigned(byte));
        }
    }

    void export_outputs(const ScheduledApplication& app, unsigned excluded = UINT32_MAX,
                        bool current_release = true) {
        if (!app.latest || (current_release && app.latest->dispatch_ns != time)) return;
        for (auto slot : std::span(app.published).first(app.published_count)) {
            vclp::signal_store::Value value;
            if (slot != excluded && store.read(slot, value)) {
                std::putchar('|');
                print_row(*app.latest, app.source.task, slot, value, app.latest->parameter_revision);
            }
        }
    }

    void print_row(const CommitIdentity& report, unsigned task, unsigned slot,
                   const vclp::signal_store::Value& value, const std::optional<ParameterRevision>& parameter) {
        for (auto byte : report.source.boot) std::printf("%02x", unsigned(byte));
        std::printf(",%u,%u,%u,%u,%llu,%llu,%llu,%u,0,%u,%llu,%llu,%u,%u,%u,%u;",
                    unsigned(report.source.node), unsigned(report.source.core), task, unsigned(report.source.time_domain),
                    static_cast<unsigned long long>(report.release_sequence),
                    static_cast<unsigned long long>(report.commit_sequence),
                    static_cast<unsigned long long>(report.dispatch_ns), report.generation, slot,
                    static_cast<unsigned long long>(value.bits), static_cast<unsigned long long>(value.source_ns),
                    value.source_seq, value.epoch, unsigned(value.quality), unsigned(value.type));
        if (parameter)
            for (auto byte : *parameter) std::printf("%02x", unsigned(byte));
    }

    static void print_revision(const ParameterRevision& digest) {
        for (const auto byte : digest) std::printf("%02x", unsigned(byte));
        std::putchar('\n');
    }

    vclp::signal_store::Store store{project_store_slots};
    std::vector<vclp::can::RxRoute> routes;
    ScheduledApplication primary;
    std::vector<std::unique_ptr<ScheduledApplication>> applications, tasks;
    vclp::scheduler::HostScheduler scheduler;
    unsigned node;
    std::uint32_t deployment_generation;
    std::uint64_t epoch_anchor;
    bool advanced = false;
    std::uint32_t sequence = 0;
    std::array<std::uint64_t, 4> rx_counts{};
    std::array<std::uint64_t, 4> scheduler_release_counts{};
    std::array<std::uint64_t, 4> scheduler_miss_counts{};
    std::uint64_t owner_dispatches = 0;
#if defined(__linux__)
    std::unique_ptr<vclp::capture::HostPublication> publication;
    vclp::capture::HostRawCan raw_capture;
    std::unique_ptr<vclp::capture::HostPublication> retired_publication;
    vclp::capture::HostPublication::Status last_publication_status{};
    std::array<vclp::capture::HostProfileB*, 4> profile_b_groups{};
    std::array<std::unique_ptr<vclp::capture::HostProfileB>, 4> owned_profile_b_groups{};
    std::array<std::unique_ptr<vclp::capture::HostProfileB>, 4> retired_profile_b_groups{};
    std::array<ProfileBStatus, 4> profile_b_retired_status{};
    bool raw_capture_active = false;
#endif
    std::array<PeriodicCapture, 4> periodic_capture{};
    AutonomousStatus autonomous{};
    std::uint64_t autonomous_start_ns = 0;
    std::uint64_t last_dispatch_monotonic_ns = 0;
    std::uint64_t next_owner_deadline_ns = 0;
    bool autonomous_ever_started = false;
    std::array<std::uint64_t, 4> rx_last_ns{};
    std::uint64_t time = 0, last_rx = 0;
    bool timing_enabled = false;
    NativeTimingBreakdown native_timing{};
    std::uint64_t dispatch_timing_sequence = 0;
    std::uint64_t dispatch_timing_count = 0, dispatch_timing_total_ns = 0, dispatch_timing_max_ns = 0;
    ParameterRevision revision = project_revision;
    std::optional<ParameterRevision> pending;
    std::optional<std::uint64_t> armed;
    bool calibration_pause = false;
    bool calibration_fault = false;
    bool primary_started = false, started = false;
    std::size_t aux_started = 0;
    std::uint32_t last_failed_task = 0;
    unsigned last_failed_status = 0;
};

int serve_autonomous(ProjectRuntime& project, bool deferred) {
#if !defined(__linux__)
    (void)project;
    return 2;
#else
    std::signal(SIGPIPE, SIG_IGN);
    const int old_flags = fcntl(STDOUT_FILENO, F_GETFL);
    if (old_flags < 0 || fcntl(STDOUT_FILENO, F_SETFL, old_flags | O_NONBLOCK) < 0) return 2;
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    std::array<char, 4096> output{};
    std::string pending;
    pending.reserve(1U << 20);
    bool overflow = false, input_closed = false, quit = false;
    std::uint64_t dropped_replies = 0;
    const auto emit = [&](std::string_view text) {
        if (text.size() + 1 > output.size()) { ++dropped_replies; return; }
        std::memcpy(output.data(), text.data(), text.size());
        output[text.size()] = '\n';
        const auto written = ::write(STDOUT_FILENO, output.data(), text.size() + 1);
        if (written != static_cast<ssize_t>(text.size() + 1)) ++dropped_replies;
    };
    emit(deferred ? "loaded" : "ready");
    while (!quit) {
        std::uint64_t now = 0;
        if (!monotonic_ns(now)) return 3;
        const bool running = project.autonomous_status().running;
        if (running && !project.autonomous_step_if_due(now)) {
            const auto& status = project.autonomous_status();
            emit("owner-fault " + std::to_string(status.failed_task) + " " +
                 std::to_string(status.failed_status));
        }
        if (running) {
            if (!monotonic_ns(now)) return 3;
            project.autonomous_sample_if_due(now);
        }
        const auto newline = pending.find('\n');
        if (newline != std::string::npos) {
            std::string request_line = pending.substr(0, newline);
            pending.erase(0, newline + 1);
            if (overflow) {
                emit("invalid request");
                overflow = false;
                continue;
            }
            std::istringstream request(request_line);
            std::string command, extra, text;
            std::uint64_t number = 0;
            unsigned group = 0;
            request >> command;
            if (command == "quit" && !(request >> extra)) {
                project.autonomous_stop();
                quit = true;
                emit("quit 1");
            } else if (command == "autonomous-start" && !(request >> extra)) {
                emit(project.autonomous_start() ? "autonomous 1" : "autonomous rejected");
            } else if (command == "autonomous-stop" && !(request >> extra)) {
                project.autonomous_stop();
                emit("autonomous 0");
            } else if (command == "begin" && !(request >> extra)) {
                emit(project.start() ? "ready" : "startup rejected");
            } else if (command == "revision" && !(request >> extra)) {
                emit("revision " + project.revision_hex());
            } else if (command == "rx" && (request >> group)) {
                unsigned bus = group, id = 0, flags = 0;
                std::uint64_t stamp = 0;
                if ((request >> id >> flags >> stamp >> text) && !(request >> extra) && bus < 4) {
                    const auto ingress_ns = stamp ? stamp : project.autonomous_time_at(now);
                    if (project.ingest(text, bus, id, flags, ingress_ns))
                        emit("rx 0 " + std::to_string(ingress_ns));
                    else emit("rx rejected");
                } else emit("rx rejected");
            } else if (command == "17" && (request >> text) && !(request >> extra)) {
                std::string path(text.size() / 2, '\0');
                const bool valid = text.size() % 2 == 0 && text.size() <= 8192 &&
                    hex_bytes(text, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                    path.find('\0') == std::string::npos;
                if (!valid || !project.raw_start(path.c_str())) {
                    emit("raw 0");
                } else {
                    std::uint64_t start_monotonic_ns = 0;
                    if (!monotonic_ns(start_monotonic_ns)) emit("raw unavailable");
                    else emit("raw 1 " + std::to_string(project.autonomous_time_at(start_monotonic_ns)) +
                              " " + std::to_string(start_monotonic_ns));
                }
            } else if (command == "18" && !(request >> extra)) {
                std::uint64_t stop_monotonic_ns = 0;
                if (!monotonic_ns(stop_monotonic_ns)) { emit("raw unavailable"); continue; }
                const auto stats = project.raw_stop();
                emit("raw " + std::to_string(stats[0]) + " " + std::to_string(stats[1]) + " " +
                     std::to_string(stats[2]) + " " +
                     std::to_string(project.autonomous_time_at(stop_monotonic_ns)) + " " +
                     std::to_string(stop_monotonic_ns));
            } else if (command == "prepare-bank" && (request >> text >> extra)) {
                const std::string base = text;
                const std::string target = extra;
                std::string remainder;
                std::getline(request, remainder);
                std::istringstream parameters(remainder);
                emit(project.prepare(base, target, parameters) ? "cal 0" : "cal rejected");
            } else if (command == "cal-boundary" && (request >> number) && !(request >> extra)) {
                emit(project.at_task_boundary(number) ? "cal 0" : "cal rejected");
            } else if (command == "cal-arm" && (request >> number) && !(request >> extra)) {
                emit(project.arm(number) ? "cal 0" : "cal rejected");
            } else if (command == "cal-apply" && (request >> number) && !(request >> extra)) {
                emit(project.apply_armed(number) ? "cal 0" : "cal rejected");
            } else if (command == "cal-resume" && (request >> text) && !(request >> extra)) {
                emit(project.resume(text) ? "cal 0" : "cal rejected");
            } else if (command == "activate" && !(request >> extra)) {
                emit(project.activate() ? "cal 0" : "cal rejected");
            } else if (command == "abort" && !(request >> extra)) {
                emit(project.abort() ? "cal 0" : "cal rejected");
            } else if ((command == "owner-time" || command == "owner-status") && !(request >> extra)) {
                const auto& status = project.autonomous_status();
                std::array<char, 2048> line{};
                int length = std::snprintf(line.data(), line.size(),
                    "owner %u %u %llu %llu %llu %llu %llu %llu %llu %u %u %llu %llu",
                    status.running, status.faulted,
                    static_cast<unsigned long long>(status.logical_time_ns),
                    static_cast<unsigned long long>(status.elapsed_ns),
                    static_cast<unsigned long long>(status.executed),
                    static_cast<unsigned long long>(status.missed),
                    static_cast<unsigned long long>(status.last_dispatch_lateness_ns),
                    static_cast<unsigned long long>(status.max_dispatch_lateness_ns),
                    static_cast<unsigned long long>(status.next_deadline_monotonic_ns),
                    status.failed_task, status.failed_status,
                    static_cast<unsigned long long>(dropped_replies),
                    static_cast<unsigned long long>(status.logical_origin_ns));
                if (length <= 0 || static_cast<std::size_t>(length) >= line.size()) emit("owner status unavailable");
                else emit(std::string_view(line.data(), static_cast<std::size_t>(length)));
            } else if (command == "owner-counters" && !(request >> extra)) {
                const auto counts = project.native_publication_counts();
                const auto timing = project.native_timing_counts();
                const auto stages = project.native_timing_breakdown();
                std::uint64_t sample_monotonic_ns = 0;
                if (!monotonic_ns(sample_monotonic_ns)) emit("owner counters unavailable");
                else {
                    std::string response = "owner-counters " + std::to_string(counts[0]) + " " +
                        std::to_string(counts[1]) + " " +
                        std::to_string(project.autonomous_time_at(sample_monotonic_ns)) + " " +
                        std::to_string(sample_monotonic_ns) + " " +
                        std::to_string(project.timing_enabled_value()) + " " +
                        std::to_string(timing[0]) + " " + std::to_string(timing[1]) + " " +
                        std::to_string(timing[2]);
                    for (const auto value : stages) response += " " + std::to_string(value);
                    emit(response);
                }
            } else if (command == "owner-output" && !(request >> extra)) {
                emit(project.valid_primary_output() ? "owner-output 1" : "owner-output 0");
            } else if (command == "owner-ingress-time" && !(request >> extra)) {
                std::uint64_t ingress_ns = 0;
                if (!monotonic_ns(ingress_ns)) emit("owner-ingress unavailable");
                else emit("owner-ingress " + std::to_string(project.autonomous_time_at(ingress_ns)));
            } else if (command == "core-counters" && !(request >> extra)) {
                std::array<char, 256> line{};
                int length = std::snprintf(line.data(), line.size(), "core ");
                std::string result = "core ";
                for (const auto byte : project.source_boot()) {
                    char hex[3]{}; std::snprintf(hex, sizeof hex, "%02x", unsigned(byte)); result += hex;
                }
                result += " " + std::to_string(project.deployment_generation_value());
                for (const auto count : project.rx_counts_value()) result += " " + std::to_string(count);
                (void)length;
                emit(result);
            } else if (command == "core-snapshot" && request >> number && number == 1 && !(request >> extra)) {
                emit(project.core_snapshot_v1());
#if defined(__linux__)
            } else if (command == "capture-start") {
                unsigned task = 0, depth = 0, count = 0;
                std::string path_hex, digest;
                bool valid = static_cast<bool>(request >> task >> path_hex >> depth >> digest >> count) &&
                             count > 0 && count <= vclp::capture::HostProfileB::max_channels &&
                             path_hex.size() <= 8192;
                ParameterRevision revision{};
                std::vector<vclp::capture::HostProfileB::Binding> selection;
                if (valid) selection.reserve(count);
                unsigned slot = 0, type = 0;
                valid = valid && hex_bytes(digest, revision);
                for (unsigned index = 0; index < count && valid; ++index) {
                    valid = static_cast<bool>(request >> slot >> type) && slot <= UINT16_MAX && type <= UINT8_MAX;
                    if (valid) selection.push_back({static_cast<std::uint16_t>(slot),
                                                    static_cast<std::uint8_t>(type), 1});
                }
                valid = valid && !(request >> extra) && depth > 0 && depth <= 64 &&
                        path_hex.size() % 2 == 0;
                std::string path(path_hex.size() / 2, '\0');
                valid = valid && hex_bytes(path_hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                        path.find('\0') == std::string::npos;
                if (!valid || !project.capture_start(task, path.c_str(), selection, depth, revision)) {
                    emit("capture rejected");
                } else {
                    std::uint64_t start_monotonic_ns = 0;
                    if (!monotonic_ns(start_monotonic_ns)) emit("capture rejected");
                    else emit("capture 1 " + std::to_string(project.autonomous_time_at(start_monotonic_ns)) +
                              " " + std::to_string(start_monotonic_ns));
                }
            } else if (command == "capture-status" || command == "capture-stop") {
                unsigned task = 0, high_water = 0;
                std::uint64_t accepted = 0, lost = 0;
                std::size_t pool_bytes = 0;
                bool drained = false, failed = false;
                const bool valid = static_cast<bool>(request >> task) && !(request >> extra) &&
                                   project.capture_stats(task, accepted, lost, high_water, pool_bytes,
                                                         drained, failed);
                std::uint64_t stop_monotonic_ns = 0;
                if (valid && command == "capture-stop" && !monotonic_ns(stop_monotonic_ns)) {
                    emit("capture rejected");
                    continue;
                }
                if (valid && command == "capture-stop") {
                    project.capture_stop(task);
                    project.capture_stats(task, accepted, lost, high_water, pool_bytes, drained, failed);
                }
                if (!valid) emit("capture rejected");
                else if (command == "capture-stop") {
                    emit("capture " + std::to_string(accepted) + " " + std::to_string(lost) + " " +
                         std::to_string(high_water) + " " + std::to_string(pool_bytes) + " " +
                         std::to_string(drained) + " " + std::to_string(failed) + " " +
                         std::to_string(project.autonomous_time_at(stop_monotonic_ns)) + " " +
                         std::to_string(stop_monotonic_ns));
                } else emit("capture " + std::to_string(accepted) + " " + std::to_string(lost) + " " +
                            std::to_string(high_water) + " " + std::to_string(pool_bytes) + " " +
                            std::to_string(drained) + " " + std::to_string(failed));
            } else if (command == "capture-revision") {
                unsigned task = 0;
                std::string digest;
                ParameterRevision revision{};
                const bool valid = static_cast<bool>(request >> task >> digest) && !(request >> extra) &&
                                   hex_bytes(digest, revision) && project.capture_revision(task, revision);
                emit(valid ? "capture 1" : "capture rejected");
            } else if ((command == "capture-group-status" || command == "capture-group-stop") &&
                       (request >> group) && !(request >> extra)) {
                ProjectRuntime::ProfileBStatus native{};
                const auto& timing = project.periodic_capture_status(group);
                const bool valid = group < 4 &&
                    (command != "capture-group-stop" || project.capture_group_stop(group)) &&
                    project.capture_group_status(group, native);
                if (!valid) emit("capture-group rejected");
                else {
                    std::array<char, 512> line{};
                    const int length = std::snprintf(line.data(), line.size(),
                        "capture-group %u %u %u %llu %llu %u %zu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
                        native.active, native.failed, native.drained,
                        static_cast<unsigned long long>(native.accepted),
                        static_cast<unsigned long long>(native.lost), native.high_water, native.pool_bytes,
                        static_cast<unsigned long long>(timing.interval_ns),
                        static_cast<unsigned long long>(timing.scheduled),
                        static_cast<unsigned long long>(timing.missed),
                        static_cast<unsigned long long>(timing.unavailable),
                        static_cast<unsigned long long>(timing.last_capture_ns),
                        static_cast<unsigned long long>(timing.last_lateness_ns),
                        static_cast<unsigned long long>(timing.max_lateness_ns),
                        static_cast<unsigned long long>(timing.last_capture_monotonic_ns),
                        static_cast<unsigned long long>(timing.fresh_values),
                        static_cast<unsigned long long>(timing.distinct_source_commits),
                        static_cast<unsigned long long>(native.event_suppressed),
                        static_cast<unsigned long long>(native.conditional_suppressed));
                    if (length <= 0 || static_cast<std::size_t>(length) >= line.size()) emit("capture-group status unavailable");
                    else emit(std::string_view(line.data(), static_cast<std::size_t>(length)));
                }
            } else if (command == "capture-group-start") {
                unsigned block_count = 0, count = 0, condition_count = 0, fifo_bytes = 0;
            std::uint64_t interval = 0, phase = 0, burst_interval = 0, burst_duration = 0;
                std::string path_hex;
                bool valid = static_cast<bool>(request >> group >> path_hex >> interval >> phase >> fifo_bytes >> block_count >> count >> condition_count >> burst_interval >> burst_duration) &&
                             group < 4 && count > 0 && count <= vclp::capture::HostProfileB::max_channels &&
                             condition_count <= vclp::capture::HostProfileB::max_channels &&
                             path_hex.size() <= 8192;
                std::vector<ProjectRuntime::ProfileBSelection> selection;
                std::vector<vclp::capture::HostProfileB::ConditionBinding> conditions;
                if (valid) selection.reserve(count);
                unsigned slot = 0, type = 0, task = 0;
                unsigned mode = 0;
                std::uint32_t context = 0;
                std::uint64_t event_interval = 0, delta_bits = 0, hysteresis_bits = 0;
                for (unsigned index = 0; index < count && valid; ++index) {
                    unsigned condition = UINT32_MAX;
                    valid = static_cast<bool>(request >> slot >> type >> task >> context >> mode >>
                                              event_interval >> delta_bits >> hysteresis_bits >> condition) &&
                            slot <= UINT16_MAX && type <= UINT8_MAX && mode <= 3;
                    if (valid) selection.push_back({static_cast<std::uint16_t>(slot),
                                                    static_cast<std::uint8_t>(type), context, task,
                                                    static_cast<vclp::capture::HostProfileB::SamplingMode>(mode),
                                                    event_interval, delta_bits, hysteresis_bits, condition});
                }
                for (unsigned index = 0; index < condition_count && valid; ++index) {
                    unsigned condition_slot = 0, condition_type = 0;
                    std::uint32_t condition_context = 0;
                    valid = static_cast<bool>(request >> condition_slot >> condition_type >> condition_context) &&
                            condition_slot <= UINT16_MAX && condition_type <= UINT8_MAX;
                    if (valid) conditions.push_back({static_cast<std::uint16_t>(condition_slot),
                                                     static_cast<std::uint8_t>(condition_type), condition_context});
                }
                valid = valid && !(request >> extra) && path_hex.size() % 2 == 0;
                std::string path(path_hex.size() / 2, '\0');
                valid = valid && hex_bytes(path_hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                        path.find('\0') == std::string::npos;
                emit(valid && project.capture_group_start(group, path.c_str(), interval, phase,
                                                          fifo_bytes, block_count, selection, conditions,
                                                          burst_interval, burst_duration)
                         ? "capture-group 1" : "capture-group rejected");
            } else if (command == "capture-group-burst") {
                std::uint64_t now = 0;
                const bool valid = static_cast<bool>(request >> group) && !(request >> extra) &&
                                   monotonic_ns(now) && project.capture_group_burst(group, now);
                emit(valid ? "capture-group-burst 1 " + std::to_string(now)
                           : "capture-group-burst rejected");
            } else if (command == "capture-group-revision" && (request >> group >> text) && !(request >> extra)) {
                ParameterRevision revision{};
                emit(hex_bytes(text, revision) && project.capture_group_revision(group, revision)
                         ? "capture-group 1" : "capture-group rejected");
            } else if (command == "publication-start" || command == "publication-select") {
                unsigned depth = 0, count = 0;
                std::string path_hex;
                bool valid = command == "publication-start"
                    ? static_cast<bool>(request >> path_hex >> depth >> count)
                    : static_cast<bool>(request >> count);
                valid = valid && count > 0 && count <= vclp::capture::HostPublication::max_selected_slots;
                std::vector<vclp::capture::HostPublication::Selection> selection;
                if (valid) selection.reserve(count);
                unsigned slot = 0, type = 0;
                for (unsigned index = 0; index < count && valid; ++index) {
                    valid = static_cast<bool>(request >> slot >> type) && slot <= UINT16_MAX && type <= UINT8_MAX;
                    if (valid) selection.push_back({static_cast<std::uint16_t>(slot), static_cast<std::uint8_t>(type)});
                }
                valid = valid && !(request >> extra);
                std::string path;
                if (valid && command == "publication-start") {
                    valid = depth > 0 && depth <= 64 && path_hex.size() % 2 == 0;
                    path.resize(path_hex.size() / 2);
                    valid = valid && hex_bytes(path_hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                            path.find('\0') == std::string::npos;
                }
                const bool accepted = valid && (command == "publication-start"
                    ? project.publication_start(path.c_str(), selection, depth)
                    : project.publication_select(selection));
                emit(accepted ? "publication 1" : "publication rejected");
            } else if (command == "publication-status" && !(request >> extra)) {
                const auto status = project.publication_status();
                std::array<char, 256> line{};
                const int length = std::snprintf(line.data(), line.size(),
                    "publication %u %u %llu %llu %u %u %u %zu", status.active, status.failed,
                    static_cast<unsigned long long>(status.accepted),
                    static_cast<unsigned long long>(status.lost), status.occupancy,
                    status.depth, status.high_water, status.capacity_bytes);
                if (length <= 0 || static_cast<std::size_t>(length) >= line.size()) emit("publication unavailable");
                else emit(std::string_view(line.data(), static_cast<std::size_t>(length)));
            } else if (command == "publication-stop" && !(request >> extra)) {
                project.publication_stop();
                emit("publication 1");
            } else if ((command == "frame" || command == "tick" || command == "advance" ||
                        command == "paced-run" || command == "capture-group-sample") ) {
                emit("unavailable in autonomous mode");
#endif
            } else {
                emit("unavailable in autonomous mode");
            }
            continue;
        }

        timespec timeout{0, 250'000'000};
        // The dispatch and capture work above may have consumed part of the
        // interval. Base this relative ppoll timeout on a fresh monotonic
        // sample so that owner work is not added to the intended sleep.
        if (!monotonic_ns(now)) return 3;
        const auto& status = project.autonomous_status();
        if (status.running && status.next_deadline_monotonic_ns > now) {
            const auto remaining = status.next_deadline_monotonic_ns - now;
            timeout.tv_sec = static_cast<time_t>(remaining / 1'000'000'000ULL);
            timeout.tv_nsec = static_cast<long>(remaining % 1'000'000'000ULL);
        } else if (status.running) timeout = {};
        if (input_closed && !running) break;
        if (input_closed) {
            ppoll(nullptr, 0, &timeout, nullptr);
            continue;
        }
        pollfd descriptor{STDIN_FILENO, POLLIN, 0};
        const int ready = ppoll(&descriptor, 1, &timeout, nullptr);
        if (ready < 0) {
            if (errno == EINTR) continue;
            return 3;
        }
        if (!ready || !(descriptor.revents & (POLLIN | POLLHUP | POLLERR))) continue;
        std::array<char, 16384> input{};
        const auto count = ::read(STDIN_FILENO, input.data(), input.size());
        if (count <= 0) { input_closed = true; continue; }
        const auto size = static_cast<std::size_t>(count);
        if (size > (1U << 20) - pending.size()) {
            pending.clear();
            overflow = true;
        } else if (!overflow) {
            pending.append(input.data(), size);
        }
    }
    fcntl(STDOUT_FILENO, F_SETFL, old_flags);
    return 0;
#endif
}

int serve(ProjectRuntime& project, bool deferred, bool autonomous_mode = false) {
#if defined(__linux__)
    if (autonomous_mode) return serve_autonomous(project, deferred);
#else
    if (autonomous_mode) return 2;
#endif
    std::vector<char> line(1024 * 1024);
    std::puts(deferred ? "loaded" : "ready");
    std::fflush(stdout);
    while (std::fgets(line.data(), line.size(), stdin)) {
        const auto input = std::string_view(line.data());
        if (!input.ends_with('\n')) return 2;
        std::istringstream request{std::string(input)};
        std::string command, base, target, extra;
        std::uint64_t bits = 0, number = 0;
        unsigned bus, id, flags;
        request >> command;
        if (command == "quit" && !(request >> extra)) break;
        if (command == "begin" && deferred && !(request >> extra)) {
            if (!project.start()) {
                std::puts("startup rejected");
                std::fflush(stdout);
                return 5;
            }
            deferred = false;
            std::puts("ready");
        } else if (command == "frame" && request >> base && !(request >> extra)) {
            if (!project.frame(base, true)) std::puts("frame rejected");
        } else if (command == "paced-run" && request >> bits && !(request >> extra)) {
            std::uint64_t releases = 0, late = 0, max_late_ns = 0, elapsed_ns = 0, failed_at = 0;
            std::uint32_t failed_task = 0;
            unsigned failed_status = 0;
            if (project.run_paced(bits, releases, late, max_late_ns, elapsed_ns, failed_at,
                                  failed_task, failed_status))
                std::printf("paced %llu %llu %llu %llu\n", static_cast<unsigned long long>(releases),
                            static_cast<unsigned long long>(late), static_cast<unsigned long long>(max_late_ns),
                            static_cast<unsigned long long>(elapsed_ns));
            else std::printf("paced rejected %llu %llu %u %u\n", static_cast<unsigned long long>(failed_at),
                             static_cast<unsigned long long>(project_tick_ns), failed_task, failed_status);
        } else if (command == "rx" && request >> bus >> id >> flags >> bits >> base && !(request >> extra)) {
            const bool valid = bus < 4 && !(flags & ~13U) && id <= ((flags & 1) ? 0x1fffffffU : 0x7ffU);
            std::puts(valid && project.ingest(base, bus, id, flags, bits) ? "rx 0" : "rx rejected");
        } else if (command == "sample" && request >> bus >> id >> flags >> base && !(request >> extra)) {
            if (bus >= 4 || (flags & ~13U) || id > ((flags & 1) ? 0x1fffffffU : 0x7ffU) ||
                !project.frame(base, true, true, bus, id, flags)) std::puts("frame rejected");
        } else if (command == "tick" && request >> bus >> id >> flags >> base && !(request >> extra)) {
            const bool valid = bus < 4 && !(flags & ~13U) &&
                id <= ((flags & 1) ? 0x1fffffffU : 0x7ffU);
            std::puts(valid && project.tick(base, bus, id, flags) ? "tick 0" : "tick rejected");
        } else if (command == "core-counters" && !(request >> extra)) {
            std::printf("core ");
            for (const auto byte : project.source_boot()) std::printf("%02x", unsigned(byte));
            std::printf(" %u", project.deployment_generation_value());
            for (const auto count : project.rx_counts_value())
                std::printf(" %llu", static_cast<unsigned long long>(count));
            std::putchar('\n');
        } else if (command == "core-snapshot" && request >> number && number == 1 && !(request >> extra)) {
            std::puts(project.core_snapshot_v1().c_str());
        } else if (command == "17") {
            std::string hex;
            if (!(request >> hex) || (request >> extra) || hex.empty() || hex.size() > 8192 || hex.size() % 2) {
                std::puts("raw 0");
            } else {
                std::string path(hex.size() / 2, '\0');
                const bool valid = hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                                   path.find('\0') == std::string::npos && project.raw_start(path.c_str());
                std::puts(valid ? "raw 1" : "raw 0");
            }
        } else if (command == "18" && !(request >> extra)) {
            const auto stats = project.raw_stop();
            std::printf("raw %llu %llu %u\n", static_cast<unsigned long long>(stats[0]),
                        static_cast<unsigned long long>(stats[1]), static_cast<unsigned>(stats[2]));
        } else if (command == "deployment" && !(request >> extra)) {
            project.show_deployment();
        } else if (command == "snapshot" && !(request >> extra)) {
            if (!project.snapshot()) std::puts("snapshot unavailable");
        } else if (command == "advance" && request >> bits && !(request >> extra)) {
            if (!project.advance(bits)) std::puts("advance rejected");
        } else if (command == "stim") {
            unsigned task, slot, kind;
            vclp::signal_store::Replacement value{};
            value.value.quality = vclp::signal_store::kQualityValid;
            const bool ok = request >> task >> slot >> kind >> value.source_id >> value.value.source_ns
                                    >> value.valid_until_ns >> value.value.bits && !(request >> extra) &&
                            project.substitute(task, slot, kind, value);
            std::puts(ok ? "stim 0" : "stim rejected");
        } else if (command == "input-view" && request >> bus >> id && !(request >> extra)) {
            if (!project.input_view(bus, id)) std::puts("input-view unavailable");
        } else if (command == "bus" && request >> bus >> flags && !(request >> extra)) {
            std::puts(flags <= 1 && project.controller(bus, flags) ? "bus 0" : "bus rejected");
        } else if ((command == "tx-drain" || command == "tx-stats") && !(request >> extra)) {
            project.transmit(command == "tx-drain");
        } else if (command == "peer") {
            unsigned source, stream, generation, epoch, sequence;
            const bool ok = request >> source >> stream >> generation >> epoch >> sequence &&
                            project.peer(source, stream, generation, epoch, sequence, request);
            std::puts(ok ? "peer 0" : "peer rejected");
        } else if (command == "prepare-bank" && request >> base >> target) {
            std::puts(project.prepare(base, target, request) ? "cal 0" : "cal rejected");
        } else if (command == "cal-boundary" && request >> bits && !(request >> extra)) {
            std::puts(project.at_task_boundary(bits) ? "cal 0" : "cal rejected");
        } else if (command == "cal-arm" && request >> bits && !(request >> extra)) {
            std::puts(project.arm(bits) ? "cal 0" : "cal rejected");
        } else if (command == "cal-apply" && request >> bits && !(request >> extra)) {
            std::puts(project.apply_armed(bits) ? "cal 0" : "cal rejected");
        } else if (command == "cal-resume" && request >> base && !(request >> extra)) {
            std::puts(project.resume(base) ? "cal 0" : "cal rejected");
        } else if (command == "activate" && !(request >> extra)) {
            std::puts(project.activate() ? "cal 0" : "cal rejected");
        } else if (command == "abort" && !(request >> extra)) {
            std::puts(project.abort() ? "cal 0" : "cal rejected");
        } else if (command == "lookups" && !(request >> extra)) {
            project.show_lookups();
        } else if (command == "revision" && !(request >> extra)) {
            project.show_revision();
#if defined(__linux__)
        } else if (command == "publication-start" || command == "publication-select") {
            unsigned depth = 0, count = 0;
            std::string hex;
            bool valid = true;
            if (command == "publication-start")
                valid = static_cast<bool>(request >> hex >> depth >> count) && hex.size() <= 8192;
            else
                valid = static_cast<bool>(request >> count);
            valid = valid && count > 0 && count <= vclp::capture::HostPublication::max_selected_slots;
            std::vector<vclp::capture::HostPublication::Selection> selection;
            if (valid) selection.reserve(count);
            unsigned slot = 0, type = 0;
            for (unsigned index = 0; index < count && valid; ++index) {
                valid = static_cast<bool>(request >> slot >> type) && slot <= UINT16_MAX && type <= UINT8_MAX;
                if (valid) selection.push_back({static_cast<std::uint16_t>(slot), static_cast<std::uint8_t>(type)});
            }
            valid = valid && !(request >> extra);
            std::string path;
            if (valid && command == "publication-start") {
                path.resize(hex.size() / 2);
                valid = hex.size() % 2 == 0 &&
                    hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                    path.find('\0') == std::string::npos;
            }
            const bool ok = valid && (command == "publication-start"
                ? depth > 0 && depth <= 64 && project.publication_start(path.c_str(), selection, depth)
                : project.publication_select(selection));
            std::puts(ok ? "publication 1" : "publication rejected");
        } else if (command == "publication-status" && !(request >> extra)) {
            const auto status = project.publication_status();
            std::printf("publication %u %u %llu %llu %u %u %u %zu\n", status.active, status.failed,
                        static_cast<unsigned long long>(status.accepted),
                        static_cast<unsigned long long>(status.lost), status.occupancy,
                        status.depth, status.high_water, status.capacity_bytes);
        } else if (command == "publication-stop" && !(request >> extra)) {
            project.publication_stop();
            std::puts("publication 1");
#endif
        } else if (command == "capture-start") {
            unsigned task, depth, count;
            std::string hex, digest;
            if (!(request >> task >> hex >> depth >> digest >> count) ||
                count == 0 || count > vclp::capture::HostProfileB::max_channels || hex.size() > 8192) {
                std::puts("capture rejected");
            } else {
                vclp::runtime::ParameterRevision revision{};
                std::vector<vclp::capture::HostProfileB::Binding> selection;
                selection.reserve(count);
                unsigned slot, type;
                bool valid = hex_bytes(digest, revision);
                for (unsigned index = 0; index < count && valid; ++index) {
                    valid = static_cast<bool>(request >> slot >> type) && slot <= UINT16_MAX && type <= UINT8_MAX;
                    if (valid) selection.push_back({static_cast<std::uint16_t>(slot), static_cast<std::uint8_t>(type), 1});
                }
                valid = valid && !(request >> extra);
                std::string path(hex.size() / 2, '\0');
                valid = valid && hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                        path.find('\0') == std::string::npos;
                std::puts(valid && depth > 0 && depth <= 64 &&
                          project.capture_start(task, path.c_str(), selection, depth, revision)
                              ? "capture 1" : "capture rejected");
            }
        } else if (command == "capture-status" || command == "capture-stop") {
            unsigned task;
            std::uint64_t accepted = 0, lost = 0;
            unsigned high_water = 0;
            std::size_t pool_bytes = 0;
            bool drained = false, failed = false;
            const bool valid = static_cast<bool>(request >> task) && !(request >> extra) &&
                               project.capture_stats(task, accepted, lost, high_water, pool_bytes,
                                                     drained, failed);
            if (valid && command == "capture-stop") {
                project.capture_stop(task);
                project.capture_stats(task, accepted, lost, high_water, pool_bytes, drained, failed);
            }
            if (valid) std::printf("capture %llu %llu %u %zu %u %u\n",
                                   static_cast<unsigned long long>(accepted),
                                   static_cast<unsigned long long>(lost), high_water, pool_bytes,
                                   unsigned(drained), unsigned(failed));
            else std::puts("capture rejected");
        } else if (command == "capture-revision") {
            unsigned task;
            std::string digest;
            ParameterRevision revision{};
            const bool valid = static_cast<bool>(request >> task >> digest) && !(request >> extra) &&
                               hex_bytes(digest, revision) && project.capture_revision(task, revision);
            std::puts(valid ? "capture 1" : "capture rejected");
#if defined(__linux__)
        } else if (command == "capture-group-start") {
            unsigned group, fifo_bytes, block_count, count, condition_count;
            std::uint64_t interval, phase, burst_interval, burst_duration;
            std::string hex;
            std::vector<ProjectRuntime::ProfileBSelection> selection;
            bool valid = static_cast<bool>(request >> group >> hex >> interval >> phase >> fifo_bytes >> block_count >> count >> condition_count >> burst_interval >> burst_duration) &&
                         group < 4 && hex.size() <= 8192 && count > 0 &&
                         condition_count <= vclp::capture::HostProfileB::max_channels &&
                         count <= vclp::capture::HostProfileB::max_channels;
            if (valid) selection.reserve(count);
            std::vector<vclp::capture::HostProfileB::ConditionBinding> conditions;
            unsigned slot, type, task;
            unsigned mode;
            std::uint32_t context;
            std::uint64_t event_interval, delta_bits, hysteresis_bits;
            for (unsigned index = 0; index < count && valid; ++index) {
                unsigned condition = UINT32_MAX;
                valid = static_cast<bool>(request >> slot >> type >> task >> context >> mode >>
                                          event_interval >> delta_bits >> hysteresis_bits >> condition) &&
                        slot <= UINT16_MAX && type <= UINT8_MAX && mode <= 3;
                if (valid) selection.push_back({static_cast<std::uint16_t>(slot),
                                                static_cast<std::uint8_t>(type), context, task,
                                                static_cast<vclp::capture::HostProfileB::SamplingMode>(mode),
                                                event_interval, delta_bits, hysteresis_bits, condition});
            }
            for (unsigned index = 0; index < condition_count && valid; ++index) {
                unsigned condition_slot, condition_type;
                std::uint32_t condition_context;
                valid = static_cast<bool>(request >> condition_slot >> condition_type >> condition_context) &&
                        condition_slot <= UINT16_MAX && condition_type <= UINT8_MAX;
                if (valid) conditions.push_back({static_cast<std::uint16_t>(condition_slot),
                                                 static_cast<std::uint8_t>(condition_type), condition_context});
            }
            valid = valid && !(request >> extra);
            std::string path(hex.size() / 2, '\0');
            valid = valid && hex.size() % 2 == 0 &&
                    hex_bytes(hex, {reinterpret_cast<std::uint8_t*>(path.data()), path.size()}) &&
                    path.find('\0') == std::string::npos;
            const bool ok = valid && fifo_bytes >= 4096 && fifo_bytes <= 65536 &&
                            block_count > 0 && block_count <= 64 &&
                            project.capture_group_start(group, path.c_str(), interval, phase,
                                                        fifo_bytes, block_count, selection, conditions,
                                                        burst_interval, burst_duration);
            std::puts(ok ? "capture-group 1" : "capture-group rejected");
        } else if (command == "capture-group-burst") {
            unsigned group;
            std::uint64_t now = 0;
            const bool valid = static_cast<bool>(request >> group) && !(request >> extra) &&
                               monotonic_ns(now) && project.capture_group_burst(group, now);
            if (valid) std::printf("capture-group-burst 1 %llu\n",
                                   static_cast<unsigned long long>(now));
            else std::puts("capture-group-burst rejected");
        } else if (command == "capture-group-sample") {
            unsigned group;
            std::uint64_t time;
            vclp::capture::HostProfileB::SampleResult result{};
            const bool valid = static_cast<bool>(request >> group >> time) && !(request >> extra) &&
                               project.capture_group_sample(group, time, result);
            if (!valid) std::puts("capture-group rejected");
            else if (result == vclp::capture::HostProfileB::SampleResult::accepted)
                std::puts("sampled 1");
            else if (result == vclp::capture::HostProfileB::SampleResult::lost)
                std::puts("sampled 2");
            else std::puts("sampled 0");
        } else if (command == "capture-group-status" || command == "capture-group-stop") {
            unsigned group;
            ProjectRuntime::ProfileBStatus status{};
            bool valid = static_cast<bool>(request >> group) && !(request >> extra) && group < 4;
            if (valid && command == "capture-group-stop")
                valid = project.capture_group_stop(group);
            valid = valid && project.capture_group_status(group, status);
            if (!valid) std::puts("capture-group rejected");
            else std::printf("capture-group %u %u %u %llu %llu %u %zu %llu %llu\n", status.active, status.failed,
                             status.drained,
                             static_cast<unsigned long long>(status.accepted),
                             static_cast<unsigned long long>(status.lost), status.high_water,
                             status.pool_bytes,
                             static_cast<unsigned long long>(status.event_suppressed),
                             static_cast<unsigned long long>(status.conditional_suppressed));
        } else if (command == "capture-group-revision") {
            unsigned group;
            std::string digest;
            ParameterRevision revision{};
            const bool valid = static_cast<bool>(request >> group >> digest) && !(request >> extra) &&
                               hex_bytes(digest, revision) && project.capture_group_revision(group, revision);
            std::puts(valid ? "capture-group 1" : "capture-group rejected");
#endif
        } else {
            std::puts("invalid request");
        }
        std::fflush(stdout);
    }
    return 0;
}

} // namespace

int main(int argc, char** argv) {
    if (argc < 2 || argc > 5) return 2;
    const std::string_view argument(argv[1]);
    SourceIdentity identity{.time_domain = 1, .node = 1, .core = project_core, .task = 9};
    unsigned node = 0;
    std::uint64_t anchor = 0;
    std::uint32_t deployment_generation = 0;
    if (argument == "--rt-a" || argument == "--rt-b") {
        if (!project_distributed || argc != 5) return 2;
        node = argument == "--rt-a" ? 1 : 2;
        identity.node = static_cast<std::uint8_t>(node);
        const std::string_view stamp(argv[3]), generation(argv[4]);
        const auto result = std::from_chars(stamp.data(), stamp.data() + stamp.size(), anchor);
        const auto deploy = std::from_chars(generation.data(), generation.data() + generation.size(),
                                            deployment_generation);
        if (result.ec != std::errc{} || result.ptr != stamp.end() ||
            deploy.ec != std::errc{} || deploy.ptr != generation.end() || deployment_generation == 0) return 2;
    }
    const bool autonomous_mode = argument == "--autonomous-stream" || argument == "--autonomous-load";
    const bool deferred = argument == "--load" || argument == "--autonomous-load" || node;
    const bool streaming = deferred || argument == "--stream" || autonomous_mode;
    if (streaming) {
        if (argc != (node ? 5 : 3) || !hex_bytes(argv[2], identity.boot)) return 2;
    } else if (argc != 2) {
        return 2;
    }
    ProjectRuntime project(identity, node, anchor, deployment_generation);
    if (!project.load()) return 5;
    if (!deferred && !project.start()) {
        project.stop();
        return 5;
    }
    const int status = streaming ? serve(project, deferred, autonomous_mode) : (project.frame(argument, false) ? 0 : 7);
    return project.stop() ? status : 8;
}
