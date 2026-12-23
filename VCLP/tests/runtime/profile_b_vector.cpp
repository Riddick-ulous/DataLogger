#include "services/capture/host_profile_b.hpp"

#include <array>
#include <cstdint>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    using namespace vclp::runtime;
    vclp::capture::HostProfileB capture;
    SourceIdentity source{};
    source.time_domain = 7;
    source.node = 2;
    source.core = 3;
    source.task = 41;
    for (std::size_t index = 0; index < source.boot.size(); ++index)
        source.boot[index] = static_cast<std::uint8_t>(index);
    const vclp::capture::HostProfileB::SourceContext context{17, source, 4};
    std::array<vclp::capture::HostProfileB::Binding, 12> selection{};
    for (std::size_t index = 0; index < selection.size(); ++index)
        selection[index] = {static_cast<std::uint16_t>(index), static_cast<std::uint8_t>(index + 1), 17};
    if (!capture.start(argv[1], 100, std::span(&context, 1), selection, 4096, false, 2)) return 3;
    ParameterRevision revision{};
    for (std::size_t index = 0; index < revision.size(); ++index)
        revision[index] = static_cast<std::uint8_t>(0x80 + index);
    if (!capture.revision(revision)) return 4;
    std::array<Output, 12> values{};
    for (std::size_t index = 0; index < values.size(); ++index) {
        auto& value = values[index];
        value.slot = static_cast<std::uint16_t>(index);
        value.value.type = static_cast<std::uint8_t>(index + 1);
        value.value.quality = static_cast<std::uint8_t>(index % 2);
        value.value.generation = 4;
        value.value.source_ns = 0x0102030405060708ULL + index;
        value.value.source_seq = 0x11223344U + index;
        value.value.bits = 0x8877665544332211ULL + index;
    }
    CommitIdentity identity{};
    identity.source = source;
    identity.release_sequence = 0x2122232425262728ULL;
    identity.commit_sequence = 0x3132333435363738ULL;
    identity.dispatch_ns = 900;
    identity.generation = 4;
    identity.parameter_revision = revision;
    capture.observe(values, identity);
    if (capture.sample(1000) != vclp::capture::HostProfileB::SampleResult::accepted) return 5;
    capture.stop();
    return capture.accepted == 1 && capture.lost == 0 ? 0 : 6;
}
