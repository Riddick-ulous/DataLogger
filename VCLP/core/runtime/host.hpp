#pragma once

#include "contracts/abi/vclp_abi.h"
#include "core/can/tx_port.hpp"
#include "core/lifecycle/host.hpp"
#include "core/scheduler/task_snapshot.hpp"

#include <array>
#include <atomic>
#include <span>

namespace vclp::runtime {

struct Output {
    std::uint16_t slot;
    vclp_value_t value;
};

struct SourceIdentity {
    std::array<std::uint8_t, 16> boot{};
    std::uint16_t time_domain = 0;
    std::uint8_t node = 0, core = 0;
    std::uint32_t task = 0;
    bool operator==(const SourceIdentity&) const = default;
};

using ParameterRevision = std::array<std::uint8_t, 32>;

struct CommitIdentity {
    SourceIdentity source;
    std::uint64_t release_sequence = 0, commit_sequence = 0;
    std::uint64_t dispatch_ns = 0;
    std::uint32_t generation = 0;
    std::uint32_t capture_dropped_before = 0;
    std::optional<ParameterRevision> parameter_revision;
};

// Host coherent-memory SPSC. One producer and one consumer, both fixed for
// the lifetime of the ring. A receiver must finish using the view in its call.
class BatchRing {
public:
    BatchRing(std::uint32_t depth, std::size_t capacity);

    bool submit(std::span<const Output> values, CommitIdentity identity = {},
                std::uint32_t* occupancy = nullptr) noexcept;
    std::size_t capacity() const noexcept { return slots_.front().values.size(); }

    template<class Receive>
    bool consume(Receive&& receive) {
        return consume_commit([&](auto values, const CommitIdentity&) { receive(values); });
    }

    template<class Receive>
    bool consume_commit(Receive&& receive) {
        const auto tail = tail_.load(std::memory_order_relaxed);
        if (tail == head_.load(std::memory_order_acquire)) return false;
        const auto& slot = slots_[tail & mask_];
        receive(std::span<const Output>{slot.values.data(), slot.count}, slot.identity);
        tail_.store(tail + 1, std::memory_order_release);
        return true;
    }

private:
    struct Slot { std::vector<Output> values; std::size_t count = 0; CommitIdentity identity; };
    std::vector<Slot> slots_;
    std::uint32_t mask_;
    alignas(64) std::atomic<std::uint32_t> head_{0};
    alignas(64) std::atomic<std::uint32_t> tail_{0};
};

struct Binding {
    std::uint32_t token;
    std::uint8_t type;
    bool readable;
    bool writable;
    bool allow_nan = false;
    bool allow_inf = false;
    bool parameter = false;
    std::uint8_t structured_kind = 0;
    std::uint32_t max_x = 0, max_y = 0;
    bool full_copy = false;
    bool fixed_dimensions = false;
    std::uint32_t trace_instance = 0;
};

struct TaskLimits {
    std::size_t inputs = 256;
    std::size_t outputs = 64;
    std::size_t attempts = 256;
    std::size_t lookups = 16, parameter_reads = 32, parameter_copy_bytes = 0;
    std::size_t structured_bank_bytes = 128 * 1024;
    std::size_t trace_records = 0;
    std::size_t can_requests = 0;
};

using Phase = lifecycle::HookPhase;

struct ParameterValue {
    vclp_handle_t handle;
    std::uint8_t type;
    std::uint64_t bits;
    std::span<const std::uint64_t> image{};
};

struct alignas(8) LookupTrace {
    ParameterRevision revision;
    double x, y, tx, ty, result;
    std::uint32_t xlo, xhi, ylo, yhi, flags, instance;
};
static_assert(sizeof(LookupTrace) == 96 && offsetof(LookupTrace, flags) == 88);

struct LookupObservation {
    LookupTrace trace;
    std::uint32_t token;
    std::size_t ordinal;
};

class HostContext {
public:
    HostContext(std::uint32_t generation, std::vector<Binding> bindings,
                const signal_store::Store& store, BatchRing& ring, TaskLimits admitted, SourceIdentity source = {});

