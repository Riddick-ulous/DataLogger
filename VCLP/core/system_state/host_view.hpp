#pragma once

#include "core/lifecycle/host.hpp"

#include <optional>

namespace vclp::system_state {

// Host view over the existing lifecycle owner. Time, Link, Logging and
// Power are separate observations and are not inferred from app state.
enum class Operation { idle, update, recovery };

struct HostView {
    const char* local;
    const char* aggregate;
};

inline HostView observe(std::optional<lifecycle::State> app, lifecycle::State other,
                        Operation operation) noexcept {
    using lifecycle::State;
    const bool running = app == State::running || other == State::running;
    const bool fault = app == State::fault || other == State::fault;
    const char* local = app == State::running ? "RUNNING" : (app == State::fault ? "FAULT" : "READY");
    if (operation == Operation::recovery) local = "RECOVERY";
    if (operation == Operation::update) local = "UPDATE";
    return {local, fault ? (running ? "DEGRADED" : "FAULT") : (running ? "RUNNING" : "READY")};
}

}  // namespace vclp::system_state
