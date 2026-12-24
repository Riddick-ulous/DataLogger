#include "core/runtime/store_receiver.hpp"

#include <array>
#include <cstdlib>

namespace {
void check(bool value) { if (!value) std::abort(); }
vclp::runtime::Output output(std::uint16_t slot, std::uint64_t bits,
                             std::uint32_t sequence, std::uint8_t type = 5) {
    return {slot, {.bits = bits, .source_seq = sequence, .quality = 1,
                   .type = type, .generation = 3}};
}
}

int main() {
    using namespace vclp::runtime;
    vclp::signal_store::Store store(4);
    for (std::uint16_t slot = 0; slot < 4; ++slot) check(store.configure(slot, 1, 5));
    BatchRing ring(8, 4);
    StoreReceiver receiver(store, ring, 1, 3);
    const auto discard = [](std::span<const Output>, const CommitIdentity&) noexcept {};
    const auto publish = [&](const auto& batch) {
        check(ring.submit(batch));
        return receiver.receive_commit(discard);
    };

    const std::array ordered{output(0, 10, 1), output(1, 11, 1), output(2, 12, 1)};
    check(publish(ordered) == VCLP_OK);
    const std::array reversed{output(3, 23, 1), output(2, 22, 2), output(1, 21, 2)};
    check(publish(reversed) == VCLP_OK); // Existing unordered fallback sorts.

    const std::array duplicate{output(0, 30, 2), output(0, 31, 2)};
    check(publish(duplicate) == VCLP_INVALID);
    vclp::signal_store::Value value;
    check(store.read(0, value) && value.bits == 10); // Rejected batch is atomic.

    const std::array invalid_late{output(1, 40, 3), output(2, 41, 3, 6)};
    check(publish(invalid_late) == VCLP_INVALID);
    check(store.read(1, value) && value.bits == 21);
    check(store.read(2, value) && value.bits == 22);

    auto invalid_generation = output(1, 45, 3);
    invalid_generation.value.generation = 4;
    check(publish(std::span{&invalid_generation, 1}) == VCLP_INVALID);
    vclp::signal_store::Store other_owner_store(1);
    check(other_owner_store.configure(0, 2, 5));
    BatchRing other_owner_ring(2, 1);
    StoreReceiver wrong_owner(other_owner_store, other_owner_ring, 1, 3);
    const auto wrong_owner_output = output(0, 99, 1);
    check(other_owner_ring.submit(std::span{&wrong_owner_output, 1}));
    check(wrong_owner.receive_commit(discard) == VCLP_INVALID);
    check(!other_owner_store.read(0, value));

    const std::array descending_valid{output(2, 52, 4), output(1, 51, 4)};
    check(publish(descending_valid) == VCLP_OK);
    check(store.read(1, value) && value.bits == 51);
    check(store.read(2, value) && value.bits == 52);
}
