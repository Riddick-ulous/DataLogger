#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/scheduler/host.hpp"

struct ProjectAppSpec {
    const vclp_app_desc_v1_t* (*descriptor)();
    std::span<const vclp::runtime::Binding> bindings;
    unsigned tag, slot, task;
    std::uint8_t type, core;
    std::uint64_t period;
};
#include "project_bindings.hpp"

#include <bit>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string_view>

namespace {

using namespace vclp::runtime;

bool hex_bytes(std::string_view text, std::span<std::uint8_t> bytes) {
    if (text.size() != bytes.size() * 2) return false;
    for (auto& byte : bytes) {
        const auto [end, error] = std::from_chars(text.data(), text.data() + 2, byte, 16);
        if (error != std::errc{} || end != text.data() + 2) return false;
        text.remove_prefix(2);
    }
    return true;
}

// Scheduler callback for an independently loaded native application. Commit
// publication runs on the same host dispatch strand before a dependent release.
class ScheduledApplication {
public:
    ScheduledApplication(vclp::signal_store::Store& store, SourceIdentity source, unsigned slot, unsigned owner)
        : source(source), slot(slot), receiver(store, ring, owner, 1, source) {}

    bool start(vclp::scheduler::HostScheduler& scheduler, std::uint64_t period) {
        if (loader.app().init() != VCLP_OK) return false;
        if (loader.app().start() != VCLP_OK) {
            if (loader.app().shutdown_after_failed_start() == VCLP_OK) loader.unload();
            return false;
        }
        scheduler.add({.id = source.task, .core = source.core, .period_ns = period,
                       .deadline_ns = period, .context = reinterpret_cast<vclp_ctx_t*>(this),
                       .dispatch = [](vclp_ctx_t* context, std::uint32_t task, std::uint64_t time,
                                      bool met) noexcept {
                           auto& app = *reinterpret_cast<ScheduledApplication*>(context);
                           const auto status = app.loader.app().step(task, time, met);
                           if (status != VCLP_OK) return status;
                           return app.receiver.receive_commit([&](auto, const CommitIdentity& identity) noexcept {
                               app.latest = identity;
                           });
                       }});
        return true;
    }

    bool stop() {
        return loader.app().stop() == VCLP_OK && loader.app().shutdown() == VCLP_OK &&
               loader.unload() == VCLP_OK;
    }

    SourceIdentity source;
    unsigned slot;
    StaticLoader loader;
    BatchRing ring{2, 1};
    StoreReceiver receiver;
    std::optional<CommitIdentity> latest;
};

class ProjectRuntime {
public:
    explicit ProjectRuntime(const SourceIdentity& identity) : primary(store, identity, output_slot, 2) {}
    bool start() {
        const ParameterValue parameter{gain_token, 10, std::bit_cast<std::uint64_t>(project_gain)};
        for (auto slot : project_input_slots)
            if (!store.configure(slot, 1, 10)) return false;
        bind_project_routes(store, routes);
        if (!store.configure(output_slot, 2, 10) ||
            primary.loader.load_initialized({1, 1}, vclp_get_app_v1(), project_bindings, store, primary.ring,
                                            {.outputs = 1}, primary.source, project_revision, {&parameter, 1}) != VCLP_OK ||
            !bind_freshness(primary.loader, project_bindings) ||
            !primary.start(scheduler, project_period_ns)) return false;
        for (const auto& spec : project_aux_specs) {
            auto identity = primary.source;
            identity.task = spec.task;
            identity.core = spec.core;
            const auto owner = spec.tag + 1;
            if (!store.configure(spec.slot, owner, spec.type)) {
                stop();
                return false;
            }
            auto app = std::make_unique<ScheduledApplication>(store, identity, spec.slot, owner);
            if (!app->loader.load({1, static_cast<std::uint16_t>(spec.tag)}, spec.descriptor(),
                                  spec.bindings, store, app->ring, {.outputs = 1}, identity) ||
                !bind_freshness(app->loader, spec.bindings) ||
                !app->start(scheduler, spec.period)) {
                stop();
                return false;
            }
            applications.push_back(std::move(app));
        }
        return true;
    }

    bool ingest(std::string_view payload, unsigned bus, unsigned id,
                unsigned flags, std::uint64_t stamp, bool require_match = false) {
        if (stamp < time || stamp < last_rx || stamp - time > project_period_ns ||
            payload.empty() || payload.size() > 128 || payload.size() % 2) return false;
        const auto length = static_cast<std::uint8_t>(payload.size() / 2);
        const bool fd = (flags & 4) != 0;
        vclp::can::Frame frame{.id = id, .sequence = sequence + 1,
                              .source_ns = stamp, .rx_ns = stamp,
                              .bus = static_cast<std::uint8_t>(bus), .length = length, .quality = 1,
                              .extended = (flags & 1) != 0};
        if (!hex_bytes(payload, std::span(frame.payload).first(frame.length))) return false;
        bool decoded = false;
        for (std::size_t i = 0; i < routes.size(); ++i) {
            if (project_wires[i].length != length || project_wires[i].fd != fd) continue;
            const auto outcome = routes[i].decode(frame);
            decoded |= outcome == vclp::can::Result::decoded;
        }
        if (require_match && !decoded) return false;
        ++sequence;
        last_rx = stamp;
        return true;
    }

