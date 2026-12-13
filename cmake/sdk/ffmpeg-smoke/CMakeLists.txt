cmake_minimum_required(VERSION 3.24)
project(aoidos_ffmpeg_lgpl_smoke LANGUAGES C)

if(NOT AOIDOS_MEDIA_PREFIX)
  message(FATAL_ERROR "AOIDOS_MEDIA_PREFIX is required")
endif()
find_library(
  AVCODEC_LIBRARY
  NAMES avcodec
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  AVUTIL_LIBRARY
  NAMES avutil
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
add_executable(aoidos-ffmpeg-lgpl-smoke main.c)
target_include_directories(aoidos-ffmpeg-lgpl-smoke PRIVATE "${AOIDOS_MEDIA_PREFIX}/include")
target_link_libraries(aoidos-ffmpeg-lgpl-smoke PRIVATE "${AVCODEC_LIBRARY}" "${AVUTIL_LIBRARY}")
set_target_properties(aoidos-ffmpeg-lgpl-smoke PROPERTIES RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/bin")
