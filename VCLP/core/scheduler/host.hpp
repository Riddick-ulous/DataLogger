#pragma once

#include "contracts/abi/vclp_abi.h"
#include "core/scheduler/task_snapshot.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

namespace vclp::scheduler {

// Deterministic host reference for ICD-02 release ordering. It does not
// model target preemption, WCET or shared-memory transport.
using ManagedDispatch = vclp_status_t (*)(vclp_ctx_t*, std::uint32_t,
                                           std::uint64_t, bool) noexcept;

struct CyclicTask {
    std::uint32_t id;
    std::uint8_t core;
    std::uint8_t priority;
    std::uint64_t period_ns;
    std::uint64_t phase_ns;
    std::uint64_t deadline_ns;
    std::uint64_t simulated_cost_ns;
    vclp_hook_t step;
    vclp_ctx_t* context;
    TaskSnapshot* snapshot = nullptr;
    ManagedDispatch dispatch = nullptr;
};

struct Release {
    std::uint32_t task_id;
    std::uint8_t core;
    std::uint64_t scheduled_ns;
    std::uint64_t start_ns;
    std::uint64_t finish_ns;
    vclp_status_t status;
    bool deadline_missed;
    bool skipped;
};

struct EventTask {
    std::uint32_t id;
    std::uint8_t core;
    std::uint8_t priority;
    std::uint64_t deadline_ns;
    std::uint64_t simulated_cost_ns;
    vclp_hook_t step;
    vclp_ctx_t* context;
    std::uint64_t min_interarrival_ns;
    std::size_t max_events_per_second;
    std::size_t queue_depth;
    TaskSnapshot* snapshot = nullptr;
    ManagedDispatch dispatch = nullptr;
};

struct EventCounters {
    std::uint64_t queue_full = 0;
    std::uint64_t rate_limited = 0;
};

class HostScheduler {
public:
    explicit HostScheduler(std::uint64_t epoch_anchor_ns = 0) : anchor_(epoch_anchor_ns) {}

    void add(CyclicTask task) {
        if (task.core >= 4 || task.period_ns == 0 || task.phase_ns >= task.period_ns ||
            task.deadline_ns == 0 || task.deadline_ns > task.period_ns || (!task.step && !task.dispatch) ||
            !task.context) {
            throw std::invalid_argument("invalid cyclic task configuration");
        }
        check_registration(task.id);
        tasks_.push_back(task);
    }

    void add_event(EventTask task) {
        check_registration(task.id);
        if (task.core >= 4 || !task.deadline_ns || (!task.step && !task.dispatch) || !task.context ||
            !task.min_interarrival_ns || !task.max_events_per_second || !task.queue_depth)
            throw std::invalid_argument("invalid event task configuration");
        EventSource source;
        source.pending.reserve(task.queue_depth);
        source.history.resize(task.max_events_per_second);
        source.min_interarrival = task.min_interarrival_ns;
        source.depth = task.queue_depth;
        events_.push_back(std::move(source));
        try {
            tasks_.push_back({task.id, task.core, task.priority, 0, events_.size() - 1,
                              task.deadline_ns, task.simulated_cost_ns, task.step, task.context,
                              task.snapshot, task.dispatch});
        } catch (...) {
            events_.pop_back();
            throw;
        }
    }

