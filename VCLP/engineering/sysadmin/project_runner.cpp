#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "project_bindings.hpp"

#include <bit>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <string_view>

int main(int argc, char** argv) {
    using namespace vclp::runtime;
    if (argc != 2) return 2;
    const std::string_view argument(argv[1]);
    if (argument.size() != 16) return 2;
    vclp::signal_store::Store store(std::size(project_bindings));
    if (!store.configure(input_slot, 1, 10) || !store.configure(output_slot, 2, 10)) return 3;
    vclp::can::Frame frame{.id = project_rx_id, .sequence = 1, .bus = project_bus,
                          .length = 8, .quality = 1};
    for (unsigned index = 0; index < frame.length; ++index) {
        const auto first = argument.data() + 2 * index;
        auto [end, error] = std::from_chars(first, first + 2, frame.payload[index], 16);
        if (error != std::errc{} || end != first + 2) return 2;
    }
    vclp::can::RxRoute route(store, 1, 1, project_bus, project_rx_id, false, project_selector,
                            {project_signal});
    if (route.decode(frame) != vclp::can::Result::decoded) return 6;
    BatchRing ring(2, 1);
    SourceIdentity source{.node = 1, .core = project_core, .task = 9};
    StaticLoader loader;
    const ParameterValue parameter{gain_token, 10, std::bit_cast<std::uint64_t>(project_gain)};
    if (loader.load_initialized({1, 1}, vclp_get_app_v1(), project_bindings, store, ring,
                                {.outputs = 1}, source, project_revision, {&parameter, 1}) != VCLP_OK)
        return 4;
    auto& app = loader.app();
    if (app.init() != VCLP_OK || app.start() != VCLP_OK) return 5;
    StoreReceiver receiver(store, ring, 2, 1, source);
    if (app.step(9, project_period_ns, true) != VCLP_OK ||
        receiver.receive_commit([](auto, const auto&) noexcept {}) != VCLP_OK) return 7;
    vclp::signal_store::Value output;
    if (!store.read(output_slot, output) || !(output.quality & 1) ||
        app.stop() != VCLP_OK || app.shutdown() != VCLP_OK || loader.unload() != VCLP_OK) return 8;
    const auto value = std::bit_cast<double>(output.bits);
    if (!std::isfinite(value)) return 9;
    std::printf("%.17g\n", value);
}
