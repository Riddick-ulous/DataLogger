#include "services/capture/host_profile_b.hpp"

#include <array>
#include <cstdint>
#include <limits>

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    using namespace vclp::runtime;
    using Capture = vclp::capture::HostProfileB;
    SourceIdentity source{};
    source.time_domain = 1;
    source.node = 1;
    source.core = 0;
    source.task = 32;
    source.boot[0] = 0x55;
    const Capture::SourceContext context{1, source, 1};
    const auto change = Capture::SamplingMode::change;
    const auto delta = Capture::SamplingMode::delta;
    const std::array<Capture::Binding, 2> changes{{
        {0, 5, 1, change, 1}, {1, 5, 1, change, 1}}};
    const std::array<Capture::Binding, 2> deltas{{
        {2, 7, 1, delta, 1, 5, 1}, {3, 8, 1, delta, 1, 5, 1}}};
    Capture change_capture;
    Capture delta_capture;
    if (!change_capture.start(argv[1], 0, std::span(&context, 1), changes, 4096, false, 4) ||
        !delta_capture.start(argv[2], 0, std::span(&context, 1), deltas, 4096, false, 4)) return 3;

    const auto publish = [&](std::uint64_t commit, std::uint32_t first, std::uint32_t second,
                             std::uint64_t unsigned_value, std::int64_t signed_value) {
        std::array<Output, 4> outputs{};
        const std::array<std::uint16_t, 4> slots{0, 1, 2, 3};
        const std::array<std::uint8_t, 4> types{5, 5, 7, 8};
        const std::array<std::uint64_t, 4> bits{first, second, unsigned_value,
                                                std::bit_cast<std::uint64_t>(signed_value)};
        for (std::size_t index = 0; index < outputs.size(); ++index) {
            outputs[index].slot = slots[index];
            outputs[index].value.type = types[index];
            outputs[index].value.quality = 1;
            outputs[index].value.generation = 1;
            outputs[index].value.source_ns = commit * 10;
            outputs[index].value.source_seq = commit;
            outputs[index].value.bits = bits[index];
        }
        if (commit == 3) outputs[1].value.quality = 2;
        CommitIdentity identity{};
        identity.source = source;
        identity.commit_sequence = commit;
        identity.release_sequence = commit;
        identity.dispatch_ns = commit * 10;
        identity.generation = 1;
        change_capture.observe(outputs, identity);
        delta_capture.observe(outputs, identity);
    };

    publish(1, 7, 7, UINT64_MAX - 2, std::numeric_limits<std::int64_t>::max() - 2);
    publish(2, 8, 7, 0, std::numeric_limits<std::int64_t>::max() - 1);
    publish(3, 8, 7, 0, std::numeric_limits<std::int64_t>::min());
    change_capture.stop();
    delta_capture.stop();
    return change_capture.accepted == 3 && !change_capture.lost && !change_capture.event_suppressed() &&
           delta_capture.accepted == 3 && !delta_capture.lost ? 0 : 4;
}
