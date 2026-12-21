#include "reference_bindings.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"

#include <charconv>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>

extern "C" const vclp_app_desc_v1_t* reference_dynamics(unsigned generation, unsigned variant);
extern "C" std::uint32_t reference_dynamics_state(unsigned generation, const std::uint32_t* restore);
extern "C" const vclp_app_desc_v1_t* reference_traction();
extern "C" const vclp_app_desc_v1_t* reference_thermal();
extern "C" const vclp_app_desc_v1_t* reference_energy();

namespace {
using namespace vclp;
constexpr std::uint32_t sensor_generation = 1;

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
    std::unique_ptr<can::TxPort> tx;
    runtime::BatchRing ring{4, 1};
    runtime::StaticLoader loader;
    std::optional<runtime::StoreReceiver> receiver;
    can::RxRoute rx;
    std::uint64_t next_ns = 0, last_commit = 0;
    unsigned deadline_misses = 0;
    unsigned generation = 1, variant = 0, retired_tx = 0;
    std::uint32_t peer_generation = 1, peer_epoch = 0;
    bool bus_off = false;
    std::uint64_t gain_bits = std::bit_cast<std::uint64_t>(1.0), pending_gain = gain_bits;

    unsigned tag() const { return generation == 1 ? plan.core + 1 : generation + 4; }

    App(unsigned index, signal_store::Store& store, std::array<std::uint8_t, 16> boot,
        const vclp_app_desc_v1_t* descriptor)
        : plan(reference_apps[index]), store(store), identity{boot, 10, std::uint8_t(plan.node),
          std::uint8_t(plan.core), plan.task}, route{plan.tx, std::uint8_t(plan.core), 6},
          tx(std::make_unique<can::TxPort>(1, 4, std::span{&route, 1})),
          rx(store, 1, sensor_generation, plan.core, plan.rx, false, {}, {{static_cast<std::uint16_t>(plan.input),
             plan.field, plan.factor, plan.offset, {}}}) {
        if (!store.configure(plan.input, 1, 10) || !store.configure(plan.output, 2, 10) ||
            (plan.peer != 65536 && !store.configure(plan.peer, 3, 10)))
            throw std::runtime_error("invalid reference slots");
        receiver.emplace(store, ring, 2, 1, identity);
        const auto token = (tag() << 16) | plan.gain;
        runtime::ParameterValue gain{token, 10, gain_bits};
        if (loader.load_initialized({1, static_cast<std::uint16_t>(index + 1)}, descriptor,
            reference_bindings[index], store, ring, {.inputs=2, .outputs=1, .can_requests=1},
            identity, reference_revision, std::span{&gain, 1}) != VCLP_OK ||
            !loader.attach_can(*tx) || loader.app().init() != VCLP_OK || loader.app().start() != VCLP_OK)
            throw std::runtime_error("reference lifecycle startup failed");
    }

    bool step(std::uint64_t now, bool deadline_met) {
        if (now != next_ns) return false;
        next_ns += plan.period;
        if (loader.app().state() == lifecycle::State::fault) {
            std::cout << "offline\n";
            return true;
        }
        const auto status = loader.app().step(plan.task, now, deadline_met);
        if (status == VCLP_TIMEOUT) ++deadline_misses;
        std::cout << "step " << plan.core << ' ' << status << '\n';
        const auto publish = [&](std::span<const runtime::Output> batch, const runtime::CommitIdentity& id) noexcept {
            last_commit = id.commit_sequence;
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
        auto committed = receiver->receive_commit(publish);
        if (committed != VCLP_OK && committed != VCLP_NOT_FOUND) return false;
        while (tx->drain(generation, [&](const auto& request) {
            std::cout << "tx " << request.generation << ' ' << request.accepted_ns << ' ';
            hex(request.bytes);
            std::cout << '\n';
        })) {}
        std::cout << "done\n";
        return true;
    }
};

struct Replacement {
    unsigned generation, variant;
    bool recovery;
    std::uint32_t state;
    // The port outlives the loader which may reference it.
    std::unique_ptr<can::TxPort> tx{};
    runtime::StaticLoader loader{};

