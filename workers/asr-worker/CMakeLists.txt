cmake_minimum_required(VERSION 3.24)
include("../common/sdk-version.cmake")
project(
  aoidos_asr_worker
  VERSION "${AOIDOS_SDK_VERSION}"
  LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(AOIDOS_ENABLE_WHISPER "链接独立安装的 whisper.cpp 推理引擎" OFF)
set(AOIDOS_WHISPER_PREFIX
    ""
    CACHE PATH "已安装 whisper-cpp 组件的根目录")

add_executable(aoidos-asr-worker src/main.cpp)
target_compile_definitions(aoidos-asr-worker PRIVATE AOIDOS_SDK_VERSION="${AOIDOS_SDK_VERSION}")
target_include_directories(aoidos-asr-worker PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../common")
target_compile_options(aoidos-asr-worker PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)

if(AOIDOS_ENABLE_WHISPER)
  if(NOT IS_DIRECTORY "${AOIDOS_WHISPER_PREFIX}/lib/cmake/whisper")
    message(FATAL_ERROR "必须提供独立安装树 AOIDOS_WHISPER_PREFIX，缺少 whisper CMake package")
  endif()
  # whisper-config.cmake 以该变量定位同一安装树中的 GGML，禁止依赖宿主环境。
  set(LLAMA_LIB_DIR "${AOIDOS_WHISPER_PREFIX}/lib")
  set(ggml_DIR "${AOIDOS_WHISPER_PREFIX}/lib/cmake/ggml")
  find_package(whisper CONFIG REQUIRED PATHS "${AOIDOS_WHISPER_PREFIX}/lib/cmake/whisper" NO_DEFAULT_PATH)
  get_target_property(_ggml_imported ggml::ggml IMPORTED_LOCATION)
  if(NOT _ggml_imported)
    get_target_property(_ggml_imported ggml::ggml IMPORTED_LOCATION_RELEASE)
  endif()
  cmake_path(IS_PREFIX AOIDOS_WHISPER_PREFIX "${_ggml_imported}" NORMALIZE _ggml_in_prefix)
  if(NOT _ggml_in_prefix)
    message(FATAL_ERROR "whisper 解析到了安装树以外的 GGML：${_ggml_imported}")
  endif()
  target_link_libraries(aoidos-asr-worker PRIVATE whisper)
  target_compile_definitions(aoidos-asr-worker PRIVATE AOIDOS_WITH_WHISPER=1)
endif()

if(AOIDOS_WORKER_RUNTIME_DIRS)
  add_executable(aoidos-worker-smoke-frames "../common/worker-smoke-frames.cpp")
  add_custom_target(
    aoidos-worker-smoke ALL
    COMMAND
      ${CMAKE_COMMAND} "-DAOIDOS_WORKER=$<TARGET_FILE:aoidos-asr-worker>" "-DAOIDOS_WORKER_KIND=asr"
      "-DAOIDOS_WORKER_VERSION=${AOIDOS_SDK_VERSION}" "-DAOIDOS_WORKER_RUNTIME_DIRS=${AOIDOS_WORKER_RUNTIME_DIRS}"
      "-DAOIDOS_WORKER_PLUGIN_DIR=${AOIDOS_WORKER_PLUGIN_DIR}"
      "-DAOIDOS_SMOKE_HELPER=$<TARGET_FILE:aoidos-worker-smoke-frames>" "-DAOIDOS_SMOKE_DIR=${CMAKE_CURRENT_BINARY_DIR}"
      -P "${CMAKE_CURRENT_SOURCE_DIR}/../common/worker-smoke.cmake"
    DEPENDS aoidos-asr-worker aoidos-worker-smoke-frames
    VERBATIM)
endif()

if(UNIX AND NOT APPLE)
  set_target_properties(aoidos-asr-worker PROPERTIES INSTALL_RPATH "$ORIGIN:$ORIGIN/../lib")
elseif(APPLE)
  set_target_properties(aoidos-asr-worker PROPERTIES INSTALL_RPATH "@loader_path;@loader_path/../lib")
endif()

install(TARGETS aoidos-asr-worker RUNTIME DESTINATION bin)
