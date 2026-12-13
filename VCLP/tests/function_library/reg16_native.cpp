#include "core/runtime/store_receiver.hpp"
#include "services/capture/committed.hpp"
#include <bit>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>

using namespace vclp::runtime;
using vclp::signal_store::Store;
using vclp::signal_store::Value;
#define require(ok) do { if (!(ok)) { std::cerr << "check failed at line " << __LINE__ << "\n"; std::abort(); } } while (false)
static constexpr uint32_t generation = 3;
static constexpr SourceIdentity source{{16}, 9, 1, 0, 9};
static constexpr ParameterRevision old_revision{1}, new_revision{2};
static std::vector<Binding> bindings() {
    return {{0x30000,10,true,false}, {0x30001,10,true,false}, {0x30002,5,true,false},
            {0x30003,10,false,true,true,true}, {0x30004,10,false,true}, {0x30005,5,false,true},
            {0x30006,10,false,false,false,false,true}, {0x30007,10,false,false,false,false,true}};
}
static void prepare(HostContext& context, const ParameterRevision& base,
                    const ParameterRevision& target, double gain, double offset) {
    const ParameterValue params[]{{0x30006,10,std::bit_cast<uint64_t>(gain)},
                                  {0x30007,10,std::bit_cast<uint64_t>(offset)}};
    require(context.prepare_parameters(base, target, params) == VCLP_OK);
}
static void bytes(std::span<const uint8_t> v) {
    for (auto x : v) std::cout << std::hex << std::setfill('0') << std::setw(2) << unsigned(x);
    std::cout << std::dec;
}
static void emit(std::span<const Output> rows, const CommitIdentity& id) {
    for (const auto& row : rows) {
        const auto& v = row.value;
        bytes(id.source.boot);
        std::cout << ',' << unsigned(id.source.node) << ',' << unsigned(id.source.core) << ','
                  << id.source.task << ',' << id.source.time_domain << ',' << id.release_sequence << ','
                  << id.commit_sequence << ',' << id.dispatch_ns << ',' << id.generation << ','
                  << id.capture_dropped_before << ',' << row.slot << ',' << v.bits << ',' << v.source_ns << ','
                  << v.source_seq << ',' << v.epoch << ',' << unsigned(v.quality) << ',' << unsigned(v.type) << ';';
        require(id.parameter_revision.has_value());
        bytes(*id.parameter_revision);
        std::cout << '\n';
    }
}
int main() {
    Store store(8);
    for (unsigned i = 0; i < 6; ++i) require(store.configure(i, i < 3 ? 1 : 2, i == 2 || i == 5 ? 5 : 10));
    BatchRing ring(2, 3);
    StoreReceiver receiver(store, ring, 2, generation, source);
    vclp::capture::CommittedQueue capture(1, 3);
    HostContext context(generation, bindings(), store, ring, {.inputs=3,.outputs=3,.attempts=3}, source);
    prepare(context, {}, old_revision, 2., 1.);
    require(context.activate_parameters() == VCLP_OK);
    vclp::lifecycle::HostApp app(vclp_get_app_v1(), context.opaque(), HostContext::lifecycle_hook);
    require(app.init() == VCLP_OK && app.start() == VCLP_OK);
    const auto consume = [&](auto rows, const auto& id) noexcept { capture.submit(rows, id); };
    require(app.step(9, 1) == VCLP_OK && receiver.receive_commit(consume) == VCLP_NOT_FOUND);
    unsigned seq=0;
    uint64_t now=10;
    auto ingress = [&](double primary, uint8_t pq, double secondary, uint8_t sq, uint32_t epoch) {
        ++seq; now += 10;
        const Value p{std::bit_cast<uint64_t>(primary), now-2, now-1, seq, epoch, generation, pq, 10};
        const Value s{std::bit_cast<uint64_t>(secondary), now-1, now, seq, epoch, generation, sq, 10};
        const Value c{epoch, now, now, seq, epoch, generation, 1, 5};
        require(store.publish(0,1,p) && store.publish(1,1,s) && store.publish(2,1,c));
        return p;
    };
    unsigned recorded=0;
    auto frame = [&](double primary, uint8_t pq, double secondary, uint8_t sq, uint32_t epoch,
                     unsigned selected, double corrected, const ParameterRevision& rev, bool drain=true) {
        const auto original=ingress(primary,pq,secondary,sq,epoch);
        require(app.step(9, now) == VCLP_OK);
        require(receiver.receive_commit(consume) == VCLP_OK);
        Value read{}; require(store.read(0,read) && read.bits == original.bits && read.quality == pq && read.source_ns == original.source_ns);
        if (!drain) return;
        require(capture.receive([&](auto rows,const auto& id) {
            require(id.parameter_revision == rev && id.dispatch_ns == now && id.generation == generation && id.source == source);
            require(id.release_sequence == seq + 1 && id.commit_sequence == seq && id.capture_dropped_before == (seq == 13 ? 1u : 0u));
            require(rows.size() == (selected ? 3u : 1u) && rows[0].slot == 3 && rows[0].value.bits == original.bits && rows[0].value.quality == pq && rows[0].value.source_ns == original.source_ns && rows[0].value.source_seq == seq);
            if (selected) {
                require(rows[1].slot == 4 && rows[2].slot == 5 && rows[2].value.bits == selected);
                require(std::bit_cast<double>(rows[1].value.bits) == corrected && rows[1].value.quality == (selected == 2 ? 65 : 1));
                require(rows[1].value.source_ns == now-(selected==1 ? 2 : 1) && rows[1].value.source_seq == seq && rows[1].value.epoch == epoch);
            }
            emit(rows,id); ++recorded;
        }));
    };
    frame(2.,1,3.,1,1,1,5.,old_revision);
    prepare(context, old_revision, new_revision, 3., -2.);
    frame(2.,1,3.,1,1,1,5.,old_revision); // prepared, not active
    require(context.activate_parameters() == VCLP_OK);
    frame(2.,1,3.,1,1,1,4.,new_revision);
    frame(2.,3,3.,1,1,2,7.,new_revision); // stale primary -> real secondary
    frame(2.,1,3.,1,1,2,7.,new_revision); // first recovery sample
    frame(2.,1,3.,1,1,1,4.,new_revision); // second recovery sample
    frame(std::numeric_limits<double>::quiet_NaN(),1,3.,3,1,0,0.,new_revision); // raw only
    frame(2.,5,3.,3,1,0,0.,new_revision); // GAP, both unusable
    frame(2.,17,3.,1,2,2,7.,new_revision); // epoch + source reset
    require(app.stop() == VCLP_OK && app.start() == VCLP_OK); // reset history
    frame(0.,1,3.,1,2,1,-2.,new_revision); // legitimate zero after reset
    // Overflow of the actual capture queue: reject one whole batch, preserve
    // commit continuity and count the gap in the next captured batch.
    frame(1.,1,3.,1,2,1,1.,new_revision,false);
    frame(2.,1,3.,1,2,1,4.,new_revision,false);
    require(capture.rejected() == 1);
    require(capture.receive([&](auto rows,const auto& id){require(id.capture_dropped_before==0);emit(rows,id);++recorded;}));
    frame(3.,1,3.,1,2,1,7.,new_revision);
    require(capture.rejected()==1 && capture.terminal_loss_after_drain()==0 && recorded==12);
    require(app.stop()==VCLP_OK && app.shutdown()==VCLP_OK && app.unload()==VCLP_OK);
    // Deliberately under-admitted publish attempts: no partial native batch.
    BatchRing limited_ring(2,3);
    HostContext limited(generation,bindings(),store,limited_ring,{.inputs=3,.outputs=3,.attempts=1},source);
    prepare(limited, {}, old_revision, 2., 1.); require(limited.activate_parameters()==VCLP_OK);
    vclp::lifecycle::HostApp second(vclp_get_app_v1(), limited.opaque(), HostContext::lifecycle_hook);
    require(second.init()==VCLP_OK && second.start()==VCLP_OK);
    ingress(5.,1,3.,1,2);
    Value before{}; require(store.read(4,before));
    require(second.step(9,now)==VCLP_NO_RESOURCE);
    Value after{}; require(store.read(4,after) && before.bits==after.bits && before.source_seq==after.source_seq);
    require(!limited_ring.consume([](auto){std::abort();}));
    require(second.stop()==VCLP_OK && second.shutdown()==VCLP_OK && second.unload()==VCLP_OK);
    std::cerr << "REG16 native prefix PASS: 12 recorded commits, 1 capture drop, atomic rejected publish\n";
}
