#pragma once

#include "core/runtime/host.hpp"

namespace vclp::runtime {

// One receiver on the owning system dispatch thread. Source owner and active
// deployment generation are bound before consuming the dedicated ring.
class StoreReceiver {
public:
    StoreReceiver(signal_store::Store& store, BatchRing& ring, std::uint32_t owner,
                  std::uint32_t generation, std::optional<SourceIdentity> source = std::nullopt,
                  std::uint64_t next_commit = 1)
        : store_(store), ring_(ring), owner_(owner), generation_(generation),
          updates_(ring.capacity()), source_(source), next_commit_(next_commit) {
        if (!owner) throw std::invalid_argument("receiver owner required");
    }

    bool synchronized() const noexcept { return synchronized_; }

    // Called by the owning dispatch thread after a peer lifecycle decision.
    // The control path supplies the exact admitted group and trusted boot.
    bool install_snapshot(const SourceIdentity& source, std::uint64_t last_commit,
                          std::span<const std::uint16_t> group,
                          std::span<const Output> snapshot) noexcept {
        if (group.empty() || group.size() != snapshot.size() || group.size() > updates_.size())
            return false;
        const auto epoch = snapshot.front().value.epoch;
        for (std::size_t i = 0; i < group.size(); ++i) {
            if ((i && group[i - 1] >= group[i]) || group[i] != snapshot[i].slot ||
                snapshot[i].value.epoch != epoch)
                return false;
        }
        if (!apply(snapshot, true)) return false;
        source_ = source;
        next_commit_ = last_commit + 1;
        synchronized_ = true;
        return true;
    }

    template<class Committed>
    vclp_status_t receive(Committed&& committed) {
        return receive_commit([&](auto batch, const CommitIdentity&) noexcept {
            static_assert(noexcept(committed(batch)), "commit observer must not throw");
            committed(batch);
        });
    }

    template<class Committed>
    vclp_status_t receive_commit(Committed&& committed) {
        vclp_status_t status = VCLP_NOT_FOUND;
        ring_.consume_commit([&](std::span<const Output> batch, const CommitIdentity& identity) {
            if (source_) {
                if (identity.source != *source_ || identity.generation != generation_) {
                    status = VCLP_STALE;
                    return;
                }
                if (!synchronized_ || identity.commit_sequence != next_commit_) {
                    synchronized_ = false;
                    status = VCLP_STALE;
                    return;
                }
                ++next_commit_;
            }
            if (!apply(batch, false)) {
                if (source_) synchronized_ = false;
                status = VCLP_INVALID;
                return;
            }
            status = VCLP_OK;
            static_assert(noexcept(committed(batch, identity)), "commit observer must not throw");
            committed(batch, identity);
        });
        return status;
    }

private:
    bool apply(std::span<const Output> batch, bool reset) noexcept {
        auto updates = std::span{updates_}.first(batch.size());
        bool strictly_ordered = true;
        for (std::size_t i = 0; i < batch.size(); ++i) {
            const auto& record = batch[i];
            const auto& v = record.value;
            if (v.generation != generation_ || v.reserved || (v.quality & 0x80))
                return false;
            if (i && batch[i - 1].slot >= record.slot) strictly_ordered = false;
            const auto quality = static_cast<std::uint8_t>(
                v.quality | (reset ? signal_store::kQualitySourceReset : 0));
            updates[i] = {record.slot, owner_,
                          {v.bits, v.source_ns, 0, v.source_seq, v.epoch,
                           v.generation, quality, v.type}};
        }
        if (!strictly_ordered)
            std::sort(updates.begin(), updates.end(), [](const auto& a, const auto& b) {
                return a.index < b.index;
            });
        return store_.publish_batch(updates);
    }

    signal_store::Store& store_;
    BatchRing& ring_;
    std::uint32_t owner_;
    std::uint32_t generation_;
    std::vector<signal_store::Store::Update> updates_;
    std::optional<SourceIdentity> source_;
    std::uint64_t next_commit_;
    bool synchronized_ = true;
};

} // namespace vclp::runtime
