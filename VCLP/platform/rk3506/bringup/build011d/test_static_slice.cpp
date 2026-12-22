#include <cstdio>
extern "C" int vclp_011d_static_selfcheck();
int main() {
    const int result = vclp_011d_static_selfcheck();
    std::printf("011D-01 Central runtime static gain selfcheck: %d\n", result);
    return result;
}