    bool frame(std::string_view payload, bool status_line, bool snapshot = false,
               unsigned bus = project_bus, unsigned id = project_rx_id,
               unsigned flags = project_rx_flags) {
        const auto next = time + project_period_ns;
        if (payload != "-" && !ingest(payload, bus, id, flags, next, !snapshot)) return false;
        time = next;
        const auto& releases = scheduler.run_until(time);
        const bool scheduled = !releases.empty() && std::all_of(releases.begin(), releases.end(),
            [](const auto& release) { return release.status == VCLP_OK; });
        scheduler.clear_release_history();
        vclp::signal_store::Value output;
        const auto& report = primary.latest;
        if (!scheduled || !report || report->dispatch_ns != time || !store.read(output_slot, output)) return false;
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
                for (const auto& app : applications) {
                    vclp::signal_store::Value value;
                    if (app->latest && app->latest->dispatch_ns == time && store.read(app->slot, value)) {
                        std::putchar('|');
                        print_row(*app->latest, app->source.task, app->slot, value, std::nullopt);
                    }
                }
            }
            std::putchar('\n');
        } else {
            std::printf("%.17g\n", value);
        }
        return true;
    }

    bool prepare(std::string_view base_hex, std::string_view target_hex, std::uint64_t bits) {
        ParameterRevision base{}, target{};
        if (!std::isfinite(std::bit_cast<double>(bits)) || !hex_bytes(base_hex, base) ||
            !hex_bytes(target_hex, target) || base != revision || target == base)
            return false;
        const ParameterValue value{gain_token, 10, bits};
        if (primary.loader.prepare_parameters(base, target, {&value, 1}) != VCLP_OK) return false;
        pending = target;
        return true;
    }

    bool activate() {
        if (!pending || primary.loader.activate_parameters() != VCLP_OK) return false;
        revision = *pending;
        pending.reset();
        return true;
    }

    bool abort() {
        if (!pending || primary.loader.abort_parameters() != VCLP_OK) return false;
        pending.reset();
        return true;
    }

    void show_revision() const {
        std::printf("revision ");
        print_revision(revision);
    }

    bool stop() {
        bool stopped = true;
        for (auto it = applications.rbegin(); it != applications.rend(); ++it)
            stopped = (*it)->stop() && stopped;
        return primary.stop() && stopped;
    }

private:
    static bool bind_freshness(StaticLoader& loader, std::span<const Binding> bindings) {
        for (auto slot : project_input_slots)
            if (slot < bindings.size() && bindings[slot].readable &&
                !loader.set_input_freshness(slot, {project_max_age_ns, project_invalidate_stale})) return false;
        return true;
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
    std::vector<std::unique_ptr<ScheduledApplication>> applications;
    vclp::scheduler::HostScheduler scheduler{project_period_ns};
    std::uint32_t sequence = 0;
    std::uint64_t time = 0, last_rx = 0;
    ParameterRevision revision = project_revision;
    std::optional<ParameterRevision> pending;
};

int serve(ProjectRuntime& project) {
    char line[256];
    std::puts("ready");
    std::fflush(stdout);
    while (std::fgets(line, sizeof(line), stdin)) {
        const auto input = std::string_view(line);
        if (!input.ends_with('\n')) return 2;
        std::istringstream request{std::string(input)};
        std::string command, base, target, extra;
        std::uint64_t bits;
        unsigned bus, id, flags;
        request >> command;
        if (command == "quit" && !(request >> extra)) break;
        if (command == "frame" && request >> base && !(request >> extra)) {
            if (!project.frame(base, true)) std::puts("frame rejected");
        } else if (command == "rx" && request >> bus >> id >> flags >> bits >> base && !(request >> extra)) {
            const bool valid = bus < 4 && !(flags & ~13U) && id <= ((flags & 1) ? 0x1fffffffU : 0x7ffU);
            std::puts(valid && project.ingest(base, bus, id, flags, bits) ? "rx 0" : "rx rejected");
        } else if (command == "sample" && request >> bus >> id >> flags >> base && !(request >> extra)) {
            if (bus >= 4 || (flags & ~13U) || id > ((flags & 1) ? 0x1fffffffU : 0x7ffU) ||
                !project.frame(base, true, true, bus, id, flags)) std::puts("frame rejected");
        } else if (command == "prepare" && request >> base >> target >> bits && !(request >> extra)) {
            std::puts(project.prepare(base, target, bits) ? "cal 0" : "cal rejected");
        } else if (command == "activate" && !(request >> extra)) {
            std::puts(project.activate() ? "cal 0" : "cal rejected");
        } else if (command == "abort" && !(request >> extra)) {
            std::puts(project.abort() ? "cal 0" : "cal rejected");
        } else if (command == "revision" && !(request >> extra)) {
            project.show_revision();
        } else {
            std::puts("invalid request");
        }
        std::fflush(stdout);
    }
    return 0;
}

} // namespace

int main(int argc, char** argv) {
    if (argc < 2 || argc > 3) return 2;
    const std::string_view argument(argv[1]);
    SourceIdentity identity{.time_domain = 1, .node = 1, .core = project_core, .task = 9};
    if (argument == "--stream") {
        if (argc != 3 || !hex_bytes(argv[2], identity.boot)) return 2;
    } else if (argc != 2) {
        return 2;
    }
    ProjectRuntime project(identity);
    if (!project.start()) return 5;
    const int status = argument == "--stream" ? serve(project) : (project.frame(argument, false) ? 0 : 7);
    return project.stop() ? status : 8;
}
