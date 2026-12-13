#include "reference_bindings.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"

#include <charconv>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>

extern "C" const vclp_app_desc_v1_t* reference_dynamics();
extern "C" const vclp_app_desc_v1_t* reference_traction();
extern "C" const vclp_app_desc_v1_t* reference_thermal();
extern "C" const vclp_app_desc_v1_t* reference_energy();

namespace {
using namespace vclp;

bool read_hex(std::string_view text, std::span<std::uint8_t> bytes) {
    if (text.size() != bytes.size() * 2) return false;
    for (auto& byte : bytes) {
        unsigned value = 0;
        auto result = std::from_chars(text.data(), text.data() + 2, value, 16);
        if (result.ec != std::errc{} || result.ptr != text.data() + 2) return false;
        byte = value;
        text.remove_prefix(2);
    }
    return true;
}

void hex(std::span<const std::uint8_t> bytes) {
    for (auto byte : bytes)
        std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
    std::cout << std::dec;
}

struct App {
    const ReferenceApp& plan;
    signal_store::Store& store;
    runtime::SourceIdentity identity;
    can::TxRoute route;
    can::TxPort tx;
    runtime::BatchRing ring{4, 1};
    runtime::StaticLoader loader;
    runtime::StoreReceiver receiver;
    can::RxRoute rx;
    std::uint64_t next_ns = 0;
    unsigned deadline_misses = 0;

    App(unsigned index, signal_store::Store& store, std::array<std::uint8_t, 16> boot,
        const vclp_app_desc_v1_t* descriptor)
        : plan(reference_apps[index]), store(store), identity{boot, 10, std::uint8_t(plan.node),
          std::uint8_t(plan.core), plan.task}, route{plan.tx, std::uint8_t(plan.core), 6},
          tx(1, 4, std::span{&route, 1}), receiver(store, ring, 2, 1, identity),
          rx(store, 1, 1, plan.core, plan.rx, false, {}, {{static_cast<std::uint16_t>(plan.input),
             plan.field, plan.factor, plan.offset, {}}}) {
        if (!store.configure(plan.input, 1, 10) || !store.configure(plan.output, 2, 10) ||
            (plan.peer != 65536 && !store.configure(plan.peer, 3, 10)))
            throw std::runtime_error("invalid reference slots");
        const auto token = ((index + 1) << 16) | plan.gain;
        runtime::ParameterValue gain{token, 10, std::bit_cast<std::uint64_t>(1.0)};
        if (loader.load_initialized({1, static_cast<std::uint16_t>(index + 1)}, descriptor,
            reference_bindings[index], store, ring, {.inputs=2, .outputs=1, .can_requests=1},
            identity, reference_revision, std::span{&gain, 1}) != VCLP_OK ||
            !loader.attach_can(tx) || loader.app().init() != VCLP_OK || loader.app().start() != VCLP_OK)
            throw std::runtime_error("reference lifecycle startup failed");
    }

    bool step(std::uint64_t now, bool deadline_met) {
        if (now != next_ns) return false;
        next_ns += plan.period;
        const auto status = loader.app().step(plan.task, now, deadline_met);
        if (status == VCLP_TIMEOUT) ++deadline_misses;
        std::cout << "step " << plan.core << ' ' << status << '\n';
        const auto publish = [&](std::span<const runtime::Output> batch, const runtime::CommitIdentity& id) noexcept {
            for (const auto& item : batch) {
                std::cout << "data ";
                hex(id.source.boot);
                const auto& v = item.value;
                std::cout << ',' << unsigned(id.source.node) << ',' << unsigned(id.source.core) << ','
                          << id.source.task << ',' << id.source.time_domain << ',' << id.release_sequence << ','
                          << id.commit_sequence << ',' << id.dispatch_ns << ',' << id.generation << ",0,"
                          << item.slot << ',' << v.bits << ',' << v.source_ns << ',' << v.source_seq << ','
                          << v.epoch << ',' << unsigned(v.quality) << ',' << unsigned(v.type) << ';';
                hex(*id.parameter_revision);
                std::cout << '\n';
            }
        };
        auto committed = receiver.receive_commit(publish);
        if (committed != VCLP_OK && committed != VCLP_NOT_FOUND) return false;
        while (tx.drain(1, [&](const auto& request) {
            std::cout << "tx " << request.generation << ' ' << request.accepted_ns << ' ';
            hex(request.bytes);
            std::cout << '\n';
        })) {}
        std::cout << "done\n";
        return true;
    }
};
}

