#include <bit>
#include <cstdint>

int main() {
    return std::endian::native == std::endian::little &&
           sizeof(std::uint64_t) == 8 ? 0 : 1;
}
