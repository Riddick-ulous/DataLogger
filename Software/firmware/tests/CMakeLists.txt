cmake_minimum_required(VERSION 3.16)
project(firmware_tests C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_executable(test_app_loop
    test_app_loop.c
    ../Core/Src/app_loop.c
    ../Core/Src/app_metadata.c
    support/app_time_stub.c
)

target_include_directories(test_app_loop PRIVATE ../Core/Inc ${CMAKE_CURRENT_SOURCE_DIR}/support)

target_compile_definitions(test_app_loop PRIVATE UNIT_TEST)

add_executable(test_app_transport
    test_app_transport.c
    ../Core/Src/app_transport.c
    support/app_time_stub.c
)

target_include_directories(test_app_transport PRIVATE ../Core/Inc ${CMAKE_CURRENT_SOURCE_DIR}/support)

target_compile_definitions(test_app_transport PRIVATE UNIT_TEST)

enable_testing()
add_test(NAME app_loop COMMAND test_app_loop)
add_test(NAME app_transport COMMAND test_app_transport)