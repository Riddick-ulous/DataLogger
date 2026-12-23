#pragma once

// Linux Virtual ECU recorder route. One atomic FIFO record per admitted
// commit, with a bounded kernel queue and no waiting in the receiver.
#if defined(__linux__)
#include "core/runtime/host.hpp"
#include "services/capture/host_record_blocks.hpp"
#include <memory>
#include <bit>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace vclp::capture {
class HostProfileB {
public:
    // Admission ceiling for one statically configured capture group. Runtime
    // storage is allocated once by start(), never resized on publication.
    static constexpr unsigned max_channels = 32768;
    struct Binding { std::uint16_t slot; std::uint8_t type; std::uint32_t context; };
    struct SourceContext {
        std::uint32_t reference;
        runtime::SourceIdentity source;
        std::uint32_t generation;
    };
    enum class SampleResult { not_due, unavailable, accepted, lost };

    ~HostProfileB() { stop(); }

    bool start(const char* fifo, std::uint64_t interval, runtime::SourceIdentity source, runtime::SourceIdentity slow_source,
               std::uint32_t generation, std::span<const Binding> selection, unsigned fifo_bytes, bool coherent, unsigned block_count) {
        const std::array<SourceContext, 2> contexts{{{1, source, generation}, {2, slow_source, generation}}};
        return start(fifo, interval, contexts, selection, fifo_bytes, coherent, block_count);
    }