    // Host input injection in arrival order per source. Rejected arrivals
    // do not occupy slots or evict an already accepted release.
    vclp_status_t enqueue_event(std::uint32_t id, std::uint64_t when) {
        if (running_ || (has_run_ && when <= cursor_)) return VCLP_INVALID;
        auto* source = event_source(id);
        if (!source) return VCLP_NOT_FOUND;
        if (source->last_arrival && when < *source->last_arrival) return VCLP_INVALID;
        source->last_arrival = when;
        const auto limit = source->history.size();
        if ((source->last_accepted && when - *source->last_accepted < source->min_interarrival) ||
            (source->used == limit && when - source->history[source->next] < 1'000'000'000)) {
            ++source->counters.rate_limited;
            return VCLP_DENIED;
        }
        if (source->pending.size() == source->depth) {
            ++source->counters.queue_full;
            return VCLP_NO_RESOURCE;
        }
        source->pending.push_back(when);
        source->last_accepted = when;
        source->history[source->next] = when;
        source->next = (source->next + 1) % limit;
        source->used = std::min(limit, source->used + 1);
        return VCLP_OK;
    }

    std::optional<EventCounters> event_counters(std::uint32_t id) const noexcept {
        const auto* source = event_source(id);
        if (!source) return std::nullopt;
        return source->counters;
    }

    std::size_t scratch_capacity_bytes() const noexcept {
        return pending_.capacity() * sizeof(Pending) + planned_.capacity() * sizeof(Release);
    }

    const std::vector<Release>& run_until(std::uint64_t end_ns) {
        if (running_ || end_ns < cursor_) throw std::invalid_argument("invalid virtual time advance");
        pending_.clear();
        planned_.clear();
        const auto append = [&](std::size_t index, std::uint64_t when) {
            if (pending_.size() >= 1'000'000) throw std::length_error("host release limit");
            pending_.push_back({index, when});
        };
        for (std::size_t index = 0; index < tasks_.size(); ++index) {
            const auto& task = tasks_[index];
            if (task.period_ns == 0) {
                for (auto when : events_[task.phase_ns].pending) {
                    if (when > end_ns) break;
                    append(index, when);
                }
                continue;
            }
            if (task.phase_ns > UINT64_MAX - anchor_) throw std::overflow_error("release overflow");
            const auto first = anchor_ + task.phase_ns;
            if (first > end_ns) continue;
            std::uint64_t sequence = 0;
            if (has_run_ && cursor_ >= first) {
                sequence = (cursor_ - first) / task.period_ns;
                if (sequence == UINT64_MAX) continue;
                ++sequence;
            }
            for (;;) {
                if (sequence > (UINT64_MAX - first) / task.period_ns) break;
                const auto when = first + sequence * task.period_ns;
                if (when > end_ns) break;
                append(index, when);
                if (sequence == UINT64_MAX) break;
                ++sequence;
            }
        }
        std::sort(pending_.begin(), pending_.end(), [this](const Pending& a, const Pending& b) {
            const auto& left = tasks_[a.index];
            const auto& right = tasks_[b.index];
            if (a.when != b.when) return a.when < b.when;
            if (left.core != right.core) return left.core < right.core;
            if (left.priority != right.priority) return left.priority > right.priority;
            return left.id < right.id;
        });
        auto busy = busy_until_;
        planned_.reserve(pending_.size());
        for (const auto& item : pending_) {
            const auto& task = tasks_[item.index];
            const auto start = std::max(item.when, busy[task.core]);
            const bool skipped = start - item.when >= task.deadline_ns;
            if (!skipped && task.simulated_cost_ns > UINT64_MAX - start) {
                throw std::overflow_error("task time overflow");
            }
            const auto finish = skipped ? start : start + task.simulated_cost_ns;
            const bool missed = skipped || finish - item.when > task.deadline_ns;
            busy[task.core] = finish;
            planned_.push_back({task.id, task.core, item.when, start, finish,
                                skipped ? VCLP_TIMEOUT : VCLP_OK, missed, skipped});
        }
        releases_.reserve(releases_.size() + planned_.size());
        running_ = true;
        for (std::size_t i = 0; i < planned_.size(); ++i) {
            auto& release = planned_[i];
            const auto& task = tasks_[pending_[i].index];
            if (!release.skipped) {
                if (task.snapshot) task.snapshot->begin();
                try {
                    release.status = task.dispatch
                        ? task.dispatch(task.context, task.id, release.start_ns, !release.deadline_missed)
                        : task.step(task.context);
                }
                catch (...) { release.status = VCLP_FAULT; }
                if (task.snapshot) task.snapshot->end();
            }
            releases_.push_back(release);
        }
        running_ = false;
        busy_until_ = busy;
        for (auto& source : events_)
            source.pending.erase(source.pending.begin(),
                                 std::upper_bound(source.pending.begin(), source.pending.end(), end_ns));
        cursor_ = end_ns;
        has_run_ = true;
        return releases_;
    }

    const std::vector<Release>& releases() const noexcept { return releases_; }

    // The control owner has consumed the reported releases. Retain the
    // scheduler cursor and admission state for the next advance.
    void clear_release_history() {
        if (running_) throw std::logic_error("scheduler is dispatching");
        releases_.clear();
    }

private:
    struct Pending { std::size_t index; std::uint64_t when; };

    struct EventSource {
        std::vector<std::uint64_t> pending, history;
        std::optional<std::uint64_t> last_arrival, last_accepted;
        std::size_t depth = 0, next = 0, used = 0;
        std::uint64_t min_interarrival = 0;
        EventCounters counters;
    };

    void check_registration(std::uint32_t id) const {
        if (has_run_ || running_) throw std::logic_error("scheduler registration closed");
        for (const auto& task : tasks_) {
            if (task.id == id) throw std::invalid_argument("duplicate task ID");
        }
    }

    const EventSource* event_source(std::uint32_t id) const noexcept {
        for (const auto& task : tasks_) {
            if (task.id == id && task.period_ns == 0) return &events_[task.phase_ns];
        }
        return nullptr;
    }
    EventSource* event_source(std::uint32_t id) noexcept {
        return const_cast<EventSource*>(std::as_const(*this).event_source(id));
    }

    std::uint64_t anchor_;
    std::uint64_t cursor_ = 0;
    bool has_run_ = false;
    bool running_ = false;
    std::array<std::uint64_t, 4> busy_until_{};
    std::vector<CyclicTask> tasks_;
    std::vector<EventSource> events_;
    // Retain lazily-grown bounded capacity so recurring owner ticks do not
    // allocate scratch after the largest admitted release window is observed.
    std::vector<Pending> pending_;
    std::vector<Release> planned_;
    std::vector<Release> releases_;
};
} // namespace vclp::scheduler