    vclp_ctx_t* opaque() noexcept { return reinterpret_cast<vclp_ctx_t*>(this); }
    // commit_allowed is the scheduler's deadline decision in the host model.
    vclp_status_t invoke(vclp_hook_t hook, Phase phase, std::uint64_t time_ns,
                         bool commit_allowed = true) noexcept;
    bool select_input(std::uint16_t slot, const std::optional<signal_store::Replacement>& replacement) noexcept;
    std::optional<signal_store::EffectiveView> captured_input_view(std::uint16_t slot) const noexcept {
        return snapshot_.captured_view(slot);
    }
    bool bind_input_generation(std::uint16_t slot, std::uint32_t generation) noexcept {
        return snapshot_.bind_generation(slot, generation);
    }
    bool set_input_freshness(std::uint16_t slot, scheduler::InputFreshness policy) noexcept {
        return snapshot_.set_freshness(slot, policy);
    }
    std::optional<signal_store::Value> captured_input(std::uint16_t slot) const noexcept {
        return snapshot_.captured(slot);
    }
    bool attach_can(can::TxPort& port) noexcept {
        if (tx_ || !limits_.can_requests || releases_ || current_ || !port.claim(generation_)) return false;
        tx_ = &port;
        return true;
    }
    void retire_can() noexcept {
        if (tx_) tx_->retire();
    }
    static HostContext* active(vclp_ctx_t* ctx) noexcept;
    // Control operations belong to the owning host dispatch strand. A verified
    // immutable dataset supplies the revision and complete bound values.
    vclp_status_t prepare_parameters(const ParameterRevision& expected,
                                      const ParameterRevision& revision,
                                      std::span<const ParameterValue> values) noexcept;
    vclp_status_t activate_parameters() noexcept;
    vclp_status_t abort_parameters() noexcept;
    std::span<const LookupObservation> lookup_observations() const noexcept {
        return std::span{traces_}.first(trace_count_);
    }
    std::size_t trace_drops() const noexcept { return trace_drops_; }
    ParameterRevision parameter_revision() const noexcept { return active_revision_; }
    // Internal adapter for a context owned by this runtime.
    static vclp_status_t lifecycle_hook(vclp_ctx_t*, vclp_hook_t, Phase,
                                        std::uint64_t, bool) noexcept;

private:
    static vclp_status_t read(vclp_ctx_t*, vclp_handle_t, vclp_value_t*) noexcept;
    static vclp_status_t publish(vclp_ctx_t*, vclp_handle_t, const vclp_value_t*) noexcept;
    static vclp_status_t param_read(vclp_ctx_t*, vclp_handle_t, void*, std::uint32_t) noexcept;
    static vclp_status_t param_lookup(vclp_ctx_t*, vclp_handle_t, double, double, std::uint32_t, double*) noexcept;
    static vclp_status_t param_part(vclp_ctx_t*, vclp_handle_t, std::uint32_t, std::uint32_t, std::uint32_t, void*, std::uint32_t) noexcept;
    static vclp_status_t param_trace(vclp_ctx_t*, vclp_handle_t, const void*, std::uint32_t) noexcept;
    vclp_status_t structured(vclp_handle_t, const Binding*&) const noexcept;
    bool append_trace(vclp_handle_t token, const LookupTrace& trace) noexcept;
    static std::uint64_t now(vclp_ctx_t*) noexcept;
    vclp_status_t resolve(vclp_handle_t, const Binding*&) const noexcept;
    friend const vclp_api_v1_t* ::vclp_get_api_v1(vclp_ctx_t*);

    static vclp_status_t can_send(vclp_ctx_t*, const void*, std::uint32_t) noexcept;
    static const vclp_api_v1_t api_;
    static thread_local HostContext* current_;
    std::uint32_t generation_;
    std::vector<Binding> bindings_;
    scheduler::TaskSnapshot snapshot_;
    BatchRing& ring_;
    std::vector<Output> staged_;
    std::vector<std::size_t> ordinals_;
    std::size_t attempt_limit_, attempts_ = 0, used_ = 0;
    TaskLimits limits_;
    std::vector<LookupObservation> traces_;
    std::size_t trace_count_ = 0, trace_drops_ = 0, trace_ordinal_ = 0;
    std::size_t lookups_ = 0, parameter_reads_ = 0, copied_bytes_ = 0;
    std::uint64_t time_ns_ = 0;
    vclp_status_t staging_status_ = VCLP_OK;
    Phase phase_ = Phase::init;
    std::vector<std::uint64_t> parameter_banks_[2];
    std::vector<std::vector<std::uint64_t>> images_[2];
    ParameterRevision active_revision_{}, prepared_revision_{};
    bool parameters_prepared_ = false, parameters_active_ = false;
    unsigned active_bank_ = 0;
    SourceIdentity source_;
    std::uint64_t releases_ = 0, commits_ = 0;
    can::TxPort* tx_ = nullptr;
    std::size_t tx_attempts_ = 0;
};
} // namespace vclp::runtime
