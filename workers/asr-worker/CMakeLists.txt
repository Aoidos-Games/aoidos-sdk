cmake_minimum_required(VERSION 3.24)
project(aoidos_asr_worker VERSION 0.1.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(AOIDOS_ENABLE_WHISPER "启用 whisper.cpp 推理引擎链接（需提供 WHISPER_SRC_DIR）" OFF)

add_executable(aoidos-asr-worker src/main.cpp)
target_include_directories(aoidos-asr-worker PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../common")
target_compile_options(aoidos-asr-worker PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)

if(AOIDOS_ENABLE_WHISPER)
  if(NOT DEFINED WHISPER_SRC_DIR OR NOT EXISTS "${WHISPER_SRC_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "开启 AOIDOS_ENABLE_WHISPER 时必须通过 -DWHISPER_SRC_DIR 指定 whisper.cpp 源码目录")
  endif()
  set(BUILD_SHARED_LIBS ON CACHE BOOL "" FORCE)
  set(GGML_BACKEND_DL ON CACHE BOOL "" FORCE)
  set(GGML_CPU_ALL_VARIANTS ON CACHE BOOL "" FORCE)
  set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
  set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
  add_subdirectory("${WHISPER_SRC_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/whisper-cpp")
  target_link_libraries(aoidos-asr-worker PRIVATE whisper ggml)
  target_compile_definitions(aoidos-asr-worker PRIVATE AOIDOS_WITH_WHISPER=1)
endif()

if(UNIX AND NOT APPLE)
  set_target_properties(aoidos-asr-worker PROPERTIES INSTALL_RPATH "$ORIGIN:$ORIGIN/../lib")
elseif(APPLE)
  set_target_properties(aoidos-asr-worker PROPERTIES INSTALL_RPATH "@loader_path;@loader_path/../lib")
endif()

install(TARGETS aoidos-asr-worker RUNTIME DESTINATION bin)
