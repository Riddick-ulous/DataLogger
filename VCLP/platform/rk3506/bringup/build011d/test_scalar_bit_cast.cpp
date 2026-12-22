#include "core/compat/scalar_bit_cast.hpp"

#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

using vclp::compat::scalar_bit_cast;

static void check(bool result) { if (!result) std::abort(); }

int main() {
    const std::array<std::uint64_t, 9> patterns64{
        0, 0x8000000000000000ULL, 0x3ff0000000000000ULL,
        0xc004000000000000ULL, 0x7ff0000000000000ULL,
        0xfff0000000000000ULL, 0x7ff8000000000042ULL,
        1, 0x7fefffffffffffffULL};
    for (auto bits : patterns64) {
        const auto value = scalar_bit_cast<double>(bits);
        check(scalar_bit_cast<std::uint64_t>(value) == bits);
        check(scalar_bit_cast<std::uint64_t>(scalar_bit_cast<std::int64_t>(bits)) == bits);
#if defined(__cpp_lib_bit_cast)
        check(std::bit_cast<std::uint64_t>(value) == bits);
#endif
    }
    const std::array<std::uint32_t, 7> patterns32{
        0, 0x80000000U, 0x3f800000U, 0x7f800000U,
        0xff800000U, 0x7fc00042U, 1};
    for (auto bits : patterns32) {
        const auto value = scalar_bit_cast<float>(bits);
        check(scalar_bit_cast<std::uint32_t>(value) == bits);
#if defined(__cpp_lib_bit_cast)
        check(std::bit_cast<std::uint32_t>(value) == bits);
#endif
    }
    check(scalar_bit_cast<double>(std::uint64_t{0x4000000000000000ULL}) == 2.0);
    check(scalar_bit_cast<std::int64_t>(UINT64_MAX) == -1);
    std::puts("PASS: scalar object representation (9 binary64, 7 binary32, signed/unsigned)");
    return 0;
}
