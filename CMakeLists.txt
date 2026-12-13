cmake_minimum_required(VERSION 3.24)
project(aoidos_sdk LANGUAGES NONE)

# SDK 生产使用各平台的原生工具链，顶层只管理依赖、安装树与归档。
set(AOIDOS_SDK_ROOT "${CMAKE_CURRENT_SOURCE_DIR}")
set(AOIDOS_SDK_OUT
    "${CMAKE_CURRENT_BINARY_DIR}/out"
    CACHE PATH "SDK 安装树目录")
set(AOIDOS_SDK_CACHE
    "${CMAKE_CURRENT_BINARY_DIR}/cache"
    CACHE PATH "上游源码与权重缓存目录")
set(AOIDOS_SDK_DIST
    "${CMAKE_CURRENT_BINARY_DIR}/dist"
    CACHE PATH "SDK 归档目录")
option(AOIDOS_SDK_REQUIRE_GPU "要求标准 SDK 归档包含平台 GPU 后端" ON)
option(AOIDOS_SDK_INCLUDE_CUDA "额外构建 Linux CUDA 插件" OFF)
option(AOIDOS_SDK_STANDALONE_GGML "仅构建 GGML 的检查和发布使用上游 GGML 子项目" OFF)

include(cmake/sdk/platform.cmake)
include(cmake/sdk/common.cmake)
include(cmake/sdk/package.cmake)
include(cmake/sdk/media.cmake)
include(cmake/sdk/workers.cmake)

add_custom_target(
  sdk-check
  COMMAND "${CMAKE_COMMAND}" -P "${AOIDOS_SDK_ROOT}/cmake/sdk/check-compliance.cmake"
  COMMAND "${CMAKE_COMMAND}" -P "${AOIDOS_SDK_ROOT}/cmake/sdk/test-manifest.cmake"
  COMMAND "${CMAKE_COMMAND}" -P "${AOIDOS_SDK_ROOT}/cmake/sdk/test-runtime.cmake"
  WORKING_DIRECTORY "${AOIDOS_SDK_ROOT}"
  VERBATIM)

add_custom_target(media-components)
foreach(
  component
  ffmpeg
  dav1d
  libass
  harfbuzz
  freetype
  fribidi
  media-bridge)
  add_dependencies(media-components "media-component-package-${component}")
endforeach()
add_custom_target(worker-components)
add_dependencies(worker-components whisper-cpp-sdk llama-cpp-sdk silero-vad-sdk)

add_custom_target(sdk ALL)
add_dependencies(
  sdk
  sdk-check
  media-components
  worker-components
  ggml-sdk
  asr-worker-sdk
  llm-worker-sdk)
if(AOIDOS_SDK_INCLUDE_CUDA)
  add_dependencies(sdk ggml-cuda-sdk)
endif()
