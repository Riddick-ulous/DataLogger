#include "core/compat/scalar_bit_cast.hpp"
#include "core/runtime/parameter_image.hpp"
#include "core/runtime/host.hpp"

#include <bit>
#include <cmath>
#include <cstring>

namespace vclp::runtime {

BatchRing::BatchRing(std::uint32_t depth, std::size_t capacity)
    : mask_(depth - 1) {
    if (!std::has_single_bit(depth) || depth >= (1U << 31) || !capacity)
        throw std::invalid_argument("invalid batch ring bounds");
    slots_.resize(depth);
    for (auto& slot : slots_) slot.values.resize(capacity);
}

bool BatchRing::submit(std::span<const Output> values, CommitIdentity identity,
                       std::uint32_t* occupancy) noexcept {
    if (values.empty() || values.size() > capacity()) return false;
    const auto head = head_.load(std::memory_order_relaxed);
    const auto used = head - tail_.load(std::memory_order_acquire);
    if (used == slots_.size()) return false;
    auto& slot = slots_[head & mask_];
    std::copy(values.begin(), values.end(), slot.values.begin());
    slot.count = values.size();
    slot.identity = identity;
    head_.store(head + 1, std::memory_order_release);
    if (occupancy) *occupancy = used + 1;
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
            if (item.readable || item.writable || item.parameter)
                throw std::invalid_argument("capability without type");
            continue;
        }
        if ((item.token & 0xffffU) != i || item.type > 12)
            throw std::invalid_argument("invalid scalar binding");
        if (item.parameter && (item.readable || item.writable))
            throw std::invalid_argument("parameter cannot use signal access");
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
      attempt_limit_(admitted.attempts), limits_(admitted), traces_(admitted.trace_records), source_(source) {
    for (auto& images : images_) images.resize(bindings_.size());
    if (std::any_of(bindings_.begin(), bindings_.end(), [](const auto& b) { return b.parameter; }))
        for (auto& bank : parameter_banks_) bank.resize(bindings_.size());
}

HostContext* HostContext::active(vclp_ctx_t* ctx) noexcept {
    return current_ && current_->opaque() == ctx ? current_ : nullptr;
}

vclp_status_t HostContext::lifecycle_hook(vclp_ctx_t* ctx, vclp_hook_t hook, Phase phase,
                                         std::uint64_t start_ns, bool commit_allowed) noexcept {
    if (!ctx) return VCLP_INVALID;
    return reinterpret_cast<HostContext*>(ctx)->invoke(
        hook, phase, start_ns, commit_allowed);
}

vclp_status_t HostContext::invoke(vclp_hook_t hook, Phase phase, std::uint64_t time_ns,
                                 bool commit_allowed) noexcept {
    if (!hook) return VCLP_INVALID;
    if (current_) return VCLP_BUSY;
    phase_ = phase;
    time_ns_ = time_ns;
    attempts_ = used_ = lookups_ = parameter_reads_ = copied_bytes_ = 0;
    trace_count_ = trace_drops_ = trace_ordinal_ = 0;
    staging_status_ = VCLP_OK;
    tx_attempts_ = 0;
    if (phase == Phase::step) {
        ++releases_;
        snapshot_.begin(time_ns);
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
            if (ring_.submit(batch, {source_, releases_, commits_ + 1, time_ns_, generation_, 0,
                                    parameters_active_ ? std::optional{active_revision_} : std::nullopt}))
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
        const auto f = vclp::compat::scalar_bit_cast<float>(static_cast<std::uint32_t>(bits));
        return std::isfinite(f) || (std::isnan(f) ? binding.allow_nan : binding.allow_inf);
    }
    case 10: {
        const auto f = vclp::compat::scalar_bit_cast<double>(bits);
        return std::isfinite(f) || (std::isnan(f) ? binding.allow_nan : binding.allow_inf);
    }
    case 11: return bits <= 1;
    default: return false;
    }
}

bool HostContext::select_input(std::uint16_t slot,
                               const std::optional<signal_store::Replacement>& replacement) noexcept {
    if (slot >= bindings_.size() || !bindings_[slot].readable) return false;
    if (replacement && (replacement->value.type != bindings_[slot].type ||
                        replacement->value.source_ns > replacement->valid_until_ns ||
                        !valid_bits(bindings_[slot], replacement->value.bits))) return false;
    return snapshot_.select(slot, replacement);
}

