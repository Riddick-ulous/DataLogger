#pragma once

// Host qualification reader for the existing Capture fixture pipe. The
// native periodic view retains complete per-origin publication metadata.
#include <array>
#include <bit>
#include <cstdio>
#include <cstring>
#include <span>

namespace vclp::recording {

class PeriodicPair {
    static_assert(std::endian::native == std::endian::little);
    static constexpr unsigned record_bytes = 16 + 2 * (4 + 50);

    struct Observation {
        std::uint32_t bits, context, sequence, lost;
        std::uint64_t source, dispatch, commit, release;
        std::uint8_t quality;

        template<class Integer>
        static Integer at(const char* bytes, unsigned offset) {
            Integer value;
            std::memcpy(&value, bytes + offset, sizeof value);
            return value;
        }

        bool read(std::FILE* file, unsigned origin, std::uint64_t expected_commit) {
            std::array<char, 91> header;
            std::array<char, 512 * 28> values;
            const auto* h = header.data();
            const auto* v = values.data();
            if (std::fread(header.data(), 1, header.size(), file) != header.size() ||
                at<std::uint16_t>(h, 56) != 512 ||
                std::fread(values.data(), 1, values.size(), file) != values.size() ||
                at<std::uint64_t>(h, 0) != 1 || at<std::uint64_t>(h, 8) != 0 ||
                at<std::uint8_t>(h, 16) != 1 || at<std::uint8_t>(h, 17) != origin ||
                at<std::uint32_t>(h, 18) != 9 + origin || at<std::uint16_t>(h, 22) != 10 ||
                at<std::uint32_t>(h, 48) != 3 || at<std::uint8_t>(h, 58) ||
                at<std::uint16_t>(v, 0) != 1 + 512 * origin || at<std::uint8_t>(v, 27) != 5 ||
                at<std::uint32_t>(v, 22) || at<std::uint64_t>(v, 2) > UINT32_MAX)
                return false;
            bits = static_cast<std::uint32_t>(at<std::uint64_t>(v, 2));
            context = origin + 1;
            sequence = at<std::uint32_t>(v, 18);
            lost = at<std::uint32_t>(h, 52);
            source = at<std::uint64_t>(v, 10);
            dispatch = at<std::uint64_t>(h, 40);
            commit = at<std::uint64_t>(h, 32);
            release = at<std::uint64_t>(h, 24);
            quality = at<std::uint8_t>(v, 26);
            return commit == expected_commit && release == expected_commit && !lost;
        }

        void pack(std::byte*& out, bool hold) const {
            put(out, bits);
            put(out, context);
            put(out, sequence);
            put(out, source);
            put(out, dispatch);
            put(out, commit);
            put(out, release);
            put(out, std::uint32_t{0}); // the admitted fixture has no revision
            put(out, lost);
            put(out, quality);
            put(out, std::uint8_t(hold)); // Profile B held bit
        }
    };

    template<class T>
    static void put(std::byte*& out, T value) {
        std::memcpy(out, &value, sizeof value);
        out += sizeof value;
    }

public:
    static constexpr unsigned width = record_bytes;

    bool next(std::FILE* slow, std::uint64_t tick, unsigned interval,
              std::uint64_t capture_ns, std::span<std::byte, width> row) {
        const bool held = tick % interval != 0;
        if (!fast_.read(stdin, 0, tick + 1) ||
            (!held && !slow_.read(slow, 1, tick / interval + 1)) ||
            fast_.dispatch > capture_ns || slow_.dispatch > capture_ns)
            return false;
        auto* out = row.data();
        put(out, static_cast<double>(capture_ns) / 1e9);
        put(out, capture_ns);
        fast_.pack(out, false);
        slow_.pack(out, held);
        return true;
    }

private:
    Observation fast_{}, slow_{};
};

}
