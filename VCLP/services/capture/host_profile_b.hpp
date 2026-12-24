#pragma once

// Linux Virtual ECU recorder route. One atomic FIFO record per admitted
// commit, with a bounded kernel queue and no waiting in the receiver.
#if defined(__linux__)
#include "core/runtime/host.hpp"
#include "services/capture/host_record_blocks.hpp"
#include <memory>
#include <bit>
#include <cmath>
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
    enum class SamplingMode : std::uint8_t { periodic = 0, source_event = 1, change = 2, delta = 3 };
    struct Binding {
        std::uint16_t slot;
        std::uint8_t type;
        std::uint32_t context;
        SamplingMode mode = SamplingMode::periodic;
        std::uint64_t interval_ns = 0;
        std::uint64_t delta_bits = 0;
        std::uint64_t hysteresis_bits = 0;
        std::uint32_t condition = UINT32_MAX;
    };
    struct ConditionBinding { std::uint16_t slot; std::uint8_t type; std::uint32_t context; };
    struct SourceContext {
        std::uint32_t reference;
        runtime::SourceIdentity source;
        std::uint32_t generation;
    };
    enum class SampleResult { not_due, unavailable, accepted, lost };
    struct Snapshot {
        vclp_value_t value;
        runtime::CommitIdentity id;
        std::uint32_t revision;
        bool valid;
    };
    struct EventBaseline {
        std::uint64_t bits = 0;
        std::uint8_t quality = 0;
        bool valid = false;
    };

    ~HostProfileB() { stop(); }

    bool start(const char* fifo, std::uint64_t interval, runtime::SourceIdentity source, runtime::SourceIdentity slow_source,
               std::uint32_t generation, std::span<const Binding> selection, unsigned fifo_bytes, bool coherent, unsigned block_count) {
        const std::array<SourceContext, 2> contexts{{{1, source, generation}, {2, slow_source, generation}}};
        return start(fifo, interval, contexts, selection, fifo_bytes, coherent, block_count);
    }

    bool start(const char* fifo, std::uint64_t interval, std::span<const SourceContext> contexts,
               std::span<const Binding> selection, unsigned fifo_bytes, bool coherent, unsigned block_count,
               std::span<const ConditionBinding> conditions = {}) {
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
        if (conditions.size() > max_channels) return false;
        if ((!block_count && row_bytes > 4096) || block_count > 64 || row_bytes > 524288) return false;
        try {
            bindings_.assign(selection.begin(), selection.end());
            contexts_.assign(contexts.begin(), contexts.end());
            snapshots_.assign(selection.size(), Snapshot{});
            emitted_.assign(selection.size(), EventBaseline{});
            event_mask_.assign(selection.size(), false);
            event_latched_.assign(selection.size(), false);
            event_seen_.assign(selection.size(), false);
            event_last_ns_.assign(selection.size(), 0);
            selected_outputs_.assign(selection.size(), nullptr);
            conditions_.assign(conditions.begin(), conditions.end());
            condition_values_.assign(conditions.size(), Snapshot{});
            condition_outputs_.assign(conditions.size(), nullptr);
            if (!conditions.empty()) condition_slot_to_index_.assign(65536, -1);
            slot_to_index_.assign(65536, -1);
            binding_context_indexes_.resize(selection.size());
            last_sampled_commit_by_context_.assign(contexts.size(), 0);
            pending_sampled_commit_by_context_.assign(contexts.size(), 0);
            for (std::size_t i = 0; i < selection.size(); ++i) {
                if (selection[i].mode > SamplingMode::delta ||
                    (selection[i].mode != SamplingMode::periodic && !selection[i].interval_ns)) return false;
                if (selection[i].mode == SamplingMode::delta &&
                    (selection[i].type == 11 || selection[i].type == 12 || !selection[i].delta_bits ||
                     selection[i].hysteresis_bits >= selection[i].delta_bits)) return false;
                if (slot_to_index_[selection[i].slot] >= 0) return false;
                const auto context = std::find_if(contexts.begin(), contexts.end(), [&](const auto& entry) {
                    return entry.reference == selection[i].context;
                });
                if (context == contexts.end()) return false;
                binding_context_indexes_[i] = static_cast<std::size_t>(context - contexts.begin());
                if (selection[i].condition != UINT32_MAX && selection[i].condition >= conditions.size()) return false;
                slot_to_index_[selection[i].slot] = static_cast<std::int32_t>(i);
            }
            for (std::size_t i = 0; i < conditions.size(); ++i) {
                const auto& condition = conditions[i];
                if (condition.type != 11 || condition_slot_to_index_[condition.slot] >= 0) return false;
                const auto context = std::find_if(contexts.begin(), contexts.end(), [&](const auto& entry) {
                    return entry.reference == condition.context;
                });
                if (context == contexts.end()) return false;
                (void)context;
                condition_slot_to_index_[condition.slot] = static_cast<std::int32_t>(i);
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
        std::fill(condition_values_.begin(), condition_values_.end(), Snapshot{});
        std::fill(emitted_.begin(), emitted_.end(), EventBaseline{});
        std::fill(event_mask_.begin(), event_mask_.end(), false);
        std::fill(event_latched_.begin(), event_latched_.end(), false);
        std::fill(event_seen_.begin(), event_seen_.end(), false);
        std::fill(event_last_ns_.begin(), event_last_ns_.end(), 0);
        coherent_source_ = contexts.front().source;
        generation_ = contexts.front().generation;
        interval_ = interval;
        next_ = accepted = lost = 0;
        transport_failed_ = false;
        revisions_ = 0;
        last_fresh_values_ = last_fresh_commits_ = 0;
        event_suppressed_ = 0;
        invalidated_ = false;
        block_high_water = 0;
        block_bytes = 0;
        external_schedule_ = false;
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
        external_schedule_ = true;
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
        std::fill(selected_outputs_.begin(), selected_outputs_.end(), nullptr);
        std::fill(condition_outputs_.begin(), condition_outputs_.end(), nullptr);
        for (const auto& output : values) {
            if (output.slot >= slot_to_index_.size()) continue;
            const auto mapped = slot_to_index_[output.slot];
            if (mapped >= 0) {
                auto*& target = selected_outputs_[static_cast<std::size_t>(mapped)];
                if (target) {
                    ++lost;
                    return;
                }
                target = &output;
            }
            const auto condition_mapped = conditions_.empty() ? -1 : condition_slot_to_index_[output.slot];
            if (condition_mapped >= 0) {
                auto*& condition_target = condition_outputs_[static_cast<std::size_t>(condition_mapped)];
                if (condition_target) { ++lost; return; }
                condition_target = &output;
            }
        }
        std::fill(event_mask_.begin(), event_mask_.end(), false);
        bool event_due = false;
        for (std::size_t i = 0; i < conditions_.size(); ++i) {
            const auto* sample = condition_outputs_[i];
            if (conditions_[i].context != context->reference || !sample) continue;
            if (sample->value.type != 11 || sample->value.generation != id.generation ||
                sample->value.epoch != 0 || sample->value.quality > 127) {
                condition_values_[i] = {};
                ++lost;
                continue;
            }
            condition_values_[i] = Snapshot{sample->value, id, reference, true};
        }
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            if (binding.context != context->reference) continue;
            const auto* sample = selected_outputs_[i];
            if (!sample) continue;
            if (sample->value.type != binding.type || sample->value.epoch != 0 ||
                sample->value.generation != id.generation || sample->value.quality > 127 ||
                (id.parameter_revision && !reference)) {
                snapshots_[i] = {};
                ++lost;
                continue;
            }
            const Snapshot current{sample->value, id, reference, true};
            snapshots_[i] = current;
            if (!condition_enabled(binding, current)) continue;
            if (binding.mode == SamplingMode::periodic || !event_wants(i, current)) continue;
            const auto time = id.dispatch_ns;
            if (event_seen_[i] &&
                (time < event_last_ns_[i] || time - event_last_ns_[i] < binding.interval_ns)) {
                ++event_suppressed_;
                continue;
            }
            event_mask_[i] = true;
            event_due = true;
        }
        if (event_due) (void)emit_event_row(id.dispatch_ns);
    }

    SampleResult sample(std::uint64_t time) noexcept {
        if (fd_ < 0 || !active_ || invalidated_) return SampleResult::lost;
        if (!interval_ && !external_schedule_) return SampleResult::not_due;
        if (time < next_) return SampleResult::not_due;
        for (std::size_t i = 0; i < selected_; ++i)
            if (!snapshots_[i].valid) return SampleResult::unavailable;
        next_ = time + std::min(interval_, UINT64_MAX - time);
        bool any_enabled = false;
        for (std::size_t i = 0; i < selected_; ++i) {
            if (condition_enabled(bindings_[i], snapshots_[i])) any_enabled = true;
        }
        if (!any_enabled) { ++conditional_suppressed_; return SampleResult::unavailable; }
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
            put(static_cast<std::uint8_t>(condition_enabled(binding, snapshot) ? value.quality : 0));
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
    std::uint64_t event_suppressed() const noexcept { return event_suppressed_; }
    std::uint64_t conditional_suppressed() const noexcept { return conditional_suppressed_; }

private:
    bool condition_enabled(const Binding& binding, const Snapshot& value) const noexcept {
        if (binding.condition == UINT32_MAX) return true;
        if (binding.condition >= condition_values_.size()) return false;
        const auto& condition = condition_values_[binding.condition];
        return condition.valid && condition.id.source == value.id.source &&
               condition.id.commit_sequence == value.id.commit_sequence &&
               condition.id.release_sequence == value.id.release_sequence &&
               (condition.value.quality & 3u) == 1u && (condition.value.bits & 1u) != 0;
    }
    static constexpr std::array<unsigned, 12> widths{1,1,2,2,4,4,8,8,4,8,1,4};
    static std::uint64_t unsigned_value(std::uint8_t type, std::uint64_t bits) noexcept {
        const auto width = widths[type - 1];
        return width == 8 ? bits : bits & ((std::uint64_t{1} << (width * 8)) - 1);
    }

    static std::int64_t signed_value(std::uint8_t type, std::uint64_t bits) noexcept {
        const auto width = widths[type - 1];
        if (width == 8) return std::bit_cast<std::int64_t>(bits);
        const auto bit_count = width * 8;
        const auto mask = (std::uint64_t{1} << bit_count) - 1;
        const auto raw = bits & mask;
        const auto sign = std::uint64_t{1} << (bit_count - 1);
        return std::bit_cast<std::int64_t>((raw & sign) ? raw | ~mask : raw);
    }

    static bool equal_value(std::uint8_t type, std::uint64_t left, std::uint64_t right) noexcept {
        if (type == 9) {
            const auto a = std::bit_cast<float>(static_cast<std::uint32_t>(left));
            const auto b = std::bit_cast<float>(static_cast<std::uint32_t>(right));
            return a == b || (std::isnan(a) && std::isnan(b));
        }
        if (type == 10) {
            const auto a = std::bit_cast<double>(left);
            const auto b = std::bit_cast<double>(right);
            return a == b || (std::isnan(a) && std::isnan(b));
        }
        return unsigned_value(type, left) == unsigned_value(type, right);
    }

    bool delta_crossed(std::size_t index, const Snapshot& current) noexcept {
        const auto& binding = bindings_[index];
        const auto previous_bits = emitted_[index].bits;
        bool high = false;
        if (binding.type == 9 || binding.type == 10) {
            long double now_value = binding.type == 9
                ? static_cast<long double>(std::bit_cast<float>(static_cast<std::uint32_t>(current.value.bits)))
                : static_cast<long double>(std::bit_cast<double>(current.value.bits));
            long double old_value = binding.type == 9
                ? static_cast<long double>(std::bit_cast<float>(static_cast<std::uint32_t>(previous_bits)))
                : static_cast<long double>(std::bit_cast<double>(previous_bits));
            if (std::isnan(now_value) || std::isnan(old_value))
                return std::isnan(now_value) != std::isnan(old_value);
            const auto difference = now_value == old_value ? 0.0L : std::fabs(now_value - old_value);
            const auto threshold = static_cast<long double>(std::bit_cast<double>(binding.delta_bits));
            const auto hysteresis = static_cast<long double>(std::bit_cast<double>(binding.hysteresis_bits));
            high = difference >= threshold;
            if (!high && difference <= threshold - hysteresis) event_latched_[index] = false;
        } else {
            std::uint64_t difference = 0;
            if (binding.type == 2 || binding.type == 4 || binding.type == 6 ||
                binding.type == 8 || binding.type == 12) {
                const auto now_value = signed_value(binding.type, current.value.bits);
                const auto old_value = signed_value(binding.type, previous_bits);
                const auto now_ordered = std::bit_cast<std::uint64_t>(now_value) ^ (std::uint64_t{1} << 63);
                const auto old_ordered = std::bit_cast<std::uint64_t>(old_value) ^ (std::uint64_t{1} << 63);
                difference = now_ordered > old_ordered ? now_ordered - old_ordered : old_ordered - now_ordered;
            } else {
                const auto now_value = unsigned_value(binding.type, current.value.bits);
                const auto old_value = unsigned_value(binding.type, previous_bits);
                difference = now_value > old_value ? now_value - old_value : old_value - now_value;
            }
            high = difference >= binding.delta_bits;
            if (!high && difference <= binding.delta_bits - binding.hysteresis_bits)
                event_latched_[index] = false;
        }
        if (high) event_latched_[index] = true;
        return event_latched_[index];
    }

    bool event_wants(std::size_t index, const Snapshot& current) noexcept {
        const auto& binding = bindings_[index];
        const auto& previous = emitted_[index];
        if (!previous.valid || previous.quality != current.value.quality) return true;
        if (binding.mode == SamplingMode::source_event) return true;
        if (!(current.value.quality & 1)) return false;
        if (binding.mode == SamplingMode::change)
            return !equal_value(binding.type, previous.bits, current.value.bits);
        return binding.mode == SamplingMode::delta && delta_crossed(index, current);
    }

    bool emit_event_row(std::uint64_t capture_time) noexcept {
        static_assert(std::endian::native == std::endian::little);
        auto* cursor = row_.data();
        const auto put = [&](auto field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(static_cast<double>(capture_time) / 1e9);
        put(capture_time);
        for (std::size_t index = 0; index < selected_; ++index) {
            const auto& binding = bindings_[index];
            const auto& snapshot = snapshots_[index];
            const bool valid_snapshot = snapshot.valid;
            const auto& value = snapshot.value;
            const auto& identity = snapshot.id;
            const auto width = widths[binding.type - 1];
            const auto bits = valid_snapshot ? value.bits : 0;
            std::memcpy(cursor, &bits, width);
            cursor += width;
            put(binding.context);
            put(valid_snapshot ? value.source_seq : std::uint32_t{0});
            put(valid_snapshot ? value.source_ns : std::uint64_t{0});
            put(valid_snapshot ? identity.dispatch_ns : std::uint64_t{0});
            put(valid_snapshot ? identity.commit_sequence : std::uint64_t{0});
            put(valid_snapshot ? identity.release_sequence : std::uint64_t{0});
            put(valid_snapshot ? snapshot.revision : std::uint32_t{0});
            put(std::uint32_t{0});
            put(static_cast<std::uint8_t>(valid_snapshot && event_mask_[index] ? value.quality : 0));
            put(static_cast<std::uint8_t>(valid_snapshot && identity.dispatch_ns != capture_time));
        }
        const auto size = static_cast<std::size_t>(cursor - row_.data());
        const bool queued = blocks_ ? blocks_->submit(std::span(row_).first(size))
                                    : ::write(fd_, row_.data(), size) == static_cast<ssize_t>(size);
        if (!queued) {
            ++lost;
            return false;
        }
        ++accepted;
        for (std::size_t index = 0; index < selected_; ++index) {
            if (!event_mask_[index]) continue;
            emitted_[index] = {snapshots_[index].value.bits,
                               snapshots_[index].value.quality, true};
            event_last_ns_[index] = capture_time;
            event_seen_[index] = true;
            event_latched_[index] = false;
        }
        return true;
    }

    std::unique_ptr<HostRecordBlocks> blocks_;
    bool invalidated_ = false, external_schedule_ = false;
    int fd_ = -1;
    std::uint64_t interval_ = 0, next_ = 0;
    std::vector<SourceContext> contexts_;
    runtime::SourceIdentity coherent_source_{};
    std::uint32_t generation_ = 0;
    std::vector<Snapshot> snapshots_;
    std::vector<ConditionBinding> conditions_;
    std::vector<Snapshot> condition_values_;
    std::vector<const runtime::Output*> condition_outputs_;
    std::vector<std::int32_t> condition_slot_to_index_;
    std::vector<EventBaseline> emitted_;
    std::vector<bool> event_mask_, event_latched_, event_seen_;
    std::vector<std::uint64_t> event_last_ns_;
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
    std::uint64_t event_suppressed_ = 0;
    std::uint64_t conditional_suppressed_ = 0;
};
}
#endif
