cmake_minimum_required(VERSION 3.24)
project(aoidos_media_smoke LANGUAGES C)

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
find_library(
  ASS_LIBRARY
  NAMES ass
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  BRIDGE_LIBRARY
  NAMES aoidos_ffmpeg_bridge
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
add_executable(aoidos-media-smoke main.c)
target_include_directories(aoidos-media-smoke PRIVATE "${AOIDOS_MEDIA_PREFIX}/include")
target_link_libraries(aoidos-media-smoke PRIVATE "${BRIDGE_LIBRARY}" "${AVCODEC_LIBRARY}" "${AVUTIL_LIBRARY}"
                                                 "${ASS_LIBRARY}")
set_target_properties(aoidos-media-smoke PROPERTIES RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/bin")
