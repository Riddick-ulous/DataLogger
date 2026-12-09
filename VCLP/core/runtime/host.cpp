#include "core/runtime/host.hpp"

#include <bit>
#include <cmath>

namespace vclp::runtime {

BatchRing::BatchRing(std::uint32_t depth, std::size_t capacity)
    : mask_(depth - 1) {
    if (!std::has_single_bit(depth) || depth >= (1U << 31) || !capacity)
        throw std::invalid_argument("invalid batch ring bounds");
    slots_.resize(depth);
    for (auto& slot : slots_) slot.values.resize(capacity);
}

bool BatchRing::submit(std::span<const Output> values, CommitIdentity identity) noexcept {
    if (values.empty() || values.size() > capacity()) return false;
    const auto head = head_.load(std::memory_order_relaxed);
    if (head - tail_.load(std::memory_order_acquire) == slots_.size()) return false;
    auto& slot = slots_[head & mask_];
    std::copy(values.begin(), values.end(), slot.values.begin());
    slot.count = values.size();
    slot.identity = identity;
    head_.store(head + 1, std::memory_order_release);
    return true;
}

static std::vector<std::uint16_t> inputs(const std::vector<Binding>& bindings,
                                         TaskLimits admitted, std::size_t capacity) {
    if (bindings.size() > signal_store::kMaxSlots || !admitted.attempts ||
        admitted.outputs > capacity)
        throw std::invalid_argument("invalid task admission");
    std::vector<std::uint16_t> result;
    std::size_t outputs = 0;
    for (std::size_t i = 0; i < bindings.size(); ++i) {
        const auto& item = bindings[i];
        if (!item.type) {
            if (item.readable || item.writable)
                throw std::invalid_argument("capability without type");
            continue;
        }
        if ((item.token & 0xffffU) != i || item.type > 12)
            throw std::invalid_argument("invalid scalar binding");
        if (item.readable) result.push_back(static_cast<std::uint16_t>(i));
        if (item.writable) ++outputs;
    }
    if (result.size() > admitted.inputs || outputs > admitted.outputs)
        throw std::invalid_argument("task exceeds admitted bounds");
    return result;
}

thread_local HostContext* HostContext::current_ = nullptr;

HostContext::HostContext(std::uint32_t generation, std::vector<Binding> bindings,
                         const signal_store::Store& store, BatchRing& ring, TaskLimits admitted, SourceIdentity source)
    : generation_(generation), bindings_(std::move(bindings)),
      snapshot_(store, generation, inputs(bindings_, admitted, ring.capacity())),
      ring_(ring), staged_(admitted.outputs), ordinals_(bindings_.size(), SIZE_MAX),
      attempt_limit_(admitted.attempts), source_(source) {}

HostContext* HostContext::active(vclp_ctx_t* ctx) noexcept {
    return current_ && current_->opaque() == ctx ? current_ : nullptr;
}

vclp_status_t HostContext::lifecycle_hook(vclp_ctx_t* ctx, vclp_hook_t hook, bool task,
                                         std::uint64_t start_ns, bool commit_allowed) noexcept {
    if (!ctx) return VCLP_INVALID;
    return reinterpret_cast<HostContext*>(ctx)->invoke(
        hook, task ? Phase::step : Phase::lifecycle, start_ns, commit_allowed);
}

vclp_status_t HostContext::invoke(vclp_hook_t hook, Phase phase, std::uint64_t time_ns,
                                 bool commit_allowed) noexcept {
    if (!hook) return VCLP_INVALID;
    if (current_) return VCLP_BUSY;
    phase_ = phase;
    time_ns_ = time_ns;
    attempts_ = used_ = 0;
    staging_status_ = VCLP_OK;
    if (phase == Phase::step) {
        ++releases_;
        snapshot_.begin();
    }
    current_ = this;
    vclp_status_t status = VCLP_FAULT;
    try { status = hook(opaque()); } catch (...) {}
    current_ = nullptr;
    snapshot_.end();
    const auto batch = std::span{staged_}.first(used_);
    if (phase == Phase::step && status == VCLP_OK) {
        if (staging_status_ != VCLP_OK) status = staging_status_;
        else if (!commit_allowed) status = VCLP_TIMEOUT;
        else if (!batch.empty()) {
            if (ring_.submit(batch, {source_, releases_, commits_ + 1, time_ns_, generation_}))
                ++commits_;
            else status = VCLP_NO_RESOURCE;
        }
    }
    for (const auto& item : batch) ordinals_[item.slot] = SIZE_MAX;
    return status;
}

vclp_status_t HostContext::resolve(vclp_handle_t token, const Binding*& binding) const noexcept {
    const auto slot = token & 0xffffU;
    if (slot >= bindings_.size() || !bindings_[slot].type) return VCLP_NOT_FOUND;
    binding = &bindings_[slot];
    return binding->token == token ? VCLP_OK : VCLP_STALE;
}

vclp_status_t HostContext::read(vclp_ctx_t* ctx, vclp_handle_t token, vclp_value_t* out) noexcept {
    auto* self = active(ctx);
    if (!self || !out) return VCLP_INVALID;
    if (self->phase_ != Phase::step) return VCLP_DENIED;
    const Binding* binding = nullptr;
    if (auto status = self->resolve(token, binding); status != VCLP_OK) return status;
    if (!binding->readable) return VCLP_DENIED;
    const auto value = self->snapshot_.read(static_cast<std::uint16_t>(token));
    if (!value) {
        *out = {.type = binding->type, .generation = self->generation_};
        return VCLP_STALE;
    }
    *out = {value->bits, value->source_ns, value->source_seq, value->epoch,
            value->quality, value->type, 0, value->generation};
    return (out->quality & 3U) == 1U ? VCLP_OK : VCLP_STALE;
}

static bool valid_bits(const Binding& binding, std::uint64_t bits) noexcept {
    switch (binding.type) {
    case 1: case 2: return bits <= UINT8_MAX;
    case 3: case 4: return bits <= UINT16_MAX;
    case 5: case 6: case 12: return bits <= UINT32_MAX;
    case 7: case 8: return true;
    case 9: {
        if (bits > UINT32_MAX) return false;
        const auto f = std::bit_cast<float>(static_cast<std::uint32_t>(bits));
        return std::isfinite(f) || (std::isnan(f) ? binding.allow_nan : binding.allow_inf);
    }
    case 10: {
        const auto f = std::bit_cast<double>(bits);
        return std::isfinite(f) || (std::isnan(f) ? binding.allow_nan : binding.allow_inf);
    }
    case 11: return bits <= 1;
    default: return false;
    }
}

vclp_status_t HostContext::publish(vclp_ctx_t* ctx, vclp_handle_t token,
                                   const vclp_value_t* value) noexcept {
    auto* self = active(ctx);
    if (!self) return VCLP_INVALID;
    if (self->phase_ != Phase::step) return VCLP_DENIED;
    const auto fail = [&](vclp_status_t status) {
        if (self->staging_status_ == VCLP_OK) self->staging_status_ = status;
        return status;
    };
    if (self->attempts_ == self->attempt_limit_) return fail(VCLP_NO_RESOURCE);
    ++self->attempts_;
    const Binding* binding = nullptr;
    if (auto status = self->resolve(token, binding); status != VCLP_OK) return fail(status);
    if (!binding->writable) return fail(VCLP_DENIED);
    if (!value || value->type != binding->type || value->reserved ||
        (value->quality & 0x80) || !valid_bits(*binding, value->bits)) return fail(VCLP_INVALID);
    if (value->generation != self->generation_) return fail(VCLP_STALE);
    const auto slot = static_cast<std::uint16_t>(token);
    auto& ordinal = self->ordinals_[slot];
    if (ordinal == SIZE_MAX) {
        if (self->used_ == self->staged_.size()) return fail(VCLP_NO_RESOURCE);
        ordinal = self->used_++;
    }
    self->staged_[ordinal] = {slot, *value};
    return VCLP_OK;
}

std::uint64_t HostContext::now(vclp_ctx_t* ctx) noexcept {
    const auto* self = active(ctx);
    return self ? self->time_ns_ : 0;
}

const vclp_api_v1_t HostContext::api_{
    sizeof(api_), 1, 1, read, publish,
    [](vclp_ctx_t* ctx, vclp_handle_t, void*, std::uint32_t) -> vclp_status_t {
        return active(ctx) ? VCLP_UNSUPPORTED : VCLP_INVALID;
    }, now,
    [](vclp_ctx_t* ctx, const void*, std::uint32_t) -> vclp_status_t {
        const auto* self = active(ctx);
        return !self ? VCLP_INVALID : self->phase_ == Phase::step ? VCLP_UNSUPPORTED : VCLP_DENIED;
    },
    [](vclp_ctx_t* ctx, std::uint32_t, const void*, std::uint32_t) -> vclp_status_t {
        return active(ctx) ? VCLP_UNSUPPORTED : VCLP_INVALID;
    }
};

} // namespace vclp::runtime

extern "C" const vclp_api_v1_t* vclp_get_api_v1(vclp_ctx_t* ctx) {
    return vclp::runtime::HostContext::active(ctx) ? &vclp::runtime::HostContext::api_ : nullptr;
}