int main() {
    std::string first, second;
    std::array<std::array<std::uint8_t, 16>, 2> boots{};
    if (!(std::cin >> first >> second) || !read_hex(first, boots[0]) || !read_hex(second, boots[1])) return 1;
    vclp::signal_store::Store stores[]{vclp::signal_store::Store(reference_slots),
                                     vclp::signal_store::Store(reference_slots)};
    const std::array factories{reference_dynamics, reference_traction, reference_thermal, reference_energy};
    std::array<std::unique_ptr<App>, 4> apps;
    bool prepared = false;
    unsigned generation = 0;
    std::cout << "ready\n" << std::flush;
    std::string command;
    std::uint64_t last_step = 0;
    while (std::cin >> command) {
        if (command == "quit") break;
        if (command == "deploy-prepare") {
            unsigned expected;
            if (!(std::cin >> expected)) return 1;
            prepared = generation == 0 && expected == generation;
            std::cout << (prepared ? "prepared\n" : "rejected\n") << std::flush;
            continue;
        }
        if (command == "deploy-activate") {
            if (!prepared) return 1;
            prepared = false;
            for (unsigned i = 0; i < apps.size(); ++i)
                apps[i] = std::make_unique<App>(i, stores[i / 2], boots[i / 2], factories[i]());
            generation = 1;
            std::cout << "activated\n" << std::flush;
            continue;
        }
        if (command == "deploy-status") {
            std::cout << "deployment " << generation;
            for (const auto& app : apps)
                if (app && app->loader.app().state() == vclp::lifecycle::State::running)
                    std::cout << ' ' << app->plan.task;
            std::cout << '\n' << std::flush;
            continue;
        }
        if (!generation) return 1;
        if (command == "revision") {
            const auto revision = apps[0]->loader.parameter_revision();
            for (const auto& app : apps)
                if (app->loader.parameter_revision() != revision) return 1;
            std::cout << "revision ";
            hex(*revision);
            std::cout << '\n' << std::flush;
            continue;
        }
        if (command == "prepare") {
            std::string expected, candidate;
            vclp::runtime::ParameterRevision before{}, after{};
            if (!(std::cin >> expected >> candidate) || !read_hex(expected, before) || !read_hex(candidate, after))
                return 1;
            std::array<std::uint64_t, 4> values{};
            for (auto& value : values) if (!(std::cin >> value)) return 1;
            vclp_status_t status = VCLP_OK;
            unsigned prepared = 0;
            for (unsigned i = 0; i < apps.size(); ++i) {
                auto& app = *apps[i];
                const vclp::runtime::ParameterValue gain{((i + 1) << 16) | app.plan.gain, 10, values[i]};
                status = app.loader.prepare_parameters(before, after, std::span{&gain, 1});
                if (status != VCLP_OK) break;
                ++prepared;
            }
            if (status != VCLP_OK)
                for (unsigned i = 0; i < prepared; ++i) apps[i]->loader.abort_parameters();
            std::cout << "cal " << status << '\n' << std::flush;
            continue;
        }
        if (command == "activate" || command == "abort") {
            for (const auto& app : apps) {
                const auto status = command == "activate" ? app->loader.activate_parameters() : app->loader.abort_parameters();
                if (status != VCLP_OK) return 1;
            }
            std::cout << "cal 0\n" << std::flush;
            continue;
        }
        unsigned index;
        if (!(std::cin >> index) || index >= apps.size()) return 1;
        auto& app = *apps[index];
        if (command == "rx") {
            vclp::can::Frame frame{.id = app.plan.rx, .length = 8, .extended = false};
            frame.bus = index;
            unsigned quality;
            std::string payload;
            if (!(std::cin >> frame.sequence >> frame.source_ns >> frame.rx_ns >> quality >> payload) ||
                quality > 127 || !read_hex(payload, std::span{frame.payload}.first(8))) return 1;
            frame.quality = quality;
            std::cout << "rx " << unsigned(app.rx.decode(frame)) << '\n';
        } else if (command == "step") {
            std::uint64_t now;
            unsigned deadline_met;
            if (!(std::cin >> now >> deadline_met) || deadline_met > 1 || now < last_step ||
                !app.step(now, deadline_met != 0)) return 1;
            last_step = now;
        } else if (command == "peer") {
            vclp::signal_store::Value value{.generation = 1, .type = 10};
            unsigned quality;
            if (app.plan.peer == 65536 ||
                !(std::cin >> value.source_seq >> value.epoch >> value.source_ns >> quality >> value.bits) ||
                quality > 127 || !std::isfinite(std::bit_cast<double>(value.bits))) return 1;
            value.quality = quality;
            if (!app.store.publish(app.plan.peer, 3, value)) return 1;
            std::cout << "mirrored\n";
        } else if (command == "input") {
            vclp::signal_store::Value value{};
            app.store.read(app.plan.input, value);
            const auto used = app.loader.captured_input(app.plan.input).value_or(vclp::signal_store::Value{});
            std::cout << "input " << value.bits << ' ' << value.source_ns << ' '
                      << unsigned(value.quality) << ' ' << used.bits << ' ' << used.source_ns
                      << ' ' << unsigned(used.quality) << '\n';
        } else if (command == "stim") {
            vclp::signal_store::Replacement value{};
            if (!(std::cin >> value.source_id >> value.value.source_ns >> value.valid_until_ns >> value.value.bits) ||
                (value.source_id && (!std::isfinite(std::bit_cast<double>(value.value.bits)) ||
                                    value.value.source_ns > value.valid_until_ns))) return 1;
            value.value.quality = 1;
            value.value.type = 10;
            if (!app.loader.select_input(app.plan.input, value.source_id ? std::optional{value} : std::nullopt)) return 1;
            std::cout << "stimulation\n";
        } else if (command == "bus") {
            unsigned off;
            if (!(std::cin >> off) || off > 1) return 1;
            app.tx.controller(index, off != 0);
            std::cout << "state\n";
        } else if (command == "diagnostics") {
            const auto& d = app.tx.diagnostics;
            std::cout << "txstats " << d.accepted << ' ' << d.off << ' ' << d.expired << ' '
                      << d.full << ' ' << d.invalid << ' ' << d.denied << ' ' << d.stale << ' ' << d.peak
                      << ' ' << app.deadline_misses << '\n';
        } else return 1;
        std::cout << std::flush;
    }
    for (const auto& app : apps)
        if (app && (app->loader.app().stop() != VCLP_OK || app->loader.app().shutdown() != VCLP_OK ||
                    app->loader.unload() != VCLP_OK)) return 1;
    return 0;
}
