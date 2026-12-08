#pragma once

#include "contracts/abi/vclp_abi.h"

#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace vclp::scheduler {

// Deterministic host reference for ICD-02 release ordering. It does not
// model target preemption, WCET, task snapshots or shared-memory transport.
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

class HostScheduler {
public:
    explicit HostScheduler(std::uint64_t epoch_anchor_ns = 0) : anchor_(epoch_anchor_ns) {}

    void add(CyclicTask task) {
        if (task.core >= 4 || task.period_ns == 0 || task.phase_ns >= task.period_ns ||
            task.deadline_ns == 0 || task.deadline_ns > task.period_ns || !task.step ||
            !task.context) {
            throw std::invalid_argument("invalid cyclic task configuration");
        }
        for (const auto& existing : tasks_) {
            if (existing.id == task.id) throw std::invalid_argument("duplicate task ID");
        }
        tasks_.push_back(task);
    }

    const std::vector<Release>& run_until(std::uint64_t end_ns) {
        if (end_ns < cursor_) throw std::invalid_argument("virtual time cannot reverse");
        struct Pending { std::size_t index; std::uint64_t when; };
        std::vector<Pending> pending;
        for (std::size_t index = 0; index < tasks_.size(); ++index) {
            const auto& task = tasks_[index];
            if (task.phase_ns > UINT64_MAX - anchor_) throw std::overflow_error("release overflow");
            const auto first = anchor_ + task.phase_ns;
            if (first > end_ns) continue;
            std::uint64_t sequence = !has_run_ || cursor_ < first ? 0 :
                                     (cursor_ - first) / task.period_ns + 1;
            for (;;) {
                if (sequence > (UINT64_MAX - first) / task.period_ns) break;
                const auto when = first + sequence * task.period_ns;
                if (when > end_ns) break;
                if (pending.size() >= 1'000'000) throw std::length_error("host release limit");
                pending.push_back({index, when});
                ++sequence;
            }
        }
        std::sort(pending.begin(), pending.end(), [this](const Pending& a, const Pending& b) {
            const auto& left = tasks_[a.index];
            const auto& right = tasks_[b.index];
            if (a.when != b.when) return a.when < b.when;
            if (left.core != right.core) return left.core < right.core;
            if (left.priority != right.priority) return left.priority > right.priority;
            return left.id < right.id;
        });
        for (const auto& item : pending) {
            const auto& task = tasks_[item.index];
            const auto start = std::max(item.when, busy_until_[task.core]);
            const bool skipped = start - item.when >= task.deadline_ns;
            if (!skipped && task.simulated_cost_ns > UINT64_MAX - start) {
                throw std::overflow_error("task time overflow");
            }
            const auto finish = skipped ? start : start + task.simulated_cost_ns;
            const auto status = skipped ? VCLP_TIMEOUT : task.step(task.context);
            const bool missed = skipped || finish - item.when > task.deadline_ns;
            busy_until_[task.core] = finish;
            releases_.push_back({task.id, task.core, item.when, start, finish,
                                 status, missed, skipped});
        }
        cursor_ = end_ns;
        has_run_ = true;
        return releases_;
    }

    const std::vector<Release>& releases() const noexcept { return releases_; }

private:
    std::uint64_t anchor_;
    std::uint64_t cursor_ = 0;
    bool has_run_ = false;
    std::uint64_t busy_until_[4]{};
    std::vector<CyclicTask> tasks_;
    std::vector<Release> releases_;
};
} // namespace vclp::scheduler