    bool start(const char* fifo, std::uint64_t interval, std::span<const SourceContext> contexts,
               std::span<const Binding> selection, unsigned fifo_bytes, bool coherent, unsigned block_count) {
        if (fd_ >= 0 || selection.empty() || selection.size() > max_channels) return false;
        if (contexts.empty() || contexts.size() > max_channels) return false;
        for (std::size_t index = 0; index < contexts.size(); ++index) {
            if (!contexts[index].reference || !contexts[index].generation) return false;
            for (std::size_t previous = 0; previous < index; ++previous)
                if (contexts[previous].reference == contexts[index].reference ||
                    contexts[previous].source == contexts[index].source) return false;
        }
        std::size_t row_bytes = coherent ? 60 : 16;
        for (auto item : selection) {
            if (!item.type || item.type > widths.size()) return false;
            row_bytes += widths[item.type - 1] + (coherent ? 2 : 50);
        }
        if ((!block_count && row_bytes > 4096) || block_count > 64 || row_bytes > 524288) return false;
        try {
            bindings_.assign(selection.begin(), selection.end());
            contexts_.assign(contexts.begin(), contexts.end());
            snapshots_.assign(selection.size(), Snapshot{});
            selected_outputs_.assign(selection.size(), nullptr);
            slot_to_index_.assign(65536, -1);
            binding_context_indexes_.resize(selection.size());
            last_sampled_commit_by_context_.assign(contexts.size(), 0);
            pending_sampled_commit_by_context_.assign(contexts.size(), 0);
            for (std::size_t i = 0; i < selection.size(); ++i) {
                if (slot_to_index_[selection[i].slot] >= 0) return false;
                const auto context = std::find_if(contexts.begin(), contexts.end(), [&](const auto& entry) {
                    return entry.reference == selection[i].context;
                });
                if (context == contexts.end()) return false;
                binding_context_indexes_[i] = static_cast<std::size_t>(context - contexts.begin());
                slot_to_index_[selection[i].slot] = static_cast<std::int32_t>(i);
            }
            row_.resize(row_bytes);
        } catch (...) {
            bindings_.clear(); snapshots_.clear(); selected_outputs_.clear(); slot_to_index_.clear(); row_.clear();
            return false;
        }
        selected_ = selection.size();
        coherent_ = coherent;
        fd_ = ::open(fifo, O_NOFOLLOW | O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        struct stat info{};
        if (fd_ < 0 || ::fstat(fd_, &info) || !S_ISFIFO(info.st_mode)) {
            stop();
            return false;
        }
        active_ = true;
        pipe_bytes = ::fcntl(fd_, F_SETPIPE_SZ, fifo_bytes);
        if (pipe_bytes < 512 || pipe_bytes > static_cast<int>(fifo_bytes)) {
            stop();
            return false;
        }
        std::fill(snapshots_.begin(), snapshots_.end(), Snapshot{});
        coherent_source_ = contexts.front().source;
        generation_ = contexts.front().generation;
        interval_ = interval;
        next_ = accepted = lost = 0;
        transport_failed_ = false;
        revisions_ = 0;
        last_fresh_values_ = last_fresh_commits_ = 0;
        invalidated_ = false;
        block_high_water = 0;
        block_bytes = 0;
        if (block_count) {
            try {
                blocks_ = std::make_unique<HostRecordBlocks>();
                blocks_->start(fd_, row_bytes, block_count);
                block_bytes = row_bytes * block_count;
            } catch (...) {
                stop();
                return false;
            }
        }
        return true;
    }

    bool revision(const runtime::ParameterRevision& digest) noexcept {
        if (fd_ < 0 || revisions_ == references_.size()) return false;
        for (std::size_t i = 0; i < revisions_; ++i)
            if (references_[i] == digest) return false;
        references_[revisions_++] = digest;
        return true;
    }

    // Autonomous ProjectRuntime owns acquisition deadlines independently of
    // producer releases. Preserve the existing snapshot/row writer while
    // removing its compatibility-side interval gate at that ownership switch.
    void use_external_schedule() noexcept {
        interval_ = 0;
        next_ = 0;
    }

    // Called at the accepted StoreReceiver commit boundary. A coherent row is
    // emitted only when this one committed publication contains every member;
    // no latest-value polling can erase an intermediate release.
    bool capture_commit(std::span<const runtime::Output> values,
                        const runtime::CommitIdentity& id) noexcept {
        if (fd_ < 0 || !active_ || invalidated_ || !coherent_) return false;
        // Other admitted producers share the receiver callback. They are not
        // this Profile A group's source and must not poison its lifecycle.
        if (id.source != coherent_source_) return false;
        if (id.generation != generation_) {
            ++lost;
            invalidated_ = true;
            return false;
        }
        std::uint32_t reference = 0;
        if (id.parameter_revision) {
            for (std::uint32_t i = 0; i < revisions_; ++i)
                if (references_[i] == *id.parameter_revision) { reference = i + 1; break; }
            if (!reference) { ++lost; return false; }
        }
        if (values.size() < selected_) { ++lost; return false; }
        static_assert(std::endian::native == std::endian::little);
        auto* cursor = row_.data();
        const auto put = [&](auto field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(static_cast<double>(id.dispatch_ns) / 1e9);
        put(id.dispatch_ns);
        put(id.dispatch_ns);
        std::fill(selected_outputs_.begin(), selected_outputs_.end(), nullptr);
        for (const auto& output : values) {
            if (output.slot >= slot_to_index_.size()) { ++lost; return false; }
            const auto mapped = slot_to_index_[output.slot];
            if (mapped >= 0) {
                auto*& target = selected_outputs_[static_cast<std::size_t>(mapped)];
                if (target) { ++lost; return false; }
                target = &output;
            }
        }
        for (const auto* output : selected_outputs_)
            if (!output) { ++lost; return false; }
        const auto& first = selected_outputs_.front()->value;
        if (first.source_seq > UINT32_MAX) { ++lost; return false; }
        put(first.source_ns);
        put(id.commit_sequence);
        put(id.release_sequence);
        // Profile A's fixed wire layout stores SourceSeq, LostBefore and
        // RevisionRef as three u32 fields at offsets 48, 52 and 56.
        put(static_cast<std::uint32_t>(first.source_seq));
        put(std::uint32_t{0});
        put(reference);
        for (std::size_t index = 0; index < selected_; ++index) {
            const auto& output = *selected_outputs_[index];
            const auto& binding = bindings_[index];
            const auto& value = output.value;
            if (value.type != binding.type || value.epoch != 0 || value.source_ns != first.source_ns ||
                value.source_seq != first.source_seq || (id.parameter_revision && !reference)) {
                ++lost; return false;
            }
            const auto width = widths[binding.type - 1];
            std::memcpy(cursor, &value.bits, width);
            cursor += width;
            put(value.quality);
            put(std::uint8_t{0});
        }
        if (static_cast<std::size_t>(cursor - row_.data()) != row_.size()) {
            ++lost; return false;
        }
        const bool queued = blocks_ ? blocks_->submit(row_) : ::write(fd_, row_.data(), row_.size()) ==
                                                                    static_cast<ssize_t>(row_.size());
        if (queued) ++accepted; else ++lost;
        return queued;
    }

    void observe(std::span<const runtime::Output> values, const runtime::CommitIdentity& id) noexcept {
        if (coherent_) { (void)capture_commit(values, id); return; }
        if (fd_ < 0 || !active_ || invalidated_) return;
        const auto context = std::find_if(contexts_.begin(), contexts_.end(), [&](const auto& candidate) {
            return candidate.source == id.source;
        });
        // The runtime has one commit observer for unrelated producers. They
        // are outside this group and must not affect its availability or loss.
        if (context == contexts_.end()) return;
        if (id.generation != context->generation) {
            ++lost;
            invalidated_ = true;
            return;
        }
        std::uint32_t reference = 0;
        if (id.parameter_revision) {
            for (std::uint32_t i = 0; i < revisions_; ++i)
                if (references_[i] == *id.parameter_revision) { reference = i + 1; break; }
        }
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            if (binding.context != context->reference) continue;
            const auto sample = std::find_if(values.begin(), values.end(), [&](const auto& output) {
                return output.slot == binding.slot;
            });
            if (sample == values.end()) continue;
            if (sample->value.type != binding.type || sample->value.epoch != 0 ||
                sample->value.generation != id.generation || sample->value.quality > 127 ||
                (id.parameter_revision && !reference)) {
                snapshots_[i] = {};
                ++lost;
                continue;
            }
            snapshots_[i] = {sample->value, id, reference, true};
        }
    }

    SampleResult sample(std::uint64_t time) noexcept {
        if (fd_ < 0 || !active_ || invalidated_) return SampleResult::lost;
        if (time < next_) return SampleResult::not_due;
        for (std::size_t i = 0; i < selected_; ++i)
            if (!snapshots_[i].valid) return SampleResult::unavailable;
        std::fill(pending_sampled_commit_by_context_.begin(),
                  pending_sampled_commit_by_context_.end(), 0);
        std::uint64_t fresh_values = 0, fresh_commits = 0;
        for (std::size_t index = 0; index < selected_; ++index) {
            const auto context = binding_context_indexes_[index];
            const auto commit = snapshots_[index].id.commit_sequence;
            if (commit == last_sampled_commit_by_context_[context]) continue;
            ++fresh_values;
            if (pending_sampled_commit_by_context_[context] != commit) {
                pending_sampled_commit_by_context_[context] = commit;
                ++fresh_commits;
            }
        }
        const auto& first = snapshots_[0];
        if (coherent_) {
            if (first.id.dispatch_ns != time) return SampleResult::unavailable;
            for (std::size_t i = 1; i < selected_; ++i) {
                const auto& current = snapshots_[i];
                if (current.id.source != first.id.source || current.id.commit_sequence != first.id.commit_sequence ||
                    current.id.release_sequence != first.id.release_sequence ||
                    current.id.dispatch_ns != first.id.dispatch_ns ||
                    current.value.source_ns != first.value.source_ns ||
                    current.value.source_seq != first.value.source_seq || current.revision != first.revision) {
                    ++lost;
                    return SampleResult::lost;
                }
            }
        }
        next_ = time + std::min(interval_, UINT64_MAX - time);
        static_assert(std::endian::native == std::endian::little);
        auto* cursor = row_.data();
        const auto put = [&](auto field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(static_cast<double>(time) / 1e9);
        put(time);
        if (coherent_) {
            put(first.id.dispatch_ns);
            put(first.value.source_ns);
            put(first.id.commit_sequence);
            put(first.id.release_sequence);
            put(first.value.source_seq);
            put(std::uint32_t{0});
            put(first.revision);
        }
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            const auto& snapshot = snapshots_[i];
            const auto& value = snapshot.value;
            const auto& id = snapshot.id;
            const auto width = widths[binding.type - 1];
            std::memcpy(cursor, &value.bits, width);
            cursor += width;
            if (!coherent_) {
                put(std::uint32_t{binding.context});
                put(value.source_seq);
                put(value.source_ns);
                put(id.dispatch_ns);
                put(id.commit_sequence);
                put(id.release_sequence);
                put(snapshot.revision);
                put(std::uint32_t{0});
            }
            put(value.quality);
            put(std::uint8_t(id.dispatch_ns != time));
        }
        const auto size = static_cast<std::size_t>(cursor - row_.data());
        const bool queued = blocks_ ? blocks_->submit(std::span(row_).first(size))
                                    : ::write(fd_, row_.data(), size) == static_cast<ssize_t>(size);
        if (queued) {
            ++accepted;
            last_fresh_values_ = fresh_values;
            last_fresh_commits_ = fresh_commits;
            for (std::size_t context = 0; context < pending_sampled_commit_by_context_.size(); ++context)
                if (pending_sampled_commit_by_context_[context])
                    last_sampled_commit_by_context_[context] = pending_sampled_commit_by_context_[context];
            return SampleResult::accepted;
        }
        ++lost;
        return SampleResult::lost;
    }

    void detach() noexcept {
        active_ = false;
        if (blocks_) blocks_->request_drain();
    }

    bool finish_if_ready() noexcept {
        if (blocks_ && !blocks_->finish_if_ready()) return false;
        if (blocks_) {
            transport_failed_ = blocks_->failed();
            const auto undone = blocks_->abandoned();
            lost += undone;
            accepted -= std::min<std::uint64_t>(accepted, undone);
            block_high_water = blocks_->high_water;
            blocks_.reset();
        }
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
        return true;
    }

    void stop() noexcept {
        detach();
        if (blocks_) blocks_->drain();
        (void)finish_if_ready();
    }

    int pending_bytes() const noexcept {
        int bytes = 0;
        return fd_ >= 0 && !::ioctl(fd_, FIONREAD, &bytes) ? bytes : 0;
    }

    std::uint64_t accepted = 0, lost = 0;
    int pipe_bytes = 0;
    unsigned block_high_water = 0;
    std::size_t block_bytes = 0;
    bool transport_failed() const noexcept { return transport_failed_ || (blocks_ && blocks_->failed()); }
    unsigned pool_peak() const noexcept { return blocks_ ? blocks_->high_water : block_high_water; }
    std::uint64_t last_fresh_values() const noexcept { return last_fresh_values_; }
    std::uint64_t last_fresh_commits() const noexcept { return last_fresh_commits_; }

private:
    static constexpr std::array<unsigned, 12> widths{1,1,2,2,4,4,8,8,4,8,1,4};
    std::unique_ptr<HostRecordBlocks> blocks_;
    bool invalidated_ = false;
    int fd_ = -1;
    std::uint64_t interval_ = 0, next_ = 0;
    struct Snapshot {
        vclp_value_t value;
        runtime::CommitIdentity id;
        std::uint32_t revision;
        bool valid;
    };
    std::vector<SourceContext> contexts_;
    runtime::SourceIdentity coherent_source_{};
    std::uint32_t generation_ = 0;
    std::vector<Snapshot> snapshots_;
    std::vector<const runtime::Output*> selected_outputs_;
    std::vector<Binding> bindings_;
    std::vector<std::int32_t> slot_to_index_;
    std::vector<std::size_t> binding_context_indexes_;
    std::vector<std::uint64_t> last_sampled_commit_by_context_, pending_sampled_commit_by_context_;
    std::vector<std::byte> row_;
    std::size_t selected_ = 0;
    bool coherent_ = false;
    bool active_ = false;
    bool transport_failed_ = false;
    std::array<runtime::ParameterRevision, 32> references_{};
    std::size_t revisions_ = 0;
    std::uint64_t last_fresh_values_ = 0, last_fresh_commits_ = 0;
};
}
#endif