    bool prepare(App& app) {
        const auto* descriptor = reference_dynamics(generation, variant);
        if (!descriptor || (!recovery && app.loader.app().state() != lifecycle::State::running) ||
            (recovery && app.loader.app().state() != lifecycle::State::fault)) return false;
        const auto tag = static_cast<std::uint16_t>(generation + 4);
        std::array<runtime::Binding, reference_slots> bindings{};
        std::copy(reference_bindings[0].begin(), reference_bindings[0].end(), bindings.begin());
        for (auto& binding : bindings)
            if (binding.type) binding.token = (std::uint32_t(tag) << 16) | (binding.token & 0xffff);
        runtime::ParameterValue gain{(std::uint32_t(tag) << 16) | app.plan.gain, 10, app.gain_bits};
        tx = std::make_unique<can::TxPort>(generation, 4, std::span{&app.route, 1});
        tx->controller(app.plan.core, app.bus_off);
        return loader.load_initialized({generation, tag}, descriptor, bindings, app.store, app.ring,
            {.inputs=2, .outputs=1, .can_requests=1}, app.identity,
            *app.loader.parameter_revision(), std::span{&gain, 1}) == VCLP_OK &&
            loader.bind_input_generation(app.plan.input, sensor_generation) && loader.attach_can(*tx);
    }

    bool activate(App& app, std::uint64_t now) {
        reference_dynamics_state(generation, &state);
        const auto result = recovery ? app.loader.recover_failed_start_at_boundary(loader)
                                     : app.loader.replace_at_boundary(loader);
        if (result != VCLP_OK && app.loader.app().state() != lifecycle::State::fault)
            throw std::runtime_error("reference deployment lost its prepared boundary");
        while (app.tx->drain(generation, [](const auto&) {})) ++app.retired_tx;
        app.tx = std::move(tx);
        app.generation = generation;
        app.variant = variant;
        app.receiver.emplace(app.store, app.ring, 2, generation, app.identity);
        if (!app.store.publish(app.plan.output, 2, {.source_ns=now, .generation=generation,
                                                    .quality=16, .type=10}))
            throw std::runtime_error("reference output invalidation failed");
        return result == VCLP_OK;
    }
};
}

