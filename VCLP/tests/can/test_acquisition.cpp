#include "core/can/acquisition.hpp"

#include <cstdlib>

static void check(bool result) { if (!result) std::abort(); }

int main() {
    using namespace vclp::can;
    vclp::signal_store::Store store(3);
    for (unsigned slot = 0; slot < 3; ++slot) check(store.configure(slot, 3, 10));
    RxRoute route(store, 3, 5, 2, 0x321, false, Field{0, 4, false, false}, {
        {0, {8, 12, false, false}, 0.25, 1, 2},
        {1, {23, 12, true, true}, 2, 0, 2},
        {2, {8, 8, false, false}, 1, 0, 3},
    });
    Frame frame{.id = 0x321, .sequence = 10, .epoch = 4, .source_ns = 101,
                .rx_ns = 105, .bus = 2, .length = 4, .quality = 1,
                .extended = false, .payload = {0x02, 0x34, 0xF2, 0xA0}};
    check(route.decode(frame) == Result::decoded);
    vclp::signal_store::Value value;
    check(store.read(0, value) && std::bit_cast<double>(value.bits) == 142.0 &&
          value.source_ns == 101 && value.rx_ns == 105 && value.source_seq == 10 &&
          value.generation == 5 && value.quality == 1 && value.epoch == 4);
    check(store.read(1, value) && std::bit_cast<double>(value.bits) == -428.0);
    check(!store.read(2, value));
    check(route.decode(frame) == Result::store_rejected);
    frame.sequence++;
    frame.length = 3;
    check(route.decode(frame) == Result::malformed);
    check(store.read(0, value) && value.source_seq == 10);
    frame.payload[0] = 3;
    check(route.decode(frame) == Result::decoded && store.read(2, value) &&
          std::bit_cast<double>(value.bits) == 52.0);
    frame.bus = 0;
    check(route.decode(frame) == Result::unmatched);
}
