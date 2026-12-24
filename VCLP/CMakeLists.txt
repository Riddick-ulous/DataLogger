cmake_minimum_required(VERSION 4.5.1)
project(VCLP VERSION 0.1.0 LANGUAGES C CXX)

find_package(Python3 3.12.14 EXACT REQUIRED COMPONENTS Interpreter)
if(NOT CMAKE_VERSION VERSION_EQUAL "4.5.1" OR
   NOT CMAKE_GENERATOR STREQUAL "Ninja")
  message(FATAL_ERROR "Use the pinned host toolchain and Ninja preset")
endif()
execute_process(COMMAND "${CMAKE_MAKE_PROGRAM}" --version
  OUTPUT_VARIABLE ninja_version OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
if(NOT ninja_version STREQUAL "1.13.2.git.kitware.jobserver-pipe-1")
  message(FATAL_ERROR "Expected Ninja 1.13.2, got ${ninja_version}")
endif()
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  set(expected_compiler "GNU-14.2.0")
elseif(CMAKE_SYSTEM_NAME STREQUAL "Windows")
  set(expected_compiler "MSVC-19.44.35207")
else()
  message(FATAL_ERROR "Unsupported host: ${CMAKE_SYSTEM_NAME}")
endif()
set(actual_compiler "${CMAKE_CXX_COMPILER_ID}-${CMAKE_CXX_COMPILER_VERSION}")
set(actual_c_compiler "${CMAKE_C_COMPILER_ID}-${CMAKE_C_COMPILER_VERSION}")
# An explicit, unqualified Linux compiler profile for development CI only.
# Keep the original compiler admission and all other pins on the default path.
option(VCLP_HOST_COMPATIBILITY "Opt into unqualified Linux GNU host compatibility" OFF)
set(toolchain_profile_suffix "")
if(VCLP_HOST_COMPATIBILITY)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR
     NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64" OR
     NOT CMAKE_C_COMPILER_ID STREQUAL "GNU" OR
     NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU" OR
     NOT actual_c_compiler STREQUAL actual_compiler OR
     CMAKE_CXX_COMPILER_VERSION VERSION_LESS "13")
    message(FATAL_ERROR "Compatibility requires matching GNU C/C++ >= 13 on Linux x86_64")
  endif()
  message(STATUS "LINUX_HOST_COMPATIBILITY: not the qualified FL08 profile")
  set(toolchain_profile_suffix ",\"profile\":\"LINUX_HOST_COMPATIBILITY\"")
elseif(NOT actual_compiler STREQUAL expected_compiler OR NOT actual_c_compiler STREQUAL expected_compiler)
  message(FATAL_ERROR "Expected ${expected_compiler}, got C=${actual_c_compiler} C++=${actual_compiler}")
endif()
file(WRITE "${CMAKE_BINARY_DIR}/toolchain.json"
  "{\"compiler\":\"${actual_compiler}\",\"cmake\":\"${CMAKE_VERSION}\",\"ninja\":\"${ninja_version}\",\"python\":\"${Python3_VERSION}\"${toolchain_profile_suffix}}\n")

