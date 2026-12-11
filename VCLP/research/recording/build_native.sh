#!/bin/sh
set -eu
source_dir=$1
build_dir=$2
benchmark=$3
test "$(git -C "$source_dir" rev-parse HEAD)" = 2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16
test -z "$(git -C "$source_dir" status --porcelain --untracked-files=no)"
"${CMAKE:-cmake}" -S "$source_dir" -B "$build_dir" -DMDF_BUILD_SHARED_LIB=OFF \
  -DCMAKE_BUILD_TYPE=Release '-DCMAKE_CXX_FLAGS=-include cstdint'
"${CMAKE:-cmake}" --build "$build_dir" -j "${JOBS:-4}"
"${CXX:-c++}" -std=c++20 -O3 -DNDEBUG -pthread -include cstdint -I"$source_dir/include" \
  "$(dirname "$0")/native.cpp" "$build_dir/mdflib/libmdf.a" -lz -lexpat -o "$benchmark"
