#pragma once

#include "core/lifecycle/host.hpp"
#include "core/runtime/host.hpp"

#include <bitset>
#include <memory>

namespace vclp::runtime {

struct StaticManifest {
    std::uint32_t generation;
    std::uint16_t tag;
    std::uint16_t major = 1, min_minor = 1;
    std::uint32_t min_size = offsetof(vclp_api_v1_t, param_lookup);
};

// Static host loader. Lifecycle operations are serialized by its owner.
// A closed deployment's tag stays retired until the loader is destroyed.
class StaticLoader {
public:
    bool load(StaticManifest manifest, const vclp_app_desc_v1_t* descriptor,
              std::span<const Binding> bindings, const signal_store::Store& store,
              BatchRing& ring, TaskLimits limits, SourceIdentity source) {
        if (app_ || retired_.test(manifest.tag) ||
            (last_generation_ && manifest.generation <= *last_generation_) ||
            manifest.major != 1 || manifest.min_minor > 2 ||
            manifest.min_size < offsetof(vclp_api_v1_t, read) ||
            manifest.min_size > sizeof(vclp_api_v1_t) ||
            (manifest.min_size - offsetof(vclp_api_v1_t, read)) % sizeof(vclp_hook_t) ||
            (manifest.min_minor < 2 && manifest.min_size > offsetof(vclp_api_v1_t, param_lookup)) ||
            vclp::check_descriptor(descriptor) != VCLP_OK)
            return false;
        for (const auto& entry : bindings)
            if (entry.type && entry.token >> 16 != manifest.tag) return false;

        std::unique_ptr<HostContext> context;
        try {
            context = std::make_unique<HostContext>(manifest.generation,
                std::vector<Binding>(bindings.begin(), bindings.end()), store, ring, limits, source);
        } catch (const std::invalid_argument&) {
            return false;
        }
        auto app = std::make_unique<lifecycle::HostApp>(descriptor, context->opaque(),
                                                        HostContext::lifecycle_hook);
        if (app->validate() != VCLP_OK) return false;
        context_ = std::move(context);
        app_ = std::move(app);
        last_generation_ = manifest.generation;
        retired_.set(manifest.tag);
        return true;
    }

    // Prepare the local bank before init/start. A failed candidate never owns
    // an active hook and does not consume the deployment generation.
    vclp_status_t load_initialized(StaticManifest manifest, const vclp_app_desc_v1_t* descriptor,
                                  std::span<const Binding> bindings, const signal_store::Store& store,
                                  BatchRing& ring, TaskLimits limits, SourceIdentity source,
                                  const ParameterRevision& revision,
                                  std::span<const ParameterValue> parameters) {
        const auto previous = last_generation_;
        if (!load(manifest, descriptor, bindings, store, ring, limits, source))
            return VCLP_INCOMPAT;
        auto status = prepare_parameters({}, revision, parameters);
        if (status == VCLP_OK) status = activate_parameters();
        if (status != VCLP_OK) {
            app_.reset();
            context_.reset();
            last_generation_ = previous;
            retired_.reset(manifest.tag);
        }
        return status;
    }

    vclp_status_t prepare_parameters(const ParameterRevision& expected,
                                      const ParameterRevision& revision,
                                      std::span<const ParameterValue> values) noexcept {
        return context_ ? context_->prepare_parameters(expected, revision, values) : VCLP_NOT_FOUND;
    }
    std::optional<signal_store::Value> captured_input(std::uint16_t slot) const noexcept {
        return context_ ? context_->captured_input(slot) : std::nullopt;
    }
    bool attach_can(can::TxPort& port) noexcept {
        return app_ && app_->state() == lifecycle::State::loaded && context_->attach_can(port);
    }
    bool select_input(std::uint16_t slot, const std::optional<signal_store::Replacement>& replacement) noexcept {
        return context_ && context_->select_input(slot, replacement);
    }
    std::optional<signal_store::EffectiveView> captured_input_view(std::uint16_t slot) const noexcept {
        return context_ ? context_->captured_input_view(slot) : std::nullopt;
    }
    bool bind_input_generation(std::uint16_t slot, std::uint32_t generation) noexcept {
        return context_ && context_->bind_input_generation(slot, generation);
    }
    bool set_input_freshness(std::uint16_t slot, scheduler::InputFreshness policy) noexcept {
        return context_ && context_->set_input_freshness(slot, policy);
    }

    vclp_status_t activate_parameters() noexcept {
        return context_ ? context_->activate_parameters() : VCLP_NOT_FOUND;
    }

    vclp_status_t abort_parameters() noexcept {
        return context_ ? context_->abort_parameters() : VCLP_NOT_FOUND;
    }

    std::optional<ParameterRevision> parameter_revision() const noexcept {
        if (!context_) return std::nullopt;
        return context_->parameter_revision();
    }

    std::span<const LookupObservation> lookup_observations() const noexcept {
        return context_ ? context_->lookup_observations() : std::span<const LookupObservation>{};
    }
    std::size_t trace_drops() const noexcept { return context_ ? context_->trace_drops() : 0; }

    lifecycle::HostApp& app() noexcept { return *app_; }

    vclp_status_t dispatch_shared(StaticLoader& owner, std::uint32_t task, std::uint64_t time,
                                  bool commit_allowed) noexcept {
        if (!app_ || !owner.app_ || !app_->shares_descriptor(*owner.app_) ||
            last_generation_ != owner.last_generation_)
            return VCLP_INCOMPAT;
        return owner.app_->step_in_context(task, context_->opaque(), time, commit_allowed);
    }

    // The control owner supplies an independently admitted candidate and
    // calls at a quiescent dispatch boundary with the old ring drained.
    // Once hooks begin, a failure is reported for deployment reconciliation.
    vclp_status_t replace_at_boundary(StaticLoader& candidate) noexcept {
        return transition_at_boundary(candidate, false);
    }

    vclp_status_t recover_failed_start_at_boundary(StaticLoader& candidate) noexcept {
        return transition_at_boundary(candidate, true);
    }

private:
    vclp_status_t transition_at_boundary(StaticLoader& candidate, bool recovery) noexcept {
        if (!app_ || !candidate.app_ || !candidate.last_generation_ ||
            app_->state() != (recovery ? lifecycle::State::fault : lifecycle::State::running) ||
            candidate.app_->state() != lifecycle::State::loaded ||
            *candidate.last_generation_ <= *last_generation_ ||
            (retired_ & candidate.retired_).any())
            return VCLP_INCOMPAT;

        if (!recovery) {
            if (auto status = app_->stop(); status != VCLP_OK) return status;
        }
        const auto shutdown = recovery ? app_->shutdown_after_failed_start() : app_->shutdown();
        if (shutdown != VCLP_OK) return shutdown;
        if (auto status = unload(); status != VCLP_OK) return status;
        context_ = std::move(candidate.context_);
        app_ = std::move(candidate.app_);
        last_generation_ = candidate.last_generation_;
        retired_ |= candidate.retired_;
        if (auto status = app_->init(); status != VCLP_OK) return status;
        return app_->start();
    }

public:
    vclp_status_t unload() noexcept {
        if (!app_) return VCLP_NOT_FOUND;
        const auto status = app_->unload();
        if (status == VCLP_OK) {
            context_->retire_can();
            app_.reset();
            context_.reset();
        }
        return status;
    }

private:
    std::bitset<65536> retired_;
    std::optional<std::uint32_t> last_generation_;
    std::unique_ptr<HostContext> context_;
    std::unique_ptr<lifecycle::HostApp> app_;
};

} // namespace vclp::runtime