enable_testing()
include(cmake/FunctionLibrary.cmake)
add_executable(vclp_host_smoke tests/infrastructure/host_smoke.cpp)
target_compile_features(vclp_host_smoke PRIVATE cxx_std_20)
add_test(NAME host_smoke COMMAND vclp_host_smoke)
add_test(NAME plan_validation COMMAND "${Python3_EXECUTABLE}" validate_plan.py
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME infrastructure_acceptance
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/infrastructure
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME infrastructure_policy COMMAND "${Python3_EXECUTABLE}" ci/check_policy.py
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME runner_acceptance
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/runner
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME catalog_contract_acceptance
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/catalog
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME wire_acceptance
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/wire
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME standards_mapping_probe
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/standards
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME scheduled_calibration_prearm
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/calibration
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME deployment_staging
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/deployment
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME virtual_ecu_foundation
  COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests/virtual_ecu
  WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
find_package(Threads REQUIRED)
add_executable(vclp_signal_store_reference tests/signal_store/test_store.cpp)
target_include_directories(vclp_signal_store_reference PRIVATE .)
target_compile_features(vclp_signal_store_reference PRIVATE cxx_std_20)
target_link_libraries(vclp_signal_store_reference PRIVATE Threads::Threads)
add_test(NAME signal_store_reference COMMAND vclp_signal_store_reference)
add_executable(vclp_scheduler_host tests/scheduler/test_host.cpp)
target_include_directories(vclp_scheduler_host PRIVATE . contracts/abi)
target_compile_features(vclp_scheduler_host PRIVATE cxx_std_20)
add_test(NAME scheduler_host_reference COMMAND vclp_scheduler_host)
add_executable(vclp_scheduler_reuse_allocations tests/scheduler/test_reuse_allocations.cpp)
target_include_directories(vclp_scheduler_reuse_allocations PRIVATE . contracts/abi)
target_compile_features(vclp_scheduler_reuse_allocations PRIVATE cxx_std_20)
add_test(NAME scheduler_reuse_allocations COMMAND vclp_scheduler_reuse_allocations)
add_executable(vclp_lifecycle_host tests/lifecycle/test_host.cpp)
target_include_directories(vclp_lifecycle_host PRIVATE . contracts/abi)
target_compile_features(vclp_lifecycle_host PRIVATE cxx_std_20)
add_test(NAME lifecycle_host_reference COMMAND vclp_lifecycle_host)
add_executable(vclp_native_host_run tests/runtime/test_native_host.cpp)
target_include_directories(vclp_native_host_run PRIVATE . contracts/abi)
target_compile_features(vclp_native_host_run PRIVATE cxx_std_20)
add_test(NAME native_host_app_run COMMAND vclp_native_host_run)
add_executable(vclp_abi_reference tests/abi/reference_app.c tests/abi/test_abi.cpp)
target_include_directories(vclp_abi_reference PRIVATE contracts/abi sdk/include)
target_compile_features(vclp_abi_reference PRIVATE c_std_11 cxx_std_20)
add_test(NAME abi_c_cpp_reference COMMAND vclp_abi_reference)
find_program(VCLP_RUSTC rustc)
if(VCLP_RUSTC)
  execute_process(COMMAND "${VCLP_RUSTC}" --version OUTPUT_VARIABLE rust_version
    OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  if(NOT rust_version MATCHES "^rustc 1\\.85\\.1 ")
    message(FATAL_ERROR "Expected Rust 1.85.1, got ${rust_version}")
  endif()
  file(WRITE "${CMAKE_BINARY_DIR}/rust-version.txt" "${rust_version}\n")
  set(rust_reference "${CMAKE_BINARY_DIR}/vclp_rust_reference${CMAKE_EXECUTABLE_SUFFIX}")
  add_custom_command(OUTPUT "${rust_reference}"
    COMMAND "${VCLP_RUSTC}" --edition 2021 -C panic=unwind
      "${CMAKE_SOURCE_DIR}/tests/abi/test_rust.rs" -o "${rust_reference}"
    DEPENDS tests/abi/test_rust.rs sdk/rust/abi.rs VERBATIM)
  add_custom_target(vclp_rust_abi ALL DEPENDS "${rust_reference}")
  add_test(NAME abi_rust_reference COMMAND "${rust_reference}" "$<TARGET_FILE:vclp_abi_reference>")
else()
  add_test(NAME abi_rust_reference COMMAND "${CMAKE_COMMAND}" -E echo "SKIP: Rust 1.85.1 missing")
  set_tests_properties(abi_rust_reference PROPERTIES SKIP_REGULAR_EXPRESSION "^SKIP:")
endif()

add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/generated_runtime_bindings.hpp"
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/runtime/generate_bindings.py"
    "${CMAKE_CURRENT_BINARY_DIR}/generated_runtime_bindings.hpp"
  DEPENDS tests/runtime/generate_bindings.py core/catalog/catalog.py
    core/config_compiler/runtime_bindings.py contracts/catalog/model.py VERBATIM)

add_executable(vclp_runtime_api_host core/runtime/host.cpp
  "${CMAKE_CURRENT_BINARY_DIR}/generated_runtime_bindings.hpp"
  tests/runtime/native_api_app.c tests/runtime/test_api_host.cpp)
target_include_directories(vclp_runtime_api_host PRIVATE . contracts/abi "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_features(vclp_runtime_api_host PRIVATE c_std_11 cxx_std_20)
add_test(NAME runtime_api_host COMMAND vclp_runtime_api_host)
add_executable(vclp_store_receiver_order tests/runtime/test_store_receiver_order.cpp core/runtime/host.cpp)
target_include_directories(vclp_store_receiver_order PRIVATE . contracts/abi)
target_compile_features(vclp_store_receiver_order PRIVATE cxx_std_20)
target_link_libraries(vclp_store_receiver_order PRIVATE Threads::Threads)
add_test(NAME store_receiver_order COMMAND vclp_store_receiver_order)

add_executable(vclp_runtime_capture_fixture core/runtime/host.cpp
  tests/runtime/native_api_app.c tests/runtime/runtime_capture_fixture.cpp
  "${CMAKE_CURRENT_BINARY_DIR}/generated_runtime_bindings.hpp")
target_include_directories(vclp_runtime_capture_fixture PRIVATE . contracts/abi "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_features(vclp_runtime_capture_fixture PRIVATE c_std_11 cxx_std_20)
add_test(NAME runtime_capture_fixture COMMAND vclp_runtime_capture_fixture)

add_executable(vclp_can_acquisition tests/can/test_acquisition.cpp)
target_include_directories(vclp_can_acquisition PRIVATE .)
target_compile_features(vclp_can_acquisition PRIVATE cxx_std_20)
add_test(NAME can_acquisition COMMAND vclp_can_acquisition)

add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.hpp"
  BYPRODUCTS "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.catalog.json"
             "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.dataset.json"
             "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.bindings.json"
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/runtime/generate_bindings.py"
    "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.hpp" virtual
  DEPENDS tests/runtime/generate_bindings.py core/catalog/catalog.py core/can/dbc_rx.py core/datasets/native_image.py
    tests/runtime/dbc/bus0.dbc tests/runtime/dbc/bus1.dbc core/datasets/revision.py
    core/config_compiler/runtime_bindings.py contracts/catalog/model.py VERBATIM)
add_executable(vclp_virtual_runtime core/runtime/host.cpp tests/runtime/virtual_runtime.cpp
  tests/runtime/virtual_native.c "${CMAKE_CURRENT_BINARY_DIR}/generated_virtual_bindings.hpp")
target_include_directories(vclp_virtual_runtime PRIVATE . contracts/abi "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_features(vclp_virtual_runtime PRIVATE c_std_11 cxx_std_20)

add_executable(vclp_native_deployment_owner core/runtime/host.cpp
  tests/deployment/native_apps.c tests/deployment/native_owner.cpp
  "${CMAKE_CURRENT_BINARY_DIR}/generated_runtime_bindings.hpp")
target_include_directories(vclp_native_deployment_owner PRIVATE . contracts/abi "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_features(vclp_native_deployment_owner PRIVATE c_std_11 cxx_std_20)
set_tests_properties(deployment_staging PROPERTIES
  ENVIRONMENT "VCLP_DEPLOYMENT_OWNER=$<TARGET_FILE:vclp_native_deployment_owner>"
  ENVIRONMENT_MODIFICATION "PYTHONPATH=path_list_prepend:${CMAKE_SOURCE_DIR}/platform/rk3506/transport")

add_executable(vclp_native_can_tx core/runtime/host.cpp tests/can/test_native_tx.cpp)
target_include_directories(vclp_native_can_tx PRIVATE . contracts/abi)
target_compile_features(vclp_native_can_tx PRIVATE cxx_std_20)
add_test(NAME native_can_tx COMMAND vclp_native_can_tx)

add_custom_command(
  OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/reference_bindings.hpp" "${CMAKE_CURRENT_BINARY_DIR}/reference_tokens.h"
  BYPRODUCTS "${CMAKE_CURRENT_BINARY_DIR}/reference.catalog.json"
             "${CMAKE_CURRENT_BINARY_DIR}/reference.dataset.json"
             "${CMAKE_CURRENT_BINARY_DIR}/reference.profile.json"
  COMMAND "${CMAKE_COMMAND}" -E env "PYTHONPATH=${CMAKE_CURRENT_SOURCE_DIR}"
          "${Python3_EXECUTABLE}" -m projects.reference_vehicle.compile_profile "${CMAKE_CURRENT_BINARY_DIR}"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
  DEPENDS projects/reference_vehicle/compile_profile.py projects/reference_vehicle/interfaces.json
          projects/reference_vehicle/bus0.dbc projects/reference_vehicle/bus1.dbc
          projects/reference_vehicle/bus2.dbc projects/reference_vehicle/bus3.dbc
          core/can/dbc_rx.py core/can/dbc_tx.py core/can/frame.py core/admission/resources.py
          core/catalog/catalog.py core/config_compiler/runtime_bindings.py core/datasets/revision.py
  VERBATIM)
add_executable(vclp_reference_vehicle core/runtime/host.cpp tests/reference_vehicle/native_vehicle.cpp
  projects/reference_vehicle/dynamics.c projects/reference_vehicle/traction.c
  projects/reference_vehicle/thermal.c projects/reference_vehicle/energy.c
  "${CMAKE_CURRENT_BINARY_DIR}/reference_bindings.hpp" "${CMAKE_CURRENT_BINARY_DIR}/reference_tokens.h")
target_include_directories(vclp_reference_vehicle PRIVATE . contracts/abi "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_features(vclp_reference_vehicle PRIVATE c_std_11 cxx_std_20)
