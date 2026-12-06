cmake_minimum_required(VERSION 4.5.1)
project(VCLP VERSION 0.1.0 LANGUAGES CXX)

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
if(NOT actual_compiler STREQUAL expected_compiler)
  message(FATAL_ERROR "Expected ${expected_compiler}, got ${actual_compiler}")
endif()
file(WRITE "${CMAKE_BINARY_DIR}/toolchain.json"
  "{\"compiler\":\"${actual_compiler}\",\"cmake\":\"${CMAKE_VERSION}\",\"ninja\":\"${ninja_version}\",\"python\":\"${Python3_VERSION}\"}\n")

enable_testing()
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
