#include "bounded.hpp"
#include "mdf/canmessage.h"
#include "mdf/ichannel.h"
#include "mdf/ifilehistory.h"
#include <array>
#include <bit>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
void require(bool valid, const char* message) {
    if (!valid) throw std::runtime_error(message);
}

template<class T> T get(const std::byte* ptr) {
    T value;
    std::memcpy(&value, ptr, sizeof value);
    return value;
}
}

bool write_segment(const std::string& path, std::size_t limit) {
    static_assert(std::endian::native == std::endian::little);
    vclp::recording::BoundedMdf writer;
    require(writer.Init(path), "mdflib init failed");
    auto* history = writer.Header()->CreateFileHistory();
    history->Description("VCLP Profile C native CAN capture");
    history->ToolName("VCLP R05 recorder");
    history->ToolVendor("VCLP");
    history->ToolVersion("0.1");
    writer.BusType(mdf::MdfBusType::CAN);
    writer.StorageType(mdf::MdfStorageType::MlsdStorage);
    writer.MaxLength(64);
    require(writer.CreateBusLogConfiguration(), "MLSD setup failed");
    auto* group = writer.Header()->LastDataGroup()->GetChannelGroup("CAN_DataFrame");
    require(group != nullptr, "missing CAN data-frame group");
    const auto channel = [&](const char* name, unsigned bytes) {
        auto* value = group->CreateChannel(name);
        value->DataType(mdf::ChannelDataType::UnsignedIntegerLe);
        value->DataBytes(bytes);
    };
    for (auto name : {"SourceNs", "ReceiveNs"}) channel(name, 8);
    for (auto name : {"Sequence", "Epoch"}) channel(name, 4);
    channel("Boot0", 8);
    channel("Boot8", 8);
    channel("Quality", 1);
    channel("LostBefore", 4);

    // One active group among the stock bus groups, with its one-byte ID.
    constexpr unsigned width = 1 + 78 + 45;
    std::array<std::byte, width * 256> block{};
    require(writer.open(group, block.size(), width, 1), "bounded MLSD open failed");
    mdf::SampleRecord sample;
    sample.record_buffer.resize(78);
    std::array<std::byte, 117> input;
    mdf::CanMessage message;
    message.DataLength(64); // reserve the maximum payload before draining
    std::vector<std::uint8_t> payload_bytes;
    payload_bytes.reserve(64);
    std::size_t used = 0;
    std::size_t rows = 0;
    while (rows < limit && std::cin.read(reinterpret_cast<char*>(input.data()), input.size())) {
        const auto bus = get<std::uint8_t>(input.data() + 44);
        const auto length = get<std::uint8_t>(input.data() + 45);
        const auto dlc = get<std::uint8_t>(input.data() + 46);
        const auto flags = get<std::uint8_t>(input.data() + 47);
        require(bus < 4 && dlc < 16 && length == mdf::CanMessage::DlcToLength(dlc) &&
                (length <= 8 || (flags & 4)) && (!(flags & 24) || (flags & 4)) && flags < 32,
                "invalid admitted CAN frame");
        const auto id = get<std::uint32_t>(input.data());
        require(id <= ((flags & 1) ? 0x1fffffffU : 0x7ffU), "invalid CAN identifier");
        message.MessageId(id);
        message.ExtendedId(flags & 1);
        message.BusChannel(bus);
        message.Dir(flags & 2);
        message.Edl(flags & 4);
        message.Brs(flags & 8);
        message.Esi(flags & 16);
        const auto* payload = reinterpret_cast<const std::uint8_t*>(input.data() + 49);
        payload_bytes.assign(payload, payload + length);
        message.DataBytes(payload_bytes);
        message.Dlc(dlc);
        message.ToRaw(mdf::MessageType::CAN_DataFrame, sample, 64, false);
        const auto time = static_cast<double>(get<std::uint64_t>(input.data() + 12)) / 1e9;
        std::memcpy(sample.record_buffer.data(), &time, sizeof time);
        auto* out = block.data() + used;
        *out++ = std::byte(group->RecordId());
        std::memcpy(out, sample.record_buffer.data(), 78);
        out += 78;
        std::memcpy(out, input.data() + 4, 40);
        out[40] = input[48];
        std::memcpy(out + 41, input.data() + 113, 4);
        used += width;
        ++rows;
        if (used == block.size()) {
            require(writer.append(block), "CAN record write failed");
            used = 0;
        }
    }
    if (rows < limit) require(std::cin.eof() && !std::cin.bad() && std::cin.gcount() == 0, "truncated CAN capture");
    if (used) require(writer.append(std::span(block).first(used)), "CAN tail write failed");
    require(writer.finish(), "CAN finalization failed");
    return rows != 0;
}

int main(int argc, char** argv) try {
    require(argc == 2 || argc == 3, "usage: raw_can FILE [SEGMENT_ROWS]");
    if (argc == 2) {
        write_segment(argv[1], static_cast<std::size_t>(-1));
    } else {
        const auto limit = std::stoul(argv[2]);
        require(limit > 0 && limit <= 1000000, "invalid CAN rotation length");
        for (std::size_t number = 0; std::cin.peek() != EOF; ++number) {
            const auto ready = std::string(argv[1]) + "." + std::to_string(number);
            require(write_segment(ready + ".open", limit), "empty CAN segment");
            std::filesystem::rename(ready + ".open", ready);
        }
        require(std::cin.eof() && !std::cin.bad(), "CAN capture read failed");
    }
    return 0;
} catch (const std::exception& error) {
    std::cerr << "INCOMPLETE: " << error.what() << '\n';
    return 1;
}
