cmake_minimum_required(VERSION 3.24)
project(
  aoidos_ffmpeg_bridge
  VERSION 0.1.0
  LANGUAGES C)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

if(NOT AOIDOS_MEDIA_PREFIX)
  message(FATAL_ERROR "必须指定 -DAOIDOS_MEDIA_PREFIX=<ffmpeg-install-prefix>")
endif()

add_library(aoidos_ffmpeg_bridge SHARED src/aoidos_ffmpeg_bridge.c)

target_compile_definitions(aoidos_ffmpeg_bridge PRIVATE AOIDOS_MEDIA_BRIDGE_EXPORTS)
target_include_directories(
  aoidos_ffmpeg_bridge
  PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/include"
  PRIVATE "${AOIDOS_MEDIA_PREFIX}/include")

if(MSVC)
  target_compile_options(aoidos_ffmpeg_bridge PRIVATE /W4 /utf-8)
else()
  target_compile_options(aoidos_ffmpeg_bridge PRIVATE -Wall -Wextra -fvisibility=hidden)
endif()

find_library(
  AVFORMAT_LIB
  NAMES avformat
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  AVCODEC_LIB
  NAMES avcodec
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  AVUTIL_LIB
  NAMES avutil
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  SWSCALE_LIB
  NAMES swscale
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)
find_library(
  SWRESAMPLE_LIB
  NAMES swresample
  PATHS "${AOIDOS_MEDIA_PREFIX}/lib" "${AOIDOS_MEDIA_PREFIX}/bin"
  NO_DEFAULT_PATH REQUIRED)

target_link_libraries(aoidos_ffmpeg_bridge PRIVATE "${AVFORMAT_LIB}" "${AVCODEC_LIB}" "${AVUTIL_LIB}" "${SWSCALE_LIB}"
                                                   "${SWRESAMPLE_LIB}")

if(APPLE)
  set_target_properties(
    aoidos_ffmpeg_bridge
    PROPERTIES MACOSX_RPATH ON
               INSTALL_NAME_DIR "@rpath"
               BUILD_WITH_INSTALL_NAME_DIR ON
               INSTALL_RPATH "@loader_path"
               BUILD_WITH_INSTALL_RPATH ON)
elseif(UNIX)
  set_target_properties(aoidos_ffmpeg_bridge PROPERTIES INSTALL_RPATH "$ORIGIN" BUILD_WITH_INSTALL_RPATH ON)
endif()

install(
  TARGETS aoidos_ffmpeg_bridge
  RUNTIME DESTINATION bin
  LIBRARY DESTINATION lib
  ARCHIVE DESTINATION lib)
install(FILES include/aoidos_ffmpeg_bridge.h DESTINATION include)
