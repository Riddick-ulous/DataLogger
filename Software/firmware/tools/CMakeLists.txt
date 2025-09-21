cmake_minimum_required(VERSION 3.16)
project(stm_metadata_export C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_executable(stm_metadata_export
    metadata_export.c
    ../Core/Src/app_metadata.c
)

target_include_directories(stm_metadata_export PRIVATE ../Core/Inc)

target_compile_definitions(stm_metadata_export PRIVATE UNIT_TEST)
