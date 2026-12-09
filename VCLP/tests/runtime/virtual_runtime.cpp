#include "core/can/acquisition.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"
#include "generated_virtual_bindings.hpp"
#include "services/capture/committed.hpp"

#include <charconv>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <string>

using namespace vclp::runtime;

static void check(bool result) { if (!result) std::abort(); }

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
static void run_boot(std::string_view boot_hex) {
    using namespace vclp::can;
    SourceIdentity source{{}, 10, 1, 0, 9};
    check(hex_bytes(boot_hex, source.boot));
    vclp::signal_store::Store store(2);
    check(store.configure(0, 1, 10) && store.configure(1, 2, 10));
    auto routes = std::array{make_route_0(store), make_route_1(store),
                             make_route_2(store), make_route_3(store)};
    BatchRing ring(2, 1);
    StaticLoader loader;
    check(loader.load({generated_generation, 3}, vclp_get_app_v1(),
                      generated_bindings, store, ring, {.outputs = 1}, source));
    check(loader.prepare_parameters({}, initial_revision, initial_parameters) == VCLP_OK);
    check(loader.activate_parameters() == VCLP_OK);
    auto& app = loader.app();
    check(app.init() == VCLP_OK && app.start() == VCLP_OK);
    StoreReceiver receiver(store, ring, 2, 3, source);
    vclp::capture::CommittedQueue capture(1, 1);
    unsigned action;
    while (std::cin >> action) {
        if (action == 3) break;
        if (action == 2) {
            capture.receive(export_batch);
            std::cout << "drained\n" << std::flush;
            continue;
        }
        check(action == 1 || action == 0);
        Frame frame{.id = 0x321, .length = 8, .extended = false};
        unsigned bus, quality;
        std::string payload, frame_boot;
        check(bool(std::cin >> bus >> frame.sequence >> frame.epoch >> frame.source_ns
                            >> frame.rx_ns >> quality >> frame_boot >> payload));
        check(bus < routes.size() && quality <= 127 && hex_bytes(payload, std::span{frame.payload}.first(8)));
        std::array<std::uint8_t, 16> decoded_boot;
        check(hex_bytes(frame_boot, decoded_boot));
        if (decoded_boot != source.boot) {
            std::cout << "rx 4\n" << std::flush;  // stale boot
            continue;
        }
        frame.bus = bus;
        frame.quality = quality;
        const auto outcome = routes[bus].decode(frame);
        std::cout << "rx " << static_cast<unsigned>(outcome) << '\n' << std::flush;
        if (outcome != Result::decoded) continue;
        check(app.step(9, frame.rx_ns, action == 1) == (action == 1 ? VCLP_OK : VCLP_TIMEOUT));
        if (action == 1)
            check(receiver.receive_commit([&](auto values, const auto& id) noexcept {
                capture.submit(values, id);
            }) == VCLP_OK);
    }
    while (capture.receive(export_batch)) {}
    std::cout << "terminal " << capture.terminal_loss_after_drain() << '\n' << std::flush;
    check(app.stop() == VCLP_OK && app.shutdown() == VCLP_OK && loader.unload() == VCLP_OK);
}


int main() {
    std::string boot_hex;
    while (std::cin >> boot_hex) run_boot(boot_hex);
    check(std::cin.eof());
}
