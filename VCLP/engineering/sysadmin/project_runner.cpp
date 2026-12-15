#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/scheduler/host.hpp"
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

class ProjectRuntime {
public:
    explicit ProjectRuntime(const SourceIdentity& identity) : source(identity) {}
    bool start() {
        const ParameterValue parameter{gain_token, 10, std::bit_cast<std::uint64_t>(project_gain)};
        if (!store.configure(input_slot, 1, 10) || !store.configure(output_slot, 2, 10) ||
            loader.load_initialized({1, 1}, vclp_get_app_v1(), project_bindings, store, ring,
                                    {.outputs = 1}, source, project_revision, {&parameter, 1}) != VCLP_OK ||
            loader.app().init() != VCLP_OK || loader.app().start() != VCLP_OK) return false;
        scheduler.add({.id = source.task, .core = source.core, .period_ns = project_period_ns,
                       .deadline_ns = project_period_ns,
                       .context = reinterpret_cast<vclp_ctx_t*>(&loader),
                       .dispatch = [](vclp_ctx_t* context, std::uint32_t task, std::uint64_t time,
                                      bool met) noexcept {
                           return reinterpret_cast<StaticLoader*>(context)->app().step(task, time, met);
                       }});
        return true;
    }

    bool frame(std::string_view payload, bool status_line) {
        const auto next = time + project_period_ns;
        vclp::can::Frame frame{.id = project_rx_id, .sequence = sequence + 1,
                              .source_ns = next, .rx_ns = next, .bus = project_bus,
                              .length = 8, .quality = 1};
        if (!hex_bytes(payload, std::span(frame.payload).first(frame.length)) ||
            route.decode(frame) != vclp::can::Result::decoded) return false;
        time = next;
        ++sequence;
        const auto& releases = scheduler.run_until(time);
        bool scheduled = releases.size() == 1 && releases.front().status == VCLP_OK;
        scheduler.clear_release_history();
        std::optional<CommitIdentity> report;
        const auto received = receiver.receive_commit([&](auto, const CommitIdentity& identity) noexcept {
            report = identity;
        });
        vclp::signal_store::Value output;
        if (!scheduled || received != VCLP_OK || !report || !store.read(output_slot, output) ||
            !(output.quality & 1)) return false;
        const auto value = std::bit_cast<double>(output.bits);
        if (!std::isfinite(value)) return false;
        if (status_line) {
            std::printf("data ");
            for (auto byte : source.boot) std::printf("%02x", unsigned(byte));
            std::printf(",%u,%u,%u,%u,%llu,%llu,%llu,%u,0,%u,%llu,%llu,%u,%u,%u,%u;",
                        unsigned(source.node), unsigned(source.core), source.task, unsigned(source.time_domain),
                        static_cast<unsigned long long>(report->release_sequence),
                        static_cast<unsigned long long>(report->commit_sequence),
                        static_cast<unsigned long long>(report->dispatch_ns), report->generation, output_slot,
                        static_cast<unsigned long long>(output.bits), static_cast<unsigned long long>(output.source_ns),
                        output.source_seq, output.epoch, unsigned(output.quality), unsigned(output.type));
            if (report->parameter_revision) print_revision(*report->parameter_revision);
            else std::putchar('\n');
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
        if (loader.prepare_parameters(base, target, {&value, 1}) != VCLP_OK) return false;
        pending = target;
        return true;
    }

    bool activate() {
        if (!pending || loader.activate_parameters() != VCLP_OK) return false;
        revision = *pending;
        pending.reset();
        return true;
    }

    bool abort() {
        if (!pending || loader.abort_parameters() != VCLP_OK) return false;
        pending.reset();
        return true;
    }

    void show_revision() const {
        std::printf("revision ");
        print_revision(revision);
    }

    bool stop() {
        return loader.app().stop() == VCLP_OK && loader.app().shutdown() == VCLP_OK &&
               loader.unload() == VCLP_OK;
    }

private:
    static void print_revision(const ParameterRevision& digest) {
        for (const auto byte : digest) std::printf("%02x", unsigned(byte));
        std::putchar('\n');
    }

    vclp::signal_store::Store store{std::size(project_bindings)};
    vclp::can::RxRoute route{store, 1, 1, project_bus, project_rx_id, false, project_selector,
                             {project_signal}};
    BatchRing ring{2, 1};
    SourceIdentity source;
    StaticLoader loader;
    StoreReceiver receiver{store, ring, 2, 1, source};
    vclp::scheduler::HostScheduler scheduler{project_period_ns};
    std::uint32_t sequence = 0;
    std::uint64_t time = 0;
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
        request >> command;
        if (command == "quit" && !(request >> extra)) break;
        if (command == "frame" && request >> base && !(request >> extra)) {
            if (!project.frame(base, true)) std::puts("frame rejected");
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
