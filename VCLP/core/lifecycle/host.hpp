#pragma once

#include "sdk/include/vclp_sdk.hpp"

#include <cstdint>

namespace vclp::lifecycle {

enum class HookPhase { init, start, step, stop, shutdown };

enum class State { loaded, ready, running, fault, shutdown, unloaded };

// Host reference invoking the approved C ABI descriptor. The caller owns the
// opaque context and controls placement/scheduling separately.
class HostApp {
public:
    using InvokeHook = vclp_status_t (*)(vclp_ctx_t*, vclp_hook_t, HookPhase,
                                         std::uint64_t, bool) noexcept;

    HostApp(const vclp_app_desc_v1_t* descriptor, vclp_ctx_t* context,
            InvokeHook adapter = nullptr)
        : descriptor_(descriptor), context_(context), adapter_(adapter) {}

    State state() const noexcept { return state_; }

    bool shares_descriptor(const HostApp& other) const noexcept {
        return descriptor_ && descriptor_ == other.descriptor_;
    }

    vclp_status_t validate() const noexcept {
        if (!context_) return VCLP_INVALID;
        const auto status = vclp::check_descriptor(descriptor_);
        if (status != VCLP_OK) return status;
        for (std::uint32_t i = 0; i < descriptor_->task_count; ++i) {
            if (!descriptor_->tasks[i].step) return VCLP_INVALID;
            for (std::uint32_t j = 0; j < i; ++j) {
                if (descriptor_->tasks[i].task_id == descriptor_->tasks[j].task_id)
                    return VCLP_INVALID;
            }
        }
        return VCLP_OK;
    }

    vclp_status_t init() noexcept {
        if (state_ != State::loaded) return VCLP_INVALID;
        const auto status = validate();
        if (status != VCLP_OK) return status;
        return invoke(descriptor_->init, State::ready, HookPhase::init);
    }
    vclp_status_t start() noexcept {
        if (state_ != State::ready) return VCLP_INVALID;
        return invoke(descriptor_->start, State::running, HookPhase::start);
    }
    vclp_status_t step(std::uint32_t task_id, std::uint64_t start_ns = 0,
                       bool commit_allowed = true) noexcept {
        return step_in_context(task_id, context_, start_ns, commit_allowed);
    }

    // Only the owning scheduler selects the admitted task context. All
    // releases and lifecycle hooks still share this application state.
    vclp_status_t step_in_context(std::uint32_t task_id, vclp_ctx_t* context,
                                  std::uint64_t start_ns, bool commit_allowed) noexcept {
        if (!context) return VCLP_INVALID;
        if (state_ != State::running) return VCLP_INVALID;
        for (std::uint32_t i = 0; i < descriptor_->task_count; ++i) {
            if (descriptor_->tasks[i].task_id == task_id)
                return invoke(descriptor_->tasks[i].step, State::running, HookPhase::step, start_ns, commit_allowed, context);
        }
        return VCLP_NOT_FOUND;
    }
    vclp_status_t stop() noexcept {
        if (state_ != State::running) return VCLP_INVALID;
        return invoke(descriptor_->stop, State::ready, HookPhase::stop);
    }
    vclp_status_t shutdown() noexcept {
        if (state_ != State::ready) return VCLP_INVALID;
        return invoke(descriptor_->shutdown, State::shutdown, HookPhase::shutdown);
    }
    // Called by the control owner at a quiescent dispatch boundary.
    // A failed start follows successful init, so shutdown owns cleanup.
    vclp_status_t shutdown_after_failed_start() noexcept {
        if (state_ != State::fault || fault_phase_ != HookPhase::start)
            return VCLP_INVALID;
        return invoke(descriptor_->shutdown, State::shutdown, HookPhase::shutdown);
    }

    vclp_status_t unload() noexcept {
        if (state_ != State::shutdown) return VCLP_BUSY;
        descriptor_ = nullptr;
        context_ = nullptr;
        state_ = State::unloaded;
        return VCLP_OK;
    }

private:
    vclp_status_t invoke(vclp_hook_t hook, State next, HookPhase phase,
                         std::uint64_t start_ns = 0, bool commit_allowed = true,
                         vclp_ctx_t* context = nullptr) noexcept {
        if (!context) context = context_;
        vclp_status_t status = VCLP_FAULT;
        try {
            status = adapter_ ? adapter_(context, hook, phase, start_ns, commit_allowed)
                              : hook(context);
        } catch (...) { status = VCLP_FAULT; }
        if (status == VCLP_OK) state_ = next;
        else if (!adapter_ || phase != HookPhase::step || (status != VCLP_TIMEOUT && status != VCLP_NO_RESOURCE)) {
            state_ = State::fault;
            fault_phase_ = phase;
        }
        return status;
    }
    const vclp_app_desc_v1_t* descriptor_;
    vclp_ctx_t* context_;
    InvokeHook adapter_;
    HookPhase fault_phase_ = HookPhase::init;
    State state_ = State::loaded;
};
} // namespace vclp::lifecycle
