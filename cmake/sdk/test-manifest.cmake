cmake_minimum_required(VERSION 3.24)
include("${CMAKE_CURRENT_LIST_DIR}/manifest.cmake")

string(RANDOM LENGTH 12 suffix)
set(test_dir "${CMAKE_CURRENT_BINARY_DIR}/manifest-test-${suffix}")
file(MAKE_DIRECTORY "${test_dir}")
set(lock "${CMAKE_CURRENT_LIST_DIR}/../../manifests/upstream.json")
file(READ "${lock}" json)
string(JSON expected_version GET "${json}" sdk_version)
set(filename "aoidos-sdk-ffmpeg-linux-x64.tar.gz")
set(payload "SDK fixture")
string(SHA256 hash "${payload}")
string(LENGTH "${payload}" size)
set(assets "[{\"name\":\"${filename}\",\"size\":${size},\"sha256\":\"${hash}\"}]")
aoidos_sdk_manifest("${lock}" "${assets}" "${test_dir}")
file(READ "${test_dir}/manifest.json" actual)
file(READ "${test_dir}/SHA256SUMS" sums)
string(JSON actual_version GET "${actual}" sdk_version)
string(JSON actual_hash GET "${actual}" artifacts 0 sha256)
if(NOT actual_version STREQUAL expected_version
   OR NOT actual_hash STREQUAL hash
   OR NOT sums STREQUAL "${hash}  ${filename}\n")
  message(FATAL_ERROR "清单自检失败 ${test_dir}")
endif()
file(WRITE "${test_dir}/assets.json" "${assets}")
execute_process(
  COMMAND "${CMAKE_COMMAND}" "-DASSET_INDEX=${test_dir}/assets.json" "-DOUTPUT=${test_dir}" -DCOMPLETE_RELEASE=ON -P
          "${CMAKE_CURRENT_LIST_DIR}/manifest.cmake"
  RESULT_VARIABLE result
  ERROR_VARIABLE error)
if(result EQUAL 0 OR NOT error MATCHES "完整发布缺少归档")
  message(FATAL_ERROR "清单自检未拒绝不完整的发布 ${error}")
endif()
file(REMOVE_RECURSE "${test_dir}")
message(STATUS "Aoidos SDK 发布清单自检通过")