vclp_status_t HostContext::prepare_parameters(const ParameterRevision& expected,
                                               const ParameterRevision& revision,
                                               std::span<const ParameterValue> values) noexcept {
    if (current_ || parameters_prepared_) return VCLP_BUSY;
    if (active_revision_ != expected) return VCLP_STALE;
    if (revision == ParameterRevision{}) return VCLP_INVALID;
    auto& bank = parameter_banks_[active_bank_ ^ 1U];
    std::size_t next = 0, bytes = 0;
    for (std::size_t slot = 0; slot < bindings_.size(); ++slot) {
        const auto& binding = bindings_[slot];
        if (!binding.parameter) continue;
        if (next == values.size()) return VCLP_INVALID;
        const auto& value = values[next++];
        if (value.handle != binding.token || value.type != binding.type ||
            (!binding.structured_kind && (!value.image.empty() || !valid_bits(binding, value.bits))))
            return VCLP_INVALID;
        if (binding.structured_kind) {
            const ParameterImage image(value.image);
            if (!image.valid(binding.structured_kind, binding.max_x, binding.max_y) ||
                (binding.fixed_dimensions && (image.header.nx != binding.max_x ||
                                              image.header.ny != binding.max_y))) return VCLP_INVALID;
            if (value.image.size_bytes() > limits_.structured_bank_bytes - bytes)
                return VCLP_NO_RESOURCE;
            bytes += value.image.size_bytes();
            try {
                images_[active_bank_ ^ 1U][slot].assign(value.image.begin(), value.image.end());
            } catch (const std::bad_alloc&) {
                return VCLP_NO_RESOURCE;
            }
        }
        bank[slot] = value.bits;
    }
    if (next == 0 || next != values.size()) return VCLP_INVALID;
    prepared_revision_ = revision;
    parameters_prepared_ = true;
    return VCLP_OK;
}

vclp_status_t HostContext::activate_parameters() noexcept {
    if (current_) return VCLP_BUSY;
    if (!parameters_prepared_) return VCLP_NOT_FOUND;
    active_bank_ ^= 1U;
    active_revision_ = prepared_revision_;
    parameters_prepared_ = false;
    parameters_active_ = true;
    return VCLP_OK;
}

vclp_status_t HostContext::abort_parameters() noexcept {
    if (current_) return VCLP_BUSY;
    if (!parameters_prepared_) return VCLP_NOT_FOUND;
    parameters_prepared_ = false;
    return VCLP_OK;
}

