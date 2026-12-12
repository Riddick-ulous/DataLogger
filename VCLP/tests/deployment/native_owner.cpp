// Test control transport for the real static loader, with one serialized owner.
#include "core/runtime/static_loader.hpp"
#include "core/scheduler/host.hpp"
#include "core/system_state/host_view.hpp"
#include "generated_runtime_bindings.hpp"

#include <iostream>
#include <string>
#include <utility>

extern "C" const vclp_app_desc_v1_t* deployment_app(unsigned);

int main(int argc, char**) {
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    if (!store.configure(0, 1, 5) || !store.configure(1, 1, 5)) return 1;
    BatchRing rings[]{ {2, 2}, {2, 2}, {2, 2}, {2, 2}, {2, 2} };
    BatchRing unaffected_ring(2, 2);
    StaticLoader active, unaffected;
    std::unique_ptr<StaticLoader> candidate;
    const SourceIdentity source{{0x12}, 10, 1, 0, 9};
    if (!unaffected.load({3, 3}, deployment_app(0), generated_bindings, store,
                         unaffected_ring, {.outputs = 2}, source) ||
        unaffected.app().init() != VCLP_OK || unaffected.app().start() != VCLP_OK) return 1;
    // Stable callback slots survive replacement. Only the serialized owner
    // changes a slot, after the scheduler has returned from both releases.
    vclp::lifecycle::HostApp* dispatch_slots[]{nullptr, &unaffected.app()};
    vclp::scheduler::HostScheduler scheduler;
    const auto dispatch = [](vclp_ctx_t* slot, std::uint32_t, std::uint64_t stamp,
                             bool commit) noexcept {
        auto* app = *reinterpret_cast<vclp::lifecycle::HostApp**>(slot);
        return app ? app->step(9, stamp, commit) : VCLP_NOT_FOUND;
    };
    for (unsigned index = 0; index < 2; ++index)
        scheduler.add({9 + index, static_cast<std::uint8_t>(index), 1, 100, 0, 100, 1, nullptr,
                       reinterpret_cast<vclp_ctx_t*>(&dispatch_slots[index]), nullptr, dispatch});
    bool recovering = false;
    unsigned current = 0, prepared = 0, generation = 2;
    std::uint64_t time = 0;
    for (std::string verb, name; std::cin >> verb >> name;) {
        if (verb == "sync") {
            std::cout << "sync " << name << std::endl;
        } else if (verb == "prepare" || verb == "prepare-recovery") {
            const unsigned next = generation + 1;
            const bool recovery = verb == "prepare-recovery";
            const bool allowed = recovery
                ? next == 7 && name == "A" && active.app().state() == vclp::lifecycle::State::fault
                : (next == 3 && name == "A") || (next == 4 && name == "B") ||
                                 (next == 5 && name == "A") || (next == 6 && name == "fault");
            if (!allowed || prepared) {
                std::cout << "rejected" << std::endl;
                continue;
            }
            auto bindings = std::vector<Binding>(std::begin(generated_bindings), std::end(generated_bindings));
            for (auto& binding : bindings) binding.token += (next - 3) << 16;
            candidate = std::make_unique<StaticLoader>();
            auto& target = generation == 2 ? active : *candidate;
            if (target.load({next, static_cast<std::uint16_t>(next)}, deployment_app(next == 7 && argc > 1 ? 5 : next - 3), bindings,
                            store, rings[next - 3], {.outputs = 2}, source)) {
                prepared = next;
                recovering = recovery;
            }
            std::cout << (prepared ? "ok" : "rejected") << std::endl;
        } else if (prepared && verb == (recovering ? "recover" : "activate")) {
            dispatch_slots[0] = nullptr;
            const auto code = generation == 2
                ? (active.app().init() == VCLP_OK ? active.app().start() : VCLP_FAULT)
                : (recovering ? active.recover_failed_start_at_boundary(*candidate)
                              : active.replace_at_boundary(*candidate));
            generation = std::exchange(prepared, 0);
            current = code == VCLP_OK ? generation : 0;
            if (current) dispatch_slots[0] = &active.app();
            std::cout << (current ? "ok" : "fault") << std::endl;
        } else if (verb == "status") {
            using namespace vclp::system_state;
            const auto operation = !prepared ? Operation::idle
                                   : (recovering ? Operation::recovery : Operation::update);
            const auto own = generation == 2 ? std::nullopt : std::optional(active.app().state());
            const auto view = observe(own, unaffected.app().state(), operation);
            std::cout << view.local << ' ' << view.aggregate << std::endl;
        } else if (verb == "read") {
            const auto& releases = scheduler.run_until(time);
            time += 100;
            if (releases.size() != 2 * (time / 100)) return 1;
            std::uint64_t independent = 0;
            if (!unaffected_ring.consume_commit([&](auto values, const auto& id) {
                    if (values.size() == 1 && values[0].value.bits == 43) independent = id.commit_sequence;
                }) || !independent) return 1;
            bool published = false;
            if (current) {
                published = rings[current - 3].consume_commit([&](auto values, const auto& id) {
                    std::cout << (current == 4 ? "B" : "A") << ' ' << id.generation
                              << ' ' << values[0].value.bits << ' ' << independent << std::endl;
                });
            }
            if (!published) std::cout << "unavailable " << independent << std::endl;
        } else {
            std::cout << "rejected" << std::endl;
        }
    }
}
