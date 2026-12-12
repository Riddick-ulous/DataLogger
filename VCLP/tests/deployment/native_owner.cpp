// Test control transport for the real static loader, with one serialized owner.
#include "core/runtime/static_loader.hpp"
#include "generated_runtime_bindings.hpp"

#include <iostream>
#include <string>
#include <utility>

extern "C" const vclp_app_desc_v1_t* deployment_app(unsigned);

int main() {
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    if (!store.configure(0, 1, 5) || !store.configure(1, 1, 5)) return 1;
    BatchRing rings[]{ {2, 2}, {2, 2}, {2, 2}, {2, 2} };
    BatchRing unaffected_ring(2, 2);
    StaticLoader active, unaffected;
    std::unique_ptr<StaticLoader> candidate;
    const SourceIdentity source{{0x12}, 10, 1, 0, 9};
    if (!unaffected.load({3, 3}, deployment_app(0), generated_bindings, store,
                         unaffected_ring, {.outputs = 2}, source) ||
        unaffected.app().init() != VCLP_OK || unaffected.app().start() != VCLP_OK) return 1;
    unsigned current = 0, prepared = 0, generation = 2;
    std::uint64_t time = 0;
    for (std::string verb, name; std::cin >> verb >> name;) {
        if (verb == "prepare") {
            const unsigned next = generation + 1;
            const bool allowed = (next == 3 && name == "A") || (next == 4 && name == "B") ||
                                 (next == 5 && name == "A") || (next == 6 && name == "fault");
            if (!allowed || prepared) {
                std::cout << "rejected" << std::endl;
                continue;
            }
            auto bindings = std::vector<Binding>(std::begin(generated_bindings), std::end(generated_bindings));
            for (auto& binding : bindings) binding.token += (next - 3) << 16;
            candidate = std::make_unique<StaticLoader>();
            auto& target = generation == 2 ? active : *candidate;
            if (target.load({next, static_cast<std::uint16_t>(next)}, deployment_app(next - 3), bindings,
                            store, rings[next - 3], {.outputs = 2}, source)) prepared = next;
            std::cout << (prepared ? "ok" : "rejected") << std::endl;
        } else if (verb == "activate" && prepared) {
            const auto code = generation == 2
                ? (active.app().init() == VCLP_OK ? active.app().start() : VCLP_FAULT)
                : active.replace_at_boundary(*candidate);
            generation = std::exchange(prepared, 0);
            current = code == VCLP_OK ? generation : 0;
            std::cout << (current ? "ok" : "fault") << std::endl;
        } else if (verb == "read") {
            const auto stamp = ++time;
            std::uint64_t independent = 0;
            if (unaffected.app().step(9, stamp) != VCLP_OK ||
                !unaffected_ring.consume_commit([&](auto values, const auto& id) {
                    if (values.size() == 1 && values[0].value.bits == 43) independent = id.commit_sequence;
                }) || !independent) return 1;
            bool published = false;
            if (current && active.app().step(9, stamp) == VCLP_OK) {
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
