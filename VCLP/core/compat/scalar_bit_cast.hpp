#pragma once

#include <cstring>
#include <type_traits>

namespace vclp::compat {

// Runtime scalar object representation conversion. The RK3506 SDK uses
// GCC 10.2.1, whose libstdc++ does not implement std::bit_cast. No numeric
// conversion, aliasing violation or change to the ABI/wire representation.
template<class To, class From>
inline To scalar_bit_cast(const From& from) noexcept {
    static_assert(sizeof(To) == sizeof(From));
    static_assert(std::is_arithmetic_v<To> && std::is_arithmetic_v<From>);
    static_assert(!std::is_same_v<To, bool> && !std::is_same_v<From, bool>);
    To result;
    std::memcpy(&result, &from, sizeof(result));
    return result;
}

} // namespace vclp::compat
