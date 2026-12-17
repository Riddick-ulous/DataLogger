#include "core/compat/scalar_bit_cast.hpp"
#include "static_slice.hpp"

// Force the complete application owner instantiation into an ARM relocatable
// object. The platform owns initialization/dispatch and supplies real frames.
// This function is not yet called from RT-Thread or the network management loop.
extern "C" int vclp_011d_static_selfcheck() {
    using namespace vclp;
    runtime::SourceIdentity source{};
    source.boot[0] = 1;
    source.core = 1;
    source.task = GAIN_TASK;
    rk3506::StaticGainSlice slice(source, 0);
    runtime::ParameterRevision r1{}, r2{};
    r1[0]=1; r2[0]=2;
    signal_store::Value output;
    if (slice.dispatch(0) != VCLP_DENIED || slice.start(r1, 2.0) != VCLP_OK) return 1;
    if (slice.dispatch(1) != VCLP_OK || slice.read_output(output)) return 2;
    can::Frame frame{};
    frame.id = gain_can_id; frame.sequence=1; frame.epoch=1; frame.length=8;
    frame.source_ns=10; frame.rx_ns=11; frame.quality=signal_store::kQualityValid;
    frame.payload[0] = 40; // DBC => 11, gain => 22
    auto other=frame; other.id++;
    if (slice.ingest(other) != can::Result::unmatched) return 3;
    auto short_frame=frame; short_frame.length=1;
    if (slice.ingest(short_frame) != can::Result::malformed) return 4;
    if (slice.ingest(frame) != can::Result::decoded || slice.dispatch(12,false) != VCLP_TIMEOUT ||
        slice.read_output(output)) return 5;
    if (slice.dispatch(13) != VCLP_OK || !slice.read_output(output) ||
        vclp::compat::scalar_bit_cast<double>(output.bits) != 22.0 || output.source_seq != 1 ||
        output.source_ns != 10 || output.generation != GAIN_GENERATION) return 6;
    if (slice.dispatch(14) != VCLP_OK || !slice.read_output(output) || output.source_seq != 1) return 10;
    if (slice.change_gain({}, r2, 3.0) != VCLP_STALE ||
        slice.change_gain(r1, r2, 3.0) != VCLP_OK) return 7;
    frame.sequence=2; frame.source_ns=20; frame.rx_ns=21;
    if (slice.ingest(frame) != can::Result::decoded || slice.dispatch(22) != VCLP_OK ||
        !slice.read_output(output) || vclp::compat::scalar_bit_cast<double>(output.bits) != 33.0 ||
        output.source_seq != 2 || output.source_ns != 20) return 8;
    if (slice.ingest(frame) != can::Result::store_rejected || slice.stop() != VCLP_OK ||
        slice.dispatch(23) != VCLP_DENIED) return 9;
    return 0;
}
