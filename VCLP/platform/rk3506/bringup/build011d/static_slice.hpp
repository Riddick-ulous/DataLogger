#pragma once

#include "core/compat/scalar_bit_cast.hpp"

#include "gain_profile.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/runtime/store_receiver.hpp"

namespace vclp::rk3506 {

// Initial single-dispatch-owner composition. Real Central primitives, no target
// scheduling, IPC, cache or clock implementation hidden in this class.
class StaticGainSlice {
public:
    static constexpr unsigned input_slot = GAIN_INPUT & 0xffffu;
    static constexpr unsigned output_slot = GAIN_OUTPUT & 0xffffu;
    static constexpr unsigned slot_count = sizeof(gain_bindings)/sizeof(gain_bindings[0]);

    explicit StaticGainSlice(runtime::SourceIdentity source, std::uint8_t bus)
        : store_(slot_count), ring_(4, 1),
          route_(store_, 1, GAIN_GENERATION, bus, gain_can_id, false, {}, {gain_signal}),
          receiver_(store_, ring_, 2, GAIN_GENERATION, source), source_(source), bus_(bus) {
        if (!store_.configure(input_slot, 1, 10) || !store_.configure(output_slot, 2, 10))
            throw std::invalid_argument("gain signal configuration");
    }

    vclp_status_t start(const runtime::ParameterRevision& revision, double gain) {
        if (started_) return VCLP_BUSY;
        const runtime::ParameterValue parameter{GAIN_PARAMETER, 10, vclp::compat::scalar_bit_cast<std::uint64_t>(gain)};
        const auto status = loader_.load_initialized({GAIN_GENERATION, GAIN_TAG, 1, 2,
                                                       sizeof(vclp_api_v1_t)},
            vclp_get_app_v1(), gain_bindings, store_, ring_,
            {.inputs=1, .outputs=1, .attempts=1, .lookups=0, .parameter_reads=1}, source_,
            revision, std::span{&parameter, 1});
        if (status != VCLP_OK) return status;
        if (const auto init = loader_.app().init(); init != VCLP_OK) return init;
        const auto result = loader_.app().start();
        started_ = result == VCLP_OK;
        return result;
    }

    can::Result ingest(const can::Frame& frame) noexcept {
        if (!started_ || faulted_) return can::Result::store_rejected;
        // Profile uses a standard eight-byte message, so reject wrong lengths
        // before the scalar decoder (which permits shorter usable fields).
        if (frame.bus == bus_ && frame.id == gain_can_id && !frame.extended && frame.length != 8)
            return can::Result::malformed;
        const auto result = route_.decode(frame);
        if (result == can::Result::decoded) input_pending_ = true;
        return result;
    }

    vclp_status_t dispatch(std::uint64_t time_ns, bool commit_allowed = true) noexcept {
        if (!started_) return VCLP_DENIED;
        if (faulted_) return VCLP_FAULT;
        if (!input_pending_) return VCLP_OK;
        auto status = loader_.app().step(GAIN_TASK, time_ns, commit_allowed);
        if (status != VCLP_OK) {
            if (status != VCLP_TIMEOUT && status != VCLP_NO_RESOURCE) faulted_ = true;
            return status;
        }
        status = receiver_.receive([](std::span<const runtime::Output>) noexcept {});
        // An app can deliberately publish nothing for stale/unavailable input.
        if (status == VCLP_OK || status == VCLP_NOT_FOUND) input_pending_ = false;
        else faulted_ = true;
        return status == VCLP_NOT_FOUND ? VCLP_OK : status;
    }

    vclp_status_t change_gain(const runtime::ParameterRevision& expected,
                             const runtime::ParameterRevision& revision, double gain) noexcept {
        if (!started_) return VCLP_DENIED;
        if (faulted_) return VCLP_FAULT;
        const runtime::ParameterValue value{GAIN_PARAMETER, 10, vclp::compat::scalar_bit_cast<std::uint64_t>(gain)};
        auto status = loader_.prepare_parameters(expected, revision, std::span{&value, 1});
        return status == VCLP_OK ? loader_.activate_parameters() : status;
    }

    bool read_output(signal_store::Value& output) const noexcept { return store_.read(output_slot, output); }
    vclp_status_t stop() noexcept {
        if (!started_) return VCLP_DENIED;
        started_ = false;
        auto status = loader_.app().stop();
        if (status != VCLP_OK) return status;
        status = loader_.app().shutdown();
        return status == VCLP_OK ? loader_.unload() : status;
    }

private:
    signal_store::Store store_;
    runtime::BatchRing ring_;
    can::RxRoute route_;
    runtime::StaticLoader loader_;
    runtime::StoreReceiver receiver_;
    runtime::SourceIdentity source_;
    std::uint8_t bus_;
    bool started_ = false, input_pending_ = false, faulted_ = false;
};

} // namespace vclp::rk3506
