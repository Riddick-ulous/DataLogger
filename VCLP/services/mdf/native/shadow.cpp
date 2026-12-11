#include "bounded.hpp"
#include "mdf/ichannel.h"
#include "mdf/ifilehistory.h"
#include <array>
#include <bit>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

constexpr unsigned input_width = 28;
static_assert(std::endian::native == std::endian::little);

template<class T>
T get(const char* bytes, unsigned offset) {
    T value;
    std::memcpy(&value, bytes + offset, sizeof value);
    return value;
}
template<class T>
void put(std::byte*& bytes, T value) {
    std::memcpy(bytes, &value, sizeof value);
    bytes += sizeof value;
}
void check(bool valid, const char* message) {
    if (!valid) throw std::runtime_error(message);
}

int main(int argc, char** argv) try {
    check(argc >= 3 && argc <= 5, "usage: shadow FILE TASK [ROWS_PER_SEGMENT [CHANNELS]]");
    const unsigned channels = argc == 5 ? std::stoul(argv[4]) : 512;
    check(channels == 512 || channels == 32768, "unsupported channel admission");
    const unsigned record_width = 60 + channels * 6;
    const unsigned task = std::stoul(argv[2]);
    check(task == 9 || task == 10, "task outside fixture plan");
    const unsigned first = 1 + (task - 9) * channels;
    const auto rows_per_segment = argc >= 4 ? std::stoull(argv[3]) : 0;
    check(argc != 4 || rows_per_segment > 0, "invalid segment size");
    std::vector<std::byte> block(channels == 512 ? 65536 : 262144);
    using Clock = std::chrono::steady_clock;
    const auto elapsed = [](auto start) {
        return std::chrono::duration<double>(Clock::now() - start).count();
    };
    double metadata_s = 0, finalize_s = 0;
    const auto segment_path = [&](std::uint64_t first_index) {
        return rows_per_segment ? std::string(argv[1]) + "." +
                                  std::to_string(first_index) + ".mf4" : argv[1];
    };
    const auto open_segment = [&](std::uint64_t first_index) {
        const auto start = Clock::now();
        const auto path = segment_path(first_index);
        const auto open_path = rows_per_segment ? path + ".open" : path;
        auto writer = std::make_unique<vclp::recording::BoundedMdf>();
        check(writer->Init(open_path), "mdflib init failed");
        auto* history = writer->Header()->CreateFileHistory();
        history->ToolName("VCLP R05 recorder");
        history->Description("VCLP Profile A recording");
        history->ToolVersion("0.1");
        history->ToolVendor("VCLP");
        auto* group = writer->CreateDataGroup()->CreateChannelGroup();
        const auto channel = [&](const std::string& name, unsigned size) {
            auto* ch = group->CreateChannel();
            ch->Name(name);
            ch->DataType(mdf::ChannelDataType::UnsignedIntegerLe);
            ch->DataBytes(size);
            return ch;
        };
        auto* master = channel("time", 8);
        master->Type(mdf::ChannelType::Master);
        master->Sync(mdf::ChannelSyncType::Time);
        master->DataType(mdf::ChannelDataType::FloatLe);
        master->Unit("s");
        for (const char* name : {"CaptureNs","DispatchNs","SourceNs","Commit","Release"}) channel(name, 8);
        for (const char* name : {"SourceSeq","LostBefore","RevisionRef"}) channel(name, 4);
        for (unsigned slot = first; slot < first + channels; ++slot) {
            auto name = "Fanout." + std::to_string(slot);
            channel(name, 4);
            channel(name + ".Quality", 1);
            channel(name + ".Local", 1);
        }
        check(writer->open(group, block.size()), "bounded MDF open failed");
        metadata_s += elapsed(start);
        return writer;
    };
    std::uint64_t first_index = 0;
    auto writer = open_segment(first_index);
    const auto finish_segment = [&] {
        const auto start = Clock::now();
        check(writer->finish(), "MDF finalize or sync failed");
        if (rows_per_segment) {
            const auto path = segment_path(first_index);
            // The coordinator only sees the ready name after close and fsync.
            std::filesystem::rename(path + ".open", path);
        }
        finalize_s += elapsed(start);
    };
    unsigned used = 0;
    std::uint64_t count = 0;
    std::array<char, 91> header{};
    std::vector<char> rows(channels * input_width);
    while (std::cin.read(header.data(), header.size())) {
        const auto* h = header.data();
        check(get<std::uint16_t>(h, 56) == channels && bool(std::cin.read(rows.data(), rows.size())),
              "invalid capture packet");
        if (get<std::uint32_t>(h, 18) != task) continue;
        check(get<std::uint64_t>(h, 0) == 1 && get<std::uint64_t>(h, 8) == 0 &&
              get<std::uint8_t>(h, 16) == 1 && get<std::uint8_t>(h, 17) == task - 9 &&
              get<std::uint16_t>(h, 22) == 10 && get<std::uint32_t>(h, 48) == 3 &&
              !get<std::uint8_t>(h, 58), "unadmitted source context or revision");
        const auto time = get<std::uint64_t>(h, 40);
        const auto source = get<std::uint64_t>(rows.data(), 10);
        const auto sequence = get<std::uint32_t>(rows.data(), 18);
        check(get<std::uint64_t>(h, 32) == count + 1 &&
              get<std::uint32_t>(h, 52) == 0, "capture gap or reordered release");
        // Rotate between complete source records. Validate the incoming
        // commit against the session sequence before opening a new file.
        if (count && rows_per_segment && count % rows_per_segment == 0) {
            if (used) check(writer->append(std::span(block).first(used)), "short MDF write");
            finish_segment();
            first_index = count;
            writer = open_segment(first_index);
            used = 0;
        }
        auto* out = block.data() + used;
        put(out, static_cast<double>(time) / 1e9);
        put(out, time); // fixture's capture coordinate is explicitly dispatch time
        put(out, time);
        put(out, source);
        put(out, get<std::uint64_t>(h, 32));
        put(out, get<std::uint64_t>(h, 24));
        put(out, sequence);
        put(out, get<std::uint32_t>(h, 52));
        put(out, std::uint32_t{0});
        for (unsigned i = 0; i < channels; ++i) {
            const auto* row = rows.data() + i * input_width;
            const auto value = get<std::uint64_t>(row, 2);
            check(get<std::uint16_t>(row, 0) == first + i && value <= UINT32_MAX &&
                  get<std::uint64_t>(row, 10) == source &&
                  get<std::uint32_t>(row, 18) == sequence &&
                  get<std::uint32_t>(row, 22) == 0 && get<std::uint8_t>(row, 27) == 5,
                  "coherence or scalar layout proof failed");
            put(out, static_cast<std::uint32_t>(value));
            put(out, get<std::uint8_t>(row, 26));
            put(out, std::uint8_t{0});
        }
        used += record_width;
        ++count;
        if (used + record_width > block.size()) {
            check(writer->append(std::span(block).first(used)), "short MDF write");
            used = 0;
        }
    }
    check(std::cin.eof() && std::cin.gcount() == 0 && count, "truncated capture stream");
    if (used) check(writer->append(std::span(block).first(used)), "short MDF write");
    finish_segment();
    std::cout << count << '\n';
    if (channels == 32768)
        std::cerr << "{\"metadata_s\":" << metadata_s << ",\"finalize_s\":" << finalize_s << "}\n";
    return 0;
} catch (const std::exception& error) {
    std::cerr << "INCOMPLETE: " << error.what() << '\n';
    return 1;
}
