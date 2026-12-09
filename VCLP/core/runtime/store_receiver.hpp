#pragma once

#include "core/runtime/host.hpp"

namespace vclp::runtime {

// One receiver on the owning system dispatch thread. Source owner and active
// deployment generation are bound before consuming the dedicated ring.
class StoreReceiver {
public:
    StoreReceiver(signal_store::Store& store, BatchRing& ring, std::uint32_t owner,
                  std::uint32_t generation)
        : store_(store), ring_(ring), owner_(owner), generation_(generation),
          updates_(ring.capacity()) {
        if (!owner) throw std::invalid_argument("receiver owner required");
    }

    template<class Committed>
    vclp_status_t receive(Committed&& committed) {
        vclp_status_t status = VCLP_NOT_FOUND;
        ring_.consume([&](std::span<const Output> batch) {
            auto updates = std::span{updates_}.first(batch.size());
            for (std::size_t i = 0; i < batch.size(); ++i) {
                const auto& record = batch[i];
                const auto& v = record.value;
                if (v.generation != generation_) {
                    status = VCLP_STALE;
                    return;
                }
                updates[i] = {record.slot, owner_,
                              {v.bits, v.source_ns, 0, v.source_seq, v.epoch,
                               v.generation, v.quality, v.type}};
            }
            std::sort(updates.begin(), updates.end(), [](const auto& a, const auto& b) {
                return a.index < b.index;
            });
            if (!store_.publish_batch(updates)) {
                status = VCLP_INVALID;
                return;
            }
            status = VCLP_OK;
            static_assert(noexcept(committed(batch)), "commit observer must not throw");
            committed(batch);
        });
        return status;
    }

private:
    signal_store::Store& store_;
    BatchRing& ring_;
    std::uint32_t owner_;
    std::uint32_t generation_;
    std::vector<signal_store::Store::Update> updates_;
};

} // namespace vclp::runtime
