#include "bounded.hpp"
#include "mdf/ichannel.h"
#include "mdf/ifilehistory.h"
#include <array>
#include <charconv>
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
    require(argc == 3, "usage: profile_b FILE LAYOUT");
    std::ifstream layout(argv[2]);
    require(bool(layout), "cannot open layout");
    vclp::recording::BoundedMdf writer;
    require(writer.Init(argv[1]), "mdflib init failed");
    auto* history = writer.Header()->CreateFileHistory();
    history->Description("VCLP Profile B recording");
    history->ToolName("VCLP R05 recorder");
    history->ToolVendor("VCLP");
    history->ToolVersion("0.1");
    auto* group = writer.CreateDataGroup()->CreateChannelGroup();
    std::array<std::byte, 65536> block{};
    std::size_t width = 0;
    std::set<std::string> names;
    for (std::string line; std::getline(layout, line);) {
        const auto tab = line.find('\t', 2);
        require(line.size() >= 5 && line[1] == '\t' && tab != std::string::npos, "invalid field");
        unsigned bytes = 0;
        const auto parsed = std::from_chars(line.data() + 2, line.data() + tab, bytes);
        const auto name = line.substr(tab + 1);
        const char kind = line.front();
        require(parsed.ec == std::errc{} && parsed.ptr == line.data() + tab &&
                (bytes == 1 || bytes == 2 || bytes == 4 || bytes == 8) &&
                (kind == 'u' || kind == 'i' || (kind == 'f' && bytes >= 4)) &&
                !name.empty() && names.insert(name).second && bytes <= block.size() - width,
                "invalid field or record width");
        if (width == 0) require(name == "time" && kind == 'f' && bytes == 8, "invalid master");
        if (width == 8) require(name == "CaptureNs" && kind == 'u' && bytes == 8, "invalid capture time");
        auto* channel = group->CreateChannel();
        channel->Name(name);
        channel->DataBytes(bytes);
        channel->DataType(kind == 'f' ? mdf::ChannelDataType::FloatLe :
                          kind == 'i' ? mdf::ChannelDataType::SignedIntegerLe :
                                        mdf::ChannelDataType::UnsignedIntegerLe);
        if (!width) {
            channel->Type(mdf::ChannelType::Master);
            channel->Sync(mdf::ChannelSyncType::Time);
            channel->Unit("s");
        }
        width += bytes;
    }
    require(layout.eof() && width > 16 && writer.open(group, block.size(), width),
            "invalid layout or MDF open failed");
    const auto block_bytes = block.size() / width * width;
    while (std::cin.read(reinterpret_cast<char*>(block.data()), block_bytes))
        require(writer.append(std::span(block).first(block_bytes)), "MDF write failed");
    const auto tail = static_cast<std::size_t>(std::cin.gcount());
    require(std::cin.eof() && tail % width == 0, "truncated records");
    if (tail) require(writer.append(std::span(block).first(tail)), "MDF write failed");
    require(writer.finish(), "MDF finalize or sync failed");
    return 0;
} catch (const std::exception& error) {
    std::cerr << "INCOMPLETE: " << error.what() << '\n';
    return 1;
}