vclp_status_t HostContext::param_read(vclp_ctx_t* ctx, vclp_handle_t token,
                                     void* out, std::uint32_t length) noexcept {
    auto* self = active(ctx);
    if (!self || !out) return VCLP_INVALID;
    if (self->phase_ == Phase::stop || self->phase_ == Phase::shutdown) return VCLP_DENIED;
    const Binding* binding = nullptr;
    if (auto status = self->resolve(token, binding); status != VCLP_OK) return status;
    if (!binding->parameter || binding->structured_kind) return VCLP_DENIED;
    constexpr std::array widths{0U, 1U, 1U, 2U, 2U, 4U, 4U, 8U, 8U, 4U, 8U, 1U, 4U};
    if (length != widths[binding->type]) return VCLP_INVALID;
    if (!self->parameters_active_) return VCLP_STALE;
    const auto bits = self->parameter_banks_[self->active_bank_][static_cast<std::uint16_t>(token)];
    switch (length) {
    case 1: { const auto v = static_cast<std::uint8_t>(bits); std::memcpy(out, &v, 1); break; }
    case 2: { const auto v = static_cast<std::uint16_t>(bits); std::memcpy(out, &v, 2); break; }
    case 4: { const auto v = static_cast<std::uint32_t>(bits); std::memcpy(out, &v, 4); break; }
    case 8: std::memcpy(out, &bits, 8); break;
    }
    return VCLP_OK;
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

vclp_status_t HostContext::structured(vclp_handle_t token, const Binding*& binding) const noexcept {
    if (phase_ != Phase::step) return VCLP_DENIED;
    if (auto status = resolve(token, binding); status != VCLP_OK) return status;
    if (!binding->parameter || !binding->structured_kind) return VCLP_DENIED;
    return parameters_active_ ? VCLP_OK : VCLP_STALE;
}

vclp_status_t HostContext::param_lookup(vclp_ctx_t* ctx, vclp_handle_t token, double x,
                                      double y, std::uint32_t instance, double* out) noexcept {
    auto* self = active(ctx);
    if (!self || !out || reinterpret_cast<std::uintptr_t>(out) % 8) return VCLP_INVALID;
    const Binding* binding = nullptr;
    if (auto status = self->structured(token, binding); status != VCLP_OK) return status;
    if (self->lookups_ == self->limits_.lookups) return VCLP_NO_RESOURCE;
    ++self->lookups_;
    if (instance && instance != binding->trace_instance) return VCLP_DENIED;
    if (!ParameterImage::numeric(x) || !ParameterImage::numeric(y) ||
        (binding->structured_kind == 1 && (y != 0 || std::signbit(y)))) return VCLP_INVALID;
    const ParameterImage image(self->images_[self->active_bank_][static_cast<std::uint16_t>(token)]);
    const auto& h = image.header;
    const auto ix = image.interval(h.x, h.nx, x, h.flags & 1);
    const auto lerp_x = [&](unsigned iy) {
        const auto stride = h.ny ? h.ny : 1;
        return ParameterImage::lerp(image.element(h.values, std::size_t(ix.low) * stride + iy),
                                    image.element(h.values, std::size_t(ix.high) * stride + iy), ix.weight);
    };
    double value;
    const auto iy = h.ny ? image.interval(h.y, h.ny, y, h.flags & 2) : ParameterImage::Interval{};
    if (h.ny) {
        value = ParameterImage::lerp(lerp_x(iy.low), lerp_x(iy.high), iy.weight);
    } else {
        value = lerp_x(0);
    }
    if (!std::isfinite(value)) return VCLP_FAULT;
    *out = value;
    if (instance && !self->traces_.empty()) {
        const auto outside = [&](unsigned offset, unsigned n, double query) {
            return query < image.element(offset, 0) || query > image.element(offset, n - 1);
        };
        std::uint32_t flags = 0;
        if (outside(h.x, h.nx, x)) flags |= (h.flags & 1) ? 4 : 1;
        if (h.ny && outside(h.y, h.ny, y)) flags |= (h.flags & 2) ? 8 : 2;
        self->append_trace(token, {self->active_revision_, x, y, ix.weight, iy.weight, value,
                                   ix.low, ix.high, iy.low, iy.high, flags, instance});
    }
    return VCLP_OK;
}

vclp_status_t HostContext::param_part(vclp_ctx_t* ctx, vclp_handle_t token, std::uint32_t part,
                                    std::uint32_t ix, std::uint32_t iy, void* out,
                                    std::uint32_t length) noexcept {
    auto* self = active(ctx);
    if (!self || !out) return VCLP_INVALID;
    const Binding* binding = nullptr;
    if (auto status = self->structured(token, binding); status != VCLP_OK) return status;
    if (self->parameter_reads_ == self->limits_.parameter_reads) return VCLP_NO_RESOURCE;
    ++self->parameter_reads_;
    const auto& words = self->images_[self->active_bank_][static_cast<std::uint16_t>(token)];
    const ParameterImage image(words);
    const auto& h = image.header;
    if (part == 0 || part == 4) {
        if (part == 4 && !binding->full_copy) return VCLP_DENIED;
        if (ix || iy || length != (part == 0 ? sizeof(h) : h.size)) return VCLP_INVALID;
        if (part == 4) {
            if (length > self->limits_.parameter_copy_bytes - self->copied_bytes_)
                return VCLP_NO_RESOURCE;
            self->copied_bytes_ += length;
        }
        std::memcpy(out, words.data(), length);
    } else {
        const auto stride = h.ny ? h.ny : 1;
        double value;
        if (part == 1 && ix < h.nx && !iy) value = image.element(h.x, ix);
        else if (part == 2 && !ix && iy < h.ny) value = image.element(h.y, iy);
        else if (part == 3 && ix < h.nx && iy < stride)
            value = image.element(h.values, std::size_t(ix) * stride + iy);
        else return VCLP_INVALID;
        if (length != sizeof(value)) return VCLP_INVALID;
        std::memcpy(out, &value, length);
    }
    return VCLP_OK;
}

vclp_status_t HostContext::param_trace(vclp_ctx_t* ctx, vclp_handle_t token, const void* record,
                                     std::uint32_t length) noexcept {
    auto* self = active(ctx);
    if (!self || !record || length != 96 || reinterpret_cast<std::uintptr_t>(record) % 8)
        return VCLP_INVALID;
    const Binding* binding = nullptr;
    if (auto status = self->structured(token, binding); status != VCLP_OK) return status;
    if (self->traces_.empty() || !binding->trace_instance) return VCLP_DENIED;
    LookupTrace trace;
    std::memcpy(&trace, record, sizeof(trace));
    if (trace.revision != self->active_revision_) return VCLP_STALE;
    if (trace.instance != binding->trace_instance) return VCLP_DENIED;
    if (trace.flags & ~31U || !(trace.flags & 16U) ||
        !ParameterImage::numeric(trace.x) || !ParameterImage::numeric(trace.y) ||
        !std::isfinite(trace.result) || !std::isfinite(trace.tx) || !std::isfinite(trace.ty))
        return VCLP_INVALID;
    const ParameterImage image(self->images_[self->active_bank_][static_cast<std::uint16_t>(token)]);
    const auto& h = image.header;
    auto valid_axis = [&](unsigned offset, unsigned n, double query, unsigned lo, unsigned hi,
                          double weight, unsigned axis) {
        const auto flag = (trace.flags >> axis) & 5;
        if (!n) return query == 0 && !std::signbit(query) && !lo && !hi && weight == 0 && !flag;
        const bool extrapolate = h.flags & (1U << axis);
        const auto interval = image.interval(offset, n, query, extrapolate);
        const bool outside = query < image.element(offset, 0) || query > image.element(offset, n - 1);
        if (lo != interval.low || hi != interval.high || flag != (outside ? (extrapolate ? 4U : 1U) : 0U))
            return false;
        if (lo == hi || flag) return weight == interval.weight;
        return weight >= 0 && weight <= 1;
    };
    if (!valid_axis(h.x, h.nx, trace.x, trace.xlo, trace.xhi, trace.tx, 0) ||
        !valid_axis(h.y, h.ny, trace.y, trace.ylo, trace.yhi, trace.ty, 1))
        return VCLP_INVALID;
    return self->append_trace(token, trace) ? VCLP_OK : VCLP_NO_RESOURCE;
}

bool HostContext::append_trace(vclp_handle_t token, const LookupTrace& trace) noexcept {
    const auto ordinal = trace_ordinal_++;
    if (trace_count_ == traces_.size()) {
        ++trace_drops_;
        return false;
    }
    traces_[trace_count_++] = {trace, token, ordinal};
    return true;
}

vclp_status_t HostContext::can_send(vclp_ctx_t* ctx, const void* data, std::uint32_t size) noexcept {
    auto* self = active(ctx);
    if (!self) return VCLP_INVALID;
    if (self->phase_ != Phase::step) return VCLP_DENIED;
    if (!self->tx_) return VCLP_UNSUPPORTED;
    if (self->tx_attempts_ == self->limits_.can_requests) return VCLP_NO_RESOURCE;
    ++self->tx_attempts_;
    return self->tx_->submit(self->generation_, self->time_ns_, data, size);
}

const vclp_api_v1_t HostContext::api_{
    sizeof(api_), 1, 2, read, publish,
    param_read, now,
    can_send,
    [](vclp_ctx_t* ctx, std::uint32_t, const void*, std::uint32_t) -> vclp_status_t {
        return active(ctx) ? VCLP_UNSUPPORTED : VCLP_INVALID;
    },
    param_lookup, param_part, param_trace
};

} // namespace vclp::runtime

extern "C" const vclp_api_v1_t* vclp_get_api_v1(vclp_ctx_t* ctx) {
    return vclp::runtime::HostContext::active(ctx) ? &vclp::runtime::HostContext::api_ : nullptr;
}
