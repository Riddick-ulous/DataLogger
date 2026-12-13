// Test-only synchronous control adapter for the existing native REG-16 app.
#include "core/runtime/store_receiver.hpp"
#include "services/capture/committed.hpp"
#include <charconv>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>

using namespace vclp::runtime;
using vclp::signal_store::Store;
using vclp::signal_store::Value;
#define require(ok) do { if (!(ok)) { std::cerr << "check failed at line " << __LINE__ << '\n'; std::abort(); } } while (false)
static constexpr uint32_t generation = 3;
static constexpr SourceIdentity source{{16}, 9, 1, 0, 9};
static std::vector<Binding> bindings() {
    return {{0x30000,10,true,false}, {0x30001,10,true,false}, {0x30002,5,true,false},
            {0x30003,10,false,true,true,true}, {0x30004,10,false,true}, {0x30005,5,false,true},
            {0x30006,10,false,false,false,false,true}, {0x30007,10,false,false,false,false,true}};
}
static bool digest(const std::string& text, ParameterRevision& result) {
    if (text.size() != 64) return false;
    for (size_t i = 0; i < result.size(); ++i) {
        unsigned value = 0;
        auto first = text.data() + 2*i;
        auto [end, error] = std::from_chars(first, first+2, value, 16);
        if (error != std::errc{} || end != first+2 || value > 255) return false;
        result[i] = static_cast<uint8_t>(value);
    }
    return true;
}
static void bytes(std::span<const uint8_t> v) {
    for (auto x : v) std::cout << std::hex << std::setfill('0') << std::setw(2) << unsigned(x);
    std::cout << std::dec;
}
static void emit(std::span<const Output> rows, const CommitIdentity& id) {
    for (const auto& row : rows) {
        const auto& v = row.value;
        std::cout << "data "; bytes(id.source.boot);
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
    vclp::capture::CommittedQueue capture(2, 3);
    HostContext context(generation, bindings(), store, ring, {.inputs=3,.outputs=3,.attempts=3}, source);
    vclp::lifecycle::HostApp app(vclp_get_app_v1(), context.opaque(), HostContext::lifecycle_hook);
    require(app.init() == VCLP_OK && app.start() == VCLP_OK);
    unsigned seq = 0;
    uint64_t previous_time = 1;
    bool closed = false;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream in(line);
        std::string command, extra;
        require(bool(in >> command));
        if (command == "prepare") {
            std::string base, target;
            uint64_t gain, offset;
            ParameterRevision b{}, t{};
            require(bool(in >> base >> target >> gain >> offset) && !(in >> extra));
            require(digest(base,b) && digest(target,t));
            const ParameterValue params[]{{0x30006,10,gain}, {0x30007,10,offset}};
            std::cout << "cal " << context.prepare_parameters(b,t,params) << '\n';
        } else if (command == "activate") {
            require(!(in >> extra));
            std::cout << "cal " << context.activate_parameters() << '\n';
        } else if (command == "abort") {
            require(!(in >> extra));
            std::cout << "cal " << context.abort_parameters() << '\n';
        } else if (command == "revision") {
            require(!(in >> extra));
            std::cout << "revision "; bytes(context.parameter_revision()); std::cout << '\n';
        } else if (command == "step") {
            uint64_t now, pbits, sbits;
            unsigned pq, sq, epoch;
            require(bool(in >> now >> pbits >> pq >> sbits >> sq >> epoch) && !(in >> extra));
            require(now > previous_time && now >= 2 && pq <= 127 && sq <= 127 && seq < UINT32_MAX);
            previous_time = now;
            ++seq;
            const Value p{pbits, now-2, now-1, seq, epoch, generation, static_cast<uint8_t>(pq), 10};
            const Value s{sbits, now-1, now, seq, epoch, generation, static_cast<uint8_t>(sq), 10};
            const Value c{epoch, now, now, seq, epoch, generation, 1, 5};
            require(store.publish(0,1,p) && store.publish(1,1,s) && store.publish(2,1,c));
            require(app.step(9, now) == VCLP_OK);
            require(receiver.receive_commit([&](auto rows,const auto& id) noexcept { capture.submit(rows,id); }) == VCLP_OK);
            Value read{};
            require(store.read(0,read) && read.bits == pbits && read.source_ns == p.source_ns && read.quality == pq && read.source_seq == seq);
            require(store.read(1,read) && read.bits == sbits && read.source_ns == s.source_ns && read.quality == sq && read.source_seq == seq);
            require(capture.receive([&](auto rows,const auto& id) { emit(rows,id); }));
            require(capture.rejected() == 0);
            std::cout << "drained\n";
        } else if (command == "reset") {
            require(!(in >> extra));
            require(app.stop() == VCLP_OK && app.start() == VCLP_OK);
            std::cout << "reset 0\n";
        } else if (command == "close") {
            require(!(in >> extra));
            require(app.stop() == VCLP_OK && app.shutdown() == VCLP_OK && app.unload() == VCLP_OK);
            closed = true;
            std::cout << "terminal 0\n" << std::flush;
            break;
        } else {
            require(false);
        }
        std::cout << std::flush;
    }
    return closed ? 0 : 1;
}
