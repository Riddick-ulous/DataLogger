#include "bounded.hpp"
#include "profile_b_capture.hpp"
#include "mdf/ichannel.h"
#include "mdf/ifilehistory.h"
#include <array>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>

namespace {
void require(bool valid, const char* message) {
    if (!valid) throw std::runtime_error(message);
}
}

// Qualification sink for packed Profile B records. The plan is compiled
// before acquisition and verified against the actual MDF row width.
int main(int argc, char** argv) try {
    require(argc == 3 || argc == 4 || argc == 7, "usage: profile_b FILE LAYOUT [ROWS | FD HZ TICKS INTERVAL]");
    const auto rows = argc == 4 ? std::stoull(argv[3]) : 0;
    require(argc != 4 || rows > 0, "invalid segment size");
    // One complete Profile A row may contain 32,768 f64 user channels plus
    // coherent metadata (327,740 bytes). The block is fixed at admission time.
    std::array<std::byte, 524288> block{};
    std::size_t width = 0;
    const auto open_writer = [&](const std::string& path) {
        std::ifstream layout(argv[2]);
        require(bool(layout), "cannot open layout");
        auto writer = std::make_unique<vclp::recording::BoundedMdf>();
        require(writer->Init(path), "mdflib init failed");
        auto* history = writer->Header()->CreateFileHistory();
        history->Description("VCLP Profile B recording");
        history->ToolName("VCLP R05 recorder");
        history->ToolVendor("VCLP");
        history->ToolVersion("0.1");
        auto* group = writer->CreateDataGroup()->CreateChannelGroup();
        width = 0;
        std::set<std::string> names;
        for (std::string line; std::getline(layout, line);) {
            const auto tab = line.find('\t', 2);
            require(line.size() >= 5 && line[1] == '\t' && tab != std::string::npos, "invalid field");
            unsigned bytes = 0;
            const auto parsed = std::from_chars(line.data() + 2, line.data() + tab, bytes);
            const auto name = line.substr(tab + 1);
            const char kind = line.front();
            require(parsed.ec == std::errc{} && parsed.ptr == line.data() + tab &&
                    ((kind == 'b' && bytes > 0) ||
                     ((bytes == 1 || bytes == 2 || bytes == 4 || bytes == 8) &&
                      (kind == 'u' || kind == 'i' || (kind == 'f' && bytes >= 4)))) &&
                    !name.empty() && names.insert(name).second && bytes <= block.size() - width,
                    "invalid field or record width");
            if (width == 0) require(name == "time" && kind == 'f' && bytes == 8, "invalid master");
            if (width == 8) require(name == "CaptureNs" && kind == 'u' && bytes == 8, "invalid capture time");
            auto* channel = group->CreateChannel();
            channel->Name(name);
            channel->DataBytes(bytes);
            channel->DataType(kind == 'b' ? mdf::ChannelDataType::ByteArray :
                              kind == 'f' ? mdf::ChannelDataType::FloatLe :
                              kind == 'i' ? mdf::ChannelDataType::SignedIntegerLe :
                                            mdf::ChannelDataType::UnsignedIntegerLe);
            if (!width) {
                channel->Type(mdf::ChannelType::Master);
                channel->Sync(mdf::ChannelSyncType::Time);
                channel->Unit("s");
            }
            width += bytes;
        }
        require(layout.eof() && width > 16 && writer->open(group, block.size(), width),
                "invalid layout or MDF open failed");
        return writer;
    };
    if (rows) {
        for (std::uint64_t number = 0;; ++number) {
            if (std::cin.peek() == EOF) {
                require(std::cin.eof() && !std::cin.bad(), "recording input failed");
                return 0;
            }
            const auto ready = std::string(argv[1]) + "." + std::to_string(number);
            auto writer = open_writer(ready + ".open");
            std::uint64_t remaining = rows;
            while (remaining) {
                const auto bytes = std::min<std::uint64_t>(remaining, block.size() / width) * width;
                std::cin.read(reinterpret_cast<char*>(block.data()), bytes);
                const auto count = static_cast<std::size_t>(std::cin.gcount());
                require(count % width == 0 && (count == bytes || (std::cin.eof() && !std::cin.bad())),
                        "truncated segment input");
                if (count) require(writer->append(std::span(block).first(count)), "MDF write failed");
                if (count != bytes) break;
                remaining -= count / width;
            }
            require(writer->finish(), "MDF finalize or sync failed");
            std::filesystem::rename(ready + ".open", ready);
        }
    }
    auto writer = open_writer(argv[1]);
    const auto block_bytes = block.size() / width * width;
    if (argc == 7) {
        const auto fd = std::stoi(argv[3]);
        const auto hz = std::stoul(argv[4]);
        const auto ticks = std::stoul(argv[5]);
        const auto interval = std::stoul(argv[6]);
        require(fd > 2 && hz && hz <= 2000 && ticks && ticks <= hz * 60 &&
                interval && interval <= 2000 && width == vclp::recording::PeriodicPair::width,
                "invalid live Profile B fixture admission");
        const auto close = [](std::FILE* file) { std::fclose(file); };
        std::unique_ptr<std::FILE, decltype(close)> second(fdopen(fd, "rb"), close);
        require(bool(second), "second origin unavailable");
        vclp::recording::PeriodicPair capture;
        std::size_t used = 0;
        for (std::uint64_t tick = 0; tick < ticks; ++tick) {
            require(capture.next(second.get(), tick, interval, tick * 1'000'000'000 / hz,
                                 std::span<std::byte, vclp::recording::PeriodicPair::width>(
                                     block.data() + used, width)),
                    "missing or inadmissible periodic Capture input");
            used += width;
            if (used == block_bytes) {
                require(writer->append(std::span(block).first(used)), "MDF write failed");
                used = 0;
            }
        }
        require(std::fgetc(stdin) == EOF && std::feof(stdin) &&
                std::fgetc(second.get()) == EOF && std::feof(second.get()),
                "extra capture data or read failure");
        if (used) require(writer->append(std::span(block).first(used)), "MDF write failed");
    } else {
        while (std::cin.read(reinterpret_cast<char*>(block.data()), block_bytes))
            require(writer->append(std::span(block).first(block_bytes)), "MDF write failed");
        const auto tail = static_cast<std::size_t>(std::cin.gcount());
        require(std::cin.eof() && tail % width == 0, "truncated records");
        if (tail) require(writer->append(std::span(block).first(tail)), "MDF write failed");
    }
    require(writer->finish(), "MDF finalize or sync failed");
    return 0;
} catch (const std::exception& error) {
    std::cerr << "INCOMPLETE: " << error.what() << '\n';
    return 1;
}
