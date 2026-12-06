#include "vclp_sdk.hpp"

#include <array>
#include <iostream>
#include <string_view>
#include <stdexcept>

extern "C" size_t vclp_c_layout(unsigned);
extern "C" int vclp_run_reference_app(const vclp_app_desc_v1_t*);

static vclp_status_t throwing_hook(vclp_ctx_t*) {
    throw std::runtime_error("reference error");
}

static_assert(sizeof(vclp_value_t) == 32);
static_assert(alignof(vclp_value_t) == 8);
static_assert(offsetof(vclp_value_t, generation) == 28);

int main(int argc, char** argv) {
    constexpr std::array layout{
        sizeof(vclp_value_t), alignof(vclp_value_t), offsetof(vclp_value_t, generation),
        sizeof(vclp_app_desc_v1_t), offsetof(vclp_app_desc_v1_t, tasks),
        sizeof(vclp_api_v1_t), offsetof(vclp_api_v1_t, publish), sizeof(vclp_task_entry_t)
    };
    for (unsigned field = 0; field < layout.size(); ++field) {
        if (vclp_c_layout(field) != layout[field]) return 1;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--layout") {
        for (auto value : layout) std::cout << value << '\n';
        return 0;
    }
    if (vclp::guarded_hook<throwing_hook>(nullptr) != VCLP_FAULT) return 2;
    const auto* app = vclp_get_app_v1();
    auto invalid = *app;
    invalid.abi_major = 2;
    if (vclp::check_descriptor(&invalid) != VCLP_INCOMPAT) return 3;
    invalid = *app;
    invalid.size = offsetof(vclp_app_desc_v1_t, shutdown);
    if (vclp::check_descriptor(&invalid) != VCLP_INCOMPAT) return 4;
    auto future = *app;
    future.abi_minor = 1;
    if (vclp::check_descriptor(&future) != VCLP_OK) return 5;
    return vclp::check_descriptor(app) == VCLP_OK && vclp_run_reference_app(app) ? 0 : 6;
}