int main(int argc, char** argv) {
    // The existing controller owns all four cores when no node is selected.
    // A standalone SIL owner admits only its two local cores.
    unsigned first_core = 0, end_core = std::size(reference_apps);
    std::uint64_t start_ns = 0;
    if (argc != 1) {
        if (argc != 3) return 1;
        const std::string_view node{argv[1]}, stamp{argv[2]};
        if (node != "1" && node != "2") return 1;
        const auto result = std::from_chars(stamp.data(), stamp.data() + stamp.size(), start_ns);
        if (result.ec != std::errc{} || result.ptr != stamp.data() + stamp.size()) return 1;
        first_core = node == "1" ? 0 : 2;
        end_core = first_core + 2;
        // Leave headroom for the first scheduled release of every local task.
        for (auto i = first_core; i < end_core; ++i)
            if (start_ns > UINT64_MAX - reference_apps[i].period) return 1;
    }
    std::string first, second, owner_id;
    std::array<std::array<std::uint8_t, 16>, 2> boots{};
    std::array<std::uint8_t, 32> incarnation{};
    if (!(std::cin >> first >> second >> owner_id) || !read_hex(first, boots[0]) ||
        !read_hex(second, boots[1]) || !read_hex(owner_id, incarnation)) return 1;
    vclp::signal_store::Store stores[]{vclp::signal_store::Store(reference_slots),
                                     vclp::signal_store::Store(reference_slots)};
    std::array<std::unique_ptr<App>, 4> apps;
    bool prepared = false;
    std::unique_ptr<Replacement> replacement;
    unsigned generation = 0;
    std::cout << "ready\n" << std::flush;
    std::string command;
    std::uint64_t last_step = start_ns;
    while (std::cin >> command) {
        if (command == "quit") break;
        if (command == "deploy-prepare") {
            unsigned expected, variant, recovery;
            std::uint32_t state;
            if (!(std::cin >> expected >> variant >> recovery >> state) || recovery > 1) return 1;
            prepared = false;
            replacement.reset();
            if (expected == generation && generation == 0 && variant == 0 && !recovery) prepared = true;
            if (first_core == 0 && expected == generation && generation && generation < 8 &&
                (recovery ? variant != 2 : apps[0]->variant != variant)) {
                replacement = std::make_unique<Replacement>(generation + 1, variant, recovery != 0, state);
                prepared = replacement->prepare(*apps[0]);
                if (!prepared) replacement.reset();
            }
            std::cout << (prepared ? "prepared\n" : "rejected\n") << std::flush;
            continue;
        }
        if (command == "deploy-activate") {
            if (!prepared) return 1;
            prepared = false;
            bool running = true;
            if (generation == 0) {
                const std::array descriptors{reference_dynamics(1, 0), reference_traction(),
                                             reference_thermal(), reference_energy()};
                for (unsigned i = first_core; i < end_core; ++i) {
                    apps[i] = std::make_unique<App>(i, stores[i / 2], boots[i / 2], descriptors[i]);
                    const auto period = apps[i]->plan.period;
                    const auto phase = start_ns % period;
                    apps[i]->next_ns = phase ? start_ns + period - phase : start_ns;
                }
            } else {
                running = replacement->activate(*apps[0], last_step);
                replacement.reset();
            }
            ++generation;
            std::cout << (running ? "activated\n" : "fault\n") << std::flush;
            continue;
        }
        if (command == "deploy-apps") {
            std::cout << "apps " << generation;
            for (const auto& app : apps)
                if (app) std::cout << ' ' << app->generation << ':' << app->variant << ':'
                                  << (app->loader.app().state() == vclp::lifecycle::State::running);
            std::cout << '\n' << std::flush;
            continue;
        }
        if (command == "deploy-commits") {
            std::cout << "commits";
            for (const auto& app : apps)
                if (app) std::cout << ' ' << app->last_commit;
            std::cout << '\n' << std::flush;
            continue;
        }
        if (command == "deploy-boot") {
            std::cout << "boot ";
            hex(incarnation);
            std::cout << '\n' << std::flush;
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
        if (command == "state-read" && first_core == 0) {
            std::cout << "state " << generation << ' ' << reference_dynamics_state(generation, nullptr)
                      << ' ' << apps[0]->retired_tx << '\n' << std::flush;
            continue;
        }
        if (command == "revision") {
            const auto revision = apps[first_core]->loader.parameter_revision();
            for (unsigned i = first_core; i < end_core; ++i)
                if (apps[i]->loader.parameter_revision() != revision) return 1;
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
            for (unsigned i = first_core; i < end_core; ++i) {
                auto& app = *apps[i];
                const vclp::runtime::ParameterValue gain{(app.tag() << 16) | app.plan.gain, 10, values[i]};
                status = app.loader.prepare_parameters(before, after, std::span{&gain, 1});
                if (status != VCLP_OK) break;
                app.pending_gain = values[i];
                ++prepared;
            }
            if (status != VCLP_OK)
                for (unsigned i = first_core; i < first_core + prepared; ++i) apps[i]->loader.abort_parameters();
            std::cout << "cal " << status << '\n' << std::flush;
            continue;
        }
        if (command == "activate" || command == "abort") {
            for (unsigned i = first_core; i < end_core; ++i) {
                const auto& app = apps[i];
                const auto status = command == "activate" ? app->loader.activate_parameters() : app->loader.abort_parameters();
                if (status != VCLP_OK) return 1;
                if (command == "activate") app->gain_bits = app->pending_gain;
            }
            std::cout << "cal 0\n" << std::flush;
            continue;
        }
        unsigned index;
        if (!(std::cin >> index) || index < first_core || index >= end_core) return 1;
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
        } else if (command == "peer-bind") {
            vclp::signal_store::Value reset{.quality=vclp::signal_store::kQualitySourceReset, .type=10};
            if (app.plan.peer == 65536 || !(std::cin >> reset.generation >> reset.epoch >> reset.source_ns))
                return 1;
            if (reset.generation < app.peer_generation || reset.epoch <= app.peer_epoch) {
                std::cout << "stale\n" << std::flush;
                continue;
            }
            if (!app.loader.bind_input_generation(app.plan.peer, reset.generation) ||
                !app.store.publish(app.plan.peer, 3, reset)) return 1;
            app.peer_generation = reset.generation;
            app.peer_epoch = reset.epoch;
            std::cout << "mirrored\n";
        } else if (command == "peer") {
            vclp::signal_store::Value value{.type = 10};
            unsigned quality;
            if (app.plan.peer == 65536 ||
                !(std::cin >> value.source_seq >> value.epoch >> value.source_ns >> quality >> value.bits >> value.generation) ||
                quality > 127 || !std::isfinite(std::bit_cast<double>(value.bits))) return 1;
            if (value.generation != app.peer_generation || value.epoch != app.peer_epoch) {
                std::cout << "stale\n" << std::flush;
                continue;
            }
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
            app.bus_off = off != 0;
            app.tx->controller(index, app.bus_off);
            std::cout << "state\n";
        } else if (command == "diagnostics") {
            const auto& d = app.tx->diagnostics;
            std::cout << "txstats " << d.accepted << ' ' << d.off << ' ' << d.expired << ' '
                      << d.full << ' ' << d.invalid << ' ' << d.denied << ' ' << d.stale + app.retired_tx << ' ' << d.peak
                      << ' ' << app.deadline_misses << '\n';
        } else return 1;
        std::cout << std::flush;
    }
    for (const auto& app : apps) {
        if (!app) continue;
        const auto shutdown = app->loader.app().state() == lifecycle::State::fault
            ? app->loader.app().shutdown_after_failed_start()
            : (app->loader.app().stop() == VCLP_OK ? app->loader.app().shutdown() : VCLP_FAULT);
        if (shutdown != VCLP_OK || app->loader.unload() != VCLP_OK) return 1;
    }
    return 0;
}
