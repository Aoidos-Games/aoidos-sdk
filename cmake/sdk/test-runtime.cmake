cmake_minimum_required(VERSION 3.24)
include("${CMAKE_CURRENT_LIST_DIR}/common.cmake")

# 使用 Linux runner 上 ldd 的缩进与字段分隔符，保留未知依赖的失败路径。
string(CONCAT dependencies "\tlibggml-base.so.1 => not found\n" "\tlibcublasLt.so.12\t=>\tnot found\n"
              "  libcuda.so.1 => not found\n" "\tlibunexpected.so.1 => not found\n"
              "\tlibc.so.6 => /lib/libc.so.6 (0x7f00)\n")
aoidos_sdk_unresolved_linux_dependencies(cuda_missing libggml-cuda.so "${dependencies}")
if(NOT cuda_missing STREQUAL "libunexpected.so.1")
  message(FATAL_ERROR "CUDA 动态依赖门禁结果异常 ${cuda_missing}")
endif()
aoidos_sdk_unresolved_linux_dependencies(other_missing libggml-vulkan.so "${dependencies}")
if(NOT other_missing STREQUAL "libggml-base.so.1;libcublasLt.so.12;libcuda.so.1;libunexpected.so.1")
  message(FATAL_ERROR "常规动态库依赖门禁结果异常 ${other_missing}")
endif()
