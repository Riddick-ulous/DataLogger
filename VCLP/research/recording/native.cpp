#include <mdf/canmessage.h>
#include <mdf/ievent.h>
#include <mdf/ifilehistory.h>
#include <mdf/iheader.h>
#include <mdf/ichannel.h>
#include <mdf/ichannelgroup.h>
#include <mdf/idatagroup.h>
#include <mdf/mdffactory.h>
#include <mdf/mdfwriter.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <thread>
#include <unistd.h>
#include <fcntl.h>

using namespace mdf;
using Clock = std::chrono::steady_clock;
using Bytes = std::vector<std::uint8_t>;

static std::atomic<std::uint64_t> allocations{}, allocation_bytes{};
static thread_local std::uint64_t thread_allocations = 0;
void* operator new(std::size_t n) {
    if (void* p = std::malloc(n ? n : 1)) {
        ++thread_allocations;
        allocations.fetch_add(1, std::memory_order_relaxed);
        allocation_bytes.fetch_add(n, std::memory_order_relaxed);
        return p;
    }
    throw std::bad_alloc();
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }

static double elapsed(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

static std::uint64_t random_word(std::uint64_t x) {
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

template<class T> void put(std::uint8_t*& out, T value) {
    std::memcpy(out, &value, sizeof(value));
    out += sizeof(value);
}
template<class T> T get(const std::uint8_t*& in) {
    T value;
    std::memcpy(&value, in, sizeof(value));
    in += sizeof(value);
    return value;
}

struct Channel {
    IChannel* value;
    IChannel* quality;
    IChannel* local;
    unsigned width;
};
struct Group {
    IChannelGroup* group;
    std::vector<Channel> channels;
    std::vector<IChannel*> context;
    unsigned size = 52; // offset of value payload without the MDF master
};
struct Block {
    Bytes storage;
    std::size_t bytes{};
    std::uint64_t sequence{};
};
struct Counters {
    std::uint64_t written{}, offered{}, dropped{}, blocks{}, peak{};
    double pack_s{}, setter_s{};
    std::atomic<bool> failed{false};
};

static IChannel* channel(IChannelGroup* group, const std::string& name, unsigned width,
                          ChannelDataType type = ChannelDataType::UnsignedIntegerLe) {
    auto* entry = group->CreateChannel();
    if (!entry) throw std::runtime_error("MDF channel allocation");
    entry->Name(name);
    entry->Type(ChannelType::FixedLength);
    entry->DataType(type);
    entry->DataBytes(width);
    return entry;
}

static void pack(const Group& group, std::uint8_t* out, unsigned first,
                 std::uint64_t tick, std::uint64_t ns) {
    put(out, ns);          // capture
    put(out, ns);          // dispatch
    put(out, ns);          // common source time
    put(out, tick + 1);    // commit
    put(out, tick + 1);    // release
    put(out, static_cast<std::uint32_t>(tick + 1));
    put(out, std::uint32_t{0}); // capture gap field
    put(out, std::uint32_t{0}); // no dataset association by declaration
    for (unsigned i = 0; i < group.channels.size(); ++i) {
        const auto bits = random_word((tick << 32) | (first + i));
        switch (group.channels[i].width) {
        case 1: put(out, static_cast<std::uint8_t>(bits)); break;
        case 2: put(out, static_cast<std::uint16_t>(bits)); break;
        case 4: put(out, static_cast<float>(bits >> 40) / 256.f); break;
        case 8: put(out, static_cast<double>(bits >> 12) / 256.); break;
        }
        put(out, std::uint8_t((bits & 7) == 0 ? 9 : 1));
        put(out, std::uint8_t((bits >> 8) & 1));
    }
}

static void write_record(MdfWriter& writer, const Group& group, const std::uint8_t* input,
                         std::uint64_t start) {
    const auto* cursor = input;
    for (unsigned i = 0; i < 5; ++i) group.context[i]->SetChannelValue(get<std::uint64_t>(cursor));
    for (unsigned i = 5; i < 8; ++i) group.context[i]->SetChannelValue(get<std::uint32_t>(cursor));
    for (const auto& ch : group.channels) {
        switch (ch.width) {
        case 1: ch.value->SetChannelValue(get<std::uint8_t>(cursor)); break;
        case 2: ch.value->SetChannelValue(get<std::uint16_t>(cursor)); break;
        case 4: ch.value->SetChannelValue(get<float>(cursor)); break;
        case 8: ch.value->SetChannelValue(get<double>(cursor)); break;
        }
        ch.quality->SetChannelValue(get<std::uint8_t>(cursor));
        ch.local->SetChannelValue(get<std::uint8_t>(cursor));
    }
    writer.SaveSample(*group.group, start + get<std::uint64_t>(input));
}

static int can_probe(const char* filename, bool edge_vectors = false) {
    auto writer = MdfFactory::CreateMdfWriter(MdfWriterType::MdfBusLogger);
    if (!writer || !writer->Init(filename)) throw std::runtime_error("CAN MDF init");
    auto* history = writer->Header()->CreateFileHistory();
    history->Description("VCLP MLSD interoperability probe");
    history->ToolName("VCLP recording research");
    history->ToolVersion("0.1");
    history->ToolVendor("VCLP");
    writer->BusType(MdfBusType::CAN);
    writer->StorageType(MdfStorageType::MlsdStorage);
    writer->MaxLength(64);
    if (!writer->CreateBusLogConfiguration()) throw std::runtime_error("CAN MDF configuration");
    auto* group = writer->Header()->LastDataGroup()->GetChannelGroup("CAN_DataFrame");
    auto* event = writer->Header()->CreateEvent();
    event->Name("ResearchCalibrationMarker");
    event->Type(EventType::Marker);
    event->SyncValue(1000000);
    event->SyncFactor(1e-9);
    if (!group || !writer->InitMeasurement()) throw std::runtime_error("CAN MDF measurement");
    constexpr std::uint64_t time = 1700000000000000000ULL;
    writer->StartMeasurement(time);
    for (unsigned bus = 1; bus <= 4; ++bus) {
        CanMessage msg;
        msg.MessageId(0x120 + bus);
        msg.BusChannel(bus);
        msg.Edl(bus > 2);
        msg.Brs(bus > 2);
        if (edge_vectors) {
            msg.ExtendedId(bus == 4);
            msg.Dir(bus % 2 == 0);
            msg.Esi(bus == 4);
            std::vector<uint8_t> payload(bus == 1 ? 0 : bus == 2 ? 8 : 64);
            for (std::size_t i = 0; i < payload.size(); ++i)
                payload[i] = static_cast<uint8_t>(bus * 47 + i * 19);
            msg.DataBytes(payload);
        } else {
            msg.DataBytes(std::vector<uint8_t>(bus > 2 ? 64 : 8, static_cast<uint8_t>(bus)));
        }
        writer->SaveCanMessage(*group, time + bus * 1000000, msg);
    }
    writer->StopMeasurement(time + 5000000);
    if (!writer->FinalizeMeasurement()) throw std::runtime_error("CAN MDF finalization");
    return 0;
}

int main(int argc, char** argv) try {
    if (argc == 3 && std::string(argv[1]) == "--can") return can_probe(argv[2]);
    if (argc == 3 && std::string(argv[1]) == "--can-edge") return can_probe(argv[2], true);
    if (argc != 11) throw std::runtime_error(
        "file channels group_width rows hz scalar_bytes(0=mixed) block_kib pool_mib stall_ms fail_after_blocks");
    const char* filename = argv[1];
    const unsigned channels = std::stoul(argv[2]), width = std::stoul(argv[3]), rows = std::stoul(argv[4]);
    const unsigned hz = std::stoul(argv[5]), scalar = std::stoul(argv[6]);
    const unsigned kib = std::stoul(argv[7]), mib = std::stoul(argv[8]);
    const unsigned stall = std::stoul(argv[9]), fail_after = std::stoul(argv[10]);
    if (!channels || channels > 32768 || !width || width > 1024 || !rows || rows > 120000 ||
        (scalar != 0 && scalar != 1 && scalar != 2 && scalar != 4 && scalar != 8) ||
        kib > 1024 || mib > 128 || (kib && 1024 * mib / kib < 2) ||
        (channels > width && kib))
        throw std::runtime_error("outside experiment bounds");
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error This isolated native image probe is little-endian only.
#endif
    const auto init = Clock::now();
    auto writer = MdfFactory::CreateMdfWriter(MdfWriterType::Mdf4Basic);
    if (!writer || !writer->Init(filename)) throw std::runtime_error("MDF initialization");
    writer->CompressData(false);
    writer->PreTrigTime(0);
    auto* history = writer->Header()->CreateFileHistory();
    history->ToolName("VCLP recording research");
    history->Description("Native MDF screening");
    auto* dg = writer->CreateDataGroup();
    std::vector<Group> groups;
    for (unsigned first = 0; first < channels; first += width) {
        auto* cg = dg->CreateChannelGroup();
        Group group{cg, {}, {}};
        cg->Name("Group." + std::to_string(first / width));
        auto* master = channel(cg, "time", 8, ChannelDataType::FloatLe);
        master->Type(ChannelType::Master);
        master->Sync(ChannelSyncType::Time);
        master->Unit("s");
        const char* const names[] = {"CaptureNs", "DispatchNs", "SourceNs", "Commit",
                                     "Release", "SourceSeq", "LostBefore", "RevisionRef"};
        for (unsigned i = 0; i < 8; ++i)
            group.context.push_back(channel(cg, std::string(names[i]) + "." + std::to_string(first / width), i < 5 ? 8 : 4));
        for (unsigned i = first; i < std::min(channels, first + width); ++i) {
            const unsigned size = scalar ? scalar : 1U << (i % 4);
            const auto name = "Signal." + std::to_string(i);
            group.channels.push_back({channel(cg, name, size,
                size >= 4 ? ChannelDataType::FloatLe : ChannelDataType::UnsignedIntegerLe),
                channel(cg, name + ".Quality", 1), channel(cg, name + ".Local", 1), size});
            group.size += size + 2;
        }
        groups.push_back(std::move(group));
    }
    if (!writer->InitMeasurement()) throw std::runtime_error("MDF measurement initialization");
    constexpr std::uint64_t anchor = 1700000000000000000ULL;
    writer->StartMeasurement(anchor);
    const auto begin = Clock::now();
    const auto setup_s = elapsed(init);
    const auto alloc_start = allocations.load(), bytes_start = allocation_bytes.load();
    Counters stats;
    std::uint64_t producer_allocations = 0;
    double pool_setup_s = 0.;
    const auto period_ns = 1000000000ULL / (hz ? hz : 2000);
    std::vector<double> latency;
    latency.reserve(rows);

    if (!kib) {
        Bytes record(std::max_element(groups.begin(), groups.end(),
            [](const Group& a, const Group& b) { return a.size < b.size; })->size);
        for (unsigned row = 0; row < rows; ++row) {
            if (hz) std::this_thread::sleep_until(begin + std::chrono::nanoseconds(row * period_ns));
            const auto started = Clock::now();
            unsigned first = 0;
            for (const auto& group : groups) {
                const auto packing = Clock::now();
                pack(group, record.data(), first, row, row * period_ns);
                stats.pack_s += elapsed(packing);
                first += group.channels.size();
                const auto packed = Clock::now();
                write_record(*writer, group, record.data(), anchor);
                stats.setter_s += elapsed(packed);
                ++stats.written;
            }
            latency.push_back(elapsed(started) * 1e6);
        }
        stats.offered = stats.written;
    } else {
        const auto& group = groups.front();
        if (group.size > kib * 1024) throw std::runtime_error("record exceeds block");
        const auto pool_begin = Clock::now();
        std::vector<Block> blocks(1024 * mib / kib);
        for (auto& block : blocks) block.storage.resize(kib * 1024);
        alignas(64) std::atomic<std::uint64_t> head{0}, tail{0};
        std::atomic<bool> done{false};
        std::thread consumer([&] {
            try {
                auto pos = std::uint64_t{0};
                if (stall) std::this_thread::sleep_for(std::chrono::milliseconds(stall));
                for (;;) {
                    if (pos == head.load(std::memory_order_acquire)) {
                        if (done.load(std::memory_order_acquire) &&
                            pos == head.load(std::memory_order_acquire)) break;
                        std::this_thread::sleep_for(std::chrono::microseconds(20));
                        continue;
                    }
                    auto& block = blocks[pos % blocks.size()];
                    if (block.sequence != pos || (fail_after && pos >= fail_after)) {
                        stats.failed.store(true, std::memory_order_release);
                        break;
                    }
                    const auto t = Clock::now();
                    for (std::size_t offset = 0; offset < block.bytes; offset += group.size) {
                        write_record(*writer, group, block.storage.data() + offset, anchor);
                        ++stats.written;
                    }
                    stats.setter_s += elapsed(t);
                    ++pos;
                    tail.store(pos, std::memory_order_release);
                }
            } catch (...) {
                stats.failed.store(true, std::memory_order_release);
            }
        });
        std::uint64_t pos = 0, pending_loss = 0;
        auto publish = [&] {
            auto& block = blocks[pos % blocks.size()];
            block.sequence = pos;
            ++pos;
            head.store(pos, std::memory_order_release);
        };
        pool_setup_s = elapsed(pool_begin);
        const auto producer_begin = Clock::now();
        const auto producer_alloc_start = thread_allocations;
        bool filling = false;
        for (unsigned row = 0; row < rows; ++row) {
            if (hz) std::this_thread::sleep_until(producer_begin + std::chrono::nanoseconds(row * period_ns));
            const auto started = Clock::now();
            ++stats.offered;
            const auto occupied = pos - tail.load(std::memory_order_acquire);
            if (stats.failed.load(std::memory_order_acquire) || occupied == blocks.size()) {
                ++stats.dropped;
                ++pending_loss;
            } else {
                auto& block = blocks[pos % blocks.size()];
                stats.peak = std::max(stats.peak, occupied + 1);
                if (!filling) block.bytes = 0;
                filling = true;
                auto* out = block.storage.data() + block.bytes;
                pack(group, out, 0, row, row * period_ns);
                out += 44;
                put(out, static_cast<std::uint32_t>(pending_loss));
                pending_loss = 0;
                block.bytes += group.size;
                if (block.bytes + group.size > block.storage.size()) {
                    publish();
                    filling = false;
                }
            }
            const auto duration = elapsed(started);
            stats.pack_s += duration;
            latency.push_back(duration * 1e6);
        }
        if (filling) publish();
        producer_allocations = thread_allocations - producer_alloc_start;
        stats.blocks = pos;
        done.store(true, std::memory_order_release);
        consumer.join();
    }
    const auto ingest_s = elapsed(begin);
    writer->StopMeasurement(anchor + rows * period_ns);
    const auto finalize = Clock::now();
    if (!writer->FinalizeMeasurement()) throw std::runtime_error("MDF finalization");
    const auto finalize_s = elapsed(finalize);
    const auto sync_start = Clock::now();
    auto fd = ::open(filename, O_RDONLY);
    if (fd < 0 || fsync(fd)) throw std::runtime_error("MDF fsync");
    ::close(fd);
    const auto fsync_s = elapsed(sync_start);
    std::sort(latency.begin(), latency.end());
    const auto lost = stats.offered - stats.written;
    std::cout << "{\"channels\":" << channels << ",\"group_width\":" << width
              << ",\"source_rows\":" << rows << ",\"hz\":" << hz << ",\"scalar_bytes\":" << scalar
              << ",\"block_kib\":" << kib << ",\"pool_mib\":" << mib << ",\"records_offered\":" << stats.offered
              << ",\"records_written\":" << stats.written << ",\"lost_records\":" << lost
              << ",\"producer_drops\":" << stats.dropped << ",\"pool_peak\":" << stats.peak
              << ",\"blocks_published\":" << stats.blocks << ",\"setup_s\":" << setup_s
              << ",\"ingest_s\":" << ingest_s << ",\"finalize_s\":" << finalize_s << ",\"file_fsync_s\":" << fsync_s
              << ",\"pool_setup_s\":" << pool_setup_s
              << ",\"producer_cpp_allocations\":" << producer_allocations
              << ",\"pack_s\":" << stats.pack_s << ",\"setters_and_enqueue_s\":" << stats.setter_s
              << ",\"cpp_allocations_ingest_and_finalize\":" << allocations.load() - alloc_start
              << ",\"cpp_allocated_bytes_ingest_and_finalize\":" << allocation_bytes.load() - bytes_start
              << ",\"producer_p50_us\":" << latency[latency.size() / 2]
              << ",\"producer_p99_us\":" << latency[latency.size() * 99 / 100]
              << ",\"producer_max_us\":" << latency.back()
              << ",\"status\":\"" << (lost || stats.failed.load() ? "INCOMPLETE" : "COMPLETE") << "\"}\n";
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
