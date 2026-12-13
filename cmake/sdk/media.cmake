# 媒体 SDK superbuild：组件使用独立源码、构建目录和安装前缀。
include(ExternalProject)
include("${AOIDOS_SDK_ROOT}/cmake/sdk/common.cmake")

set(_media_root "${AOIDOS_SDK_OUT}/media/${AOIDOS_SDK_TARGET}")
set(_media_stage_root "${AOIDOS_SDK_OUT}/stages/media/${AOIDOS_SDK_TARGET}")
set(_media_meson_command meson)
if(DEFINED ENV{AOIDOS_SDK_MESON})
  set(_media_meson_command "$ENV{AOIDOS_SDK_MESON}")
endif()
set(_media_jobs "${CMAKE_HOST_SYSTEM_INFORMATION_PROCESSOR_COUNT}")
if(NOT _media_jobs OR _media_jobs LESS 1)
  set(_media_jobs 4)
endif()
cmake_host_system_information(RESULT _media_jobs QUERY NUMBER_OF_LOGICAL_CORES)
set(_media_common_args)
set(_media_deployment_environment)
if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
  set(_media_deployment_environment "MACOSX_DEPLOYMENT_TARGET=${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET}")
  list(APPEND _media_common_args "-DCMAKE_OSX_ARCHITECTURES=arm64"
       "-DCMAKE_OSX_DEPLOYMENT_TARGET=${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET}")
endif()

function(_media_get_source name out_source out_target)
  aoidos_sdk_source("${name}" _src _source_target)
  set(${out_source}
      "${_src}"
      PARENT_SCOPE)
  set(${out_target}
      "${_source_target}"
      PARENT_SCOPE)
endfunction()

function(_media_meson name source install options source_target)
  set(_dependencies "${source_target}")
  set(_prefixes)
  foreach(_dep IN LISTS ARGN)
    list(APPEND _dependencies "media-${_dep}")
    list(APPEND _prefixes "${_media_root}/components/${_dep}/install/lib/pkgconfig")
    list(APPEND _prefixes "${_media_root}/components/${_dep}/install/lib64/pkgconfig")
  endforeach()
  cmake_path(CONVERT "${_prefixes}" TO_NATIVE_PATH_LIST _pkg_path NORMALIZE)
  string(REPLACE ";" "|" _pkg_path "${_pkg_path}")
  set(_args ${options})
  if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
    set(_env "MACOSX_DEPLOYMENT_TARGET=${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET}")
  else()
    set(_env)
  endif()
  ExternalProject_Add(
    "media-${name}"
    LIST_SEPARATOR "|"
    DEPENDS ${_dependencies}
    PREFIX "${_media_root}/ep/${name}"
    SOURCE_DIR "${source}"
    BINARY_DIR "${_media_root}/components/${name}/build"
    INSTALL_DIR "${install}"
    DOWNLOAD_COMMAND ""
    UPDATE_COMMAND ""
    PATCH_COMMAND ""
    CONFIGURE_COMMAND
      "${CMAKE_COMMAND}" -E env ${_env} "PKG_CONFIG_PATH=${_pkg_path}" "${_media_meson_command}" setup <BINARY_DIR>
      <SOURCE_DIR> "--prefix=${install}" --buildtype=release --default-library=shared --libdir=lib ${_args}
    BUILD_COMMAND "${CMAKE_COMMAND}" -E env ${_env} "${_media_meson_command}" compile -C <BINARY_DIR> -j
                  "${_media_jobs}"
    INSTALL_COMMAND "${CMAKE_COMMAND}" -E env ${_env} "${_media_meson_command}" install -C <BINARY_DIR>
    USES_TERMINAL_CONFIGURE TRUE
    USES_TERMINAL_BUILD TRUE)
endfunction()

function(_media_component_package name stage license_components)
  string(REPLACE ";" "|" _license_components "${license_components}")
  if(name STREQUAL "libass")
    set(_runtime_dependencies "harfbuzz|freetype|fribidi")
  elseif(name STREQUAL "harfbuzz")
    set(_runtime_dependencies freetype)
  elseif(name STREQUAL "media-bridge")
    set(_runtime_dependencies ffmpeg)
  else()
    set(_runtime_dependencies)
  endif()
  set(_script_args
      "-DAOIDOS_SDK_ROOT=${AOIDOS_SDK_ROOT}"
      "-DAOIDOS_SDK_CACHE=${AOIDOS_SDK_CACHE}"
      "-DAOIDOS_SDK_TARGET=${AOIDOS_SDK_TARGET}"
      "-DAOIDOS_SDK_OUT=${AOIDOS_SDK_OUT}"
      "-DMEDIA_COMPONENT=${name}"
      "-DMEDIA_SOURCE=${_media_root}/components/${name}/install"
      "-DMEDIA_STAGE=${stage}"
      "-DMEDIA_LICENSES=${_license_components}"
      "-DMEDIA_RUNTIME_DEPS=${_runtime_dependencies}")
  add_custom_target(
    "media-stage-${name}"
    COMMAND "${CMAKE_COMMAND}" ${_script_args} -P "${CMAKE_CURRENT_LIST_DIR}/stage-media-component.cmake"
    BYPRODUCTS "${stage}"
    VERBATIM)
  aoidos_sdk_archive("media-component-package-${name}" "${name}" "${stage}")
  add_dependencies("media-stage-${name}" "media-${name}")
  add_dependencies("media-component-package-${name}" "media-stage-${name}")
endfunction()

# dav1d 是 LGPL FFmpeg 内部静态依赖，同时也提供独立开发包。
_media_get_source(dav1d _dav1d_src _dav1d_sources)
set(_dav1d_install "${_media_root}/components/dav1d/install")
set(_dav1d_meson_args -Dbitdepths=8,16 -Denable_asm=true -Denable_tools=false -Denable_tests=false)
if(AOIDOS_SDK_TARGET STREQUAL "win-x64")
  list(APPEND _dav1d_meson_args -Db_vscrt=mt)
endif()
ExternalProject_Add(
  media-dav1d
  DEPENDS "${_dav1d_sources}"
  PREFIX "${_media_root}/ep/dav1d"
  SOURCE_DIR "${_dav1d_src}"
  BINARY_DIR "${_media_root}/components/dav1d/build"
  INSTALL_DIR "${_dav1d_install}"
  DOWNLOAD_COMMAND ""
  UPDATE_COMMAND ""
  PATCH_COMMAND ""
  CONFIGURE_COMMAND
    "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "${_media_meson_command}" setup <BINARY_DIR> <SOURCE_DIR>
    "--prefix=${_dav1d_install}" --buildtype=release --default-library=static --libdir=lib ${_dav1d_meson_args}
  BUILD_COMMAND "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "${_media_meson_command}" compile -C
                <BINARY_DIR> -j "${_media_jobs}"
  INSTALL_COMMAND "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "${_media_meson_command}" install -C
                  <BINARY_DIR>
  COMMAND "${CMAKE_COMMAND}" "-DDAV1D_INSTALL=${_dav1d_install}" -P "${CMAKE_CURRENT_LIST_DIR}/finish-dav1d.cmake"
  USES_TERMINAL_CONFIGURE TRUE
  USES_TERMINAL_BUILD TRUE)

# FFmpeg configure 参数与旧构建入口保持一致；仅允许 LGPL 动态库。
_media_get_source(ffmpeg _ffmpeg_src _ffmpeg_sources)
set(_ffmpeg_install "${_media_root}/components/ffmpeg/install")
set(_ffmpeg_pkg_config_path "${_dav1d_install}/lib/pkgconfig")
set(_ffmpeg_flags
    "--prefix=${_ffmpeg_install}"
    --disable-static
    --enable-shared
    --enable-libdav1d
    --pkg-config-flags=--static
    --disable-programs
    --disable-doc
    --disable-debug
    --disable-avdevice
    --disable-postproc
    --disable-encoders
    --disable-muxers
    --disable-devices
    --disable-network
    --disable-bzlib
    --enable-protocol=file
    --enable-demuxer=matroska,mov,mp4,m4a,mpegts,flv,avi,ogg,wav,flac,mp3,aac,srt,ass,webvtt
    --enable-decoder=h264,hevc,av1,libdav1d,vp9,vp8,mpeg2video,aac,ac3,eac3,mp3,opus,vorbis,flac,pcm_s16le,pcm_f32le,subrip,ass,webvtt
    --enable-parser=h264,hevc,av1,vp9,aac,ac3,opus,flac,mpegaudio
    --enable-bsf=h264_mp4toannexb,hevc_mp4toannexb,aac_adtstoasc
    --enable-swscale
    --enable-swresample
    --enable-avfilter
    --enable-filter=aresample,aformat,scale,format)
if(AOIDOS_SDK_TARGET STREQUAL "linux-x64")
  list(APPEND _ffmpeg_flags --enable-vaapi --enable-vulkan "--extra-ldflags=-Wl,-rpath,$$ORIGIN")
elseif(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
  list(APPEND _ffmpeg_flags --arch=arm64 --enable-videotoolbox "--extra-ldflags=-Wl,-rpath,@loader_path")
else()
  list(APPEND _ffmpeg_flags --toolchain=msvc --enable-d3d11va --enable-dxva2)
endif()
string(JOIN "|" _ffmpeg_flags_flat ${_ffmpeg_flags})
ExternalProject_Add(
  media-ffmpeg
  DEPENDS "${_ffmpeg_sources}" media-dav1d
  PREFIX "${_media_root}/ep/ffmpeg"
  SOURCE_DIR "${_ffmpeg_src}"
  BINARY_DIR "${_media_root}/components/ffmpeg/build"
  INSTALL_DIR "${_ffmpeg_install}"
  DOWNLOAD_COMMAND ""
  UPDATE_COMMAND ""
  PATCH_COMMAND ""
  CONFIGURE_COMMAND
    "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "PKG_CONFIG_PATH=${_ffmpeg_pkg_config_path}"
    "${CMAKE_COMMAND}" -DSOURCE_DIR=<SOURCE_DIR> -DBINARY_DIR=<BINARY_DIR> -DINSTALL_DIR=${_ffmpeg_install}
    -DPLATFORM=${AOIDOS_SDK_TARGET} -DJOBS=${_media_jobs} "-DFFMPEG_FLAGS=${_ffmpeg_flags_flat}" -P
    "${CMAKE_CURRENT_LIST_DIR}/ffmpeg-build.cmake"
  BUILD_COMMAND "${CMAKE_COMMAND}" -DPHASE=build -DBINARY_DIR=<BINARY_DIR> -DPLATFORM=${AOIDOS_SDK_TARGET}
                -DJOBS=${_media_jobs} -P "${CMAKE_CURRENT_LIST_DIR}/ffmpeg-build.cmake"
  INSTALL_COMMAND "${CMAKE_COMMAND}" -DPHASE=install -DBINARY_DIR=<BINARY_DIR> -DPLATFORM=${AOIDOS_SDK_TARGET}
                  -DJOBS=${_media_jobs} -P "${CMAKE_CURRENT_LIST_DIR}/ffmpeg-build.cmake"
  USES_TERMINAL_CONFIGURE TRUE
  USES_TERMINAL_BUILD TRUE)

# 文本栈保留独立安装树与实际 pkg-config 依赖关系。
_media_get_source(fribidi _fribidi_src _fribidi_sources)
set(_fribidi_install "${_media_root}/components/fribidi/install")
_media_meson(fribidi "${_fribidi_src}" "${_fribidi_install}" "-Ddocs=false;-Dbin=false;-Dtests=false"
             "${_fribidi_sources}")

_media_get_source(freetype _freetype_src _freetype_sources)
set(_freetype_install "${_media_root}/components/freetype/install")
ExternalProject_Add(
  media-freetype
  DEPENDS "${_freetype_sources}"
  PREFIX "${_media_root}/ep/freetype"
  SOURCE_DIR "${_freetype_src}"
  BINARY_DIR "${_media_root}/components/freetype/build"
  INSTALL_DIR "${_freetype_install}"
  DOWNLOAD_COMMAND ""
  UPDATE_COMMAND ""
  PATCH_COMMAND ""
  CONFIGURE_COMMAND
    "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "${CMAKE_COMMAND}" -S <SOURCE_DIR> -B <BINARY_DIR> -G
    "${CMAKE_GENERATOR}" -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=${_freetype_install}"
    -DCMAKE_INSTALL_LIBDIR=lib -DBUILD_SHARED_LIBS=ON -DFT_DISABLE_HARFBUZZ=ON -DFT_DISABLE_BZIP2=ON
    -DFT_DISABLE_BROTLI=ON ${_media_common_args}
  BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel "${_media_jobs}"
  INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
  USES_TERMINAL_BUILD TRUE)

_media_get_source(harfbuzz _harfbuzz_src _harfbuzz_sources)
set(_harfbuzz_install "${_media_root}/components/harfbuzz/install")
_media_meson(
  harfbuzz "${_harfbuzz_src}" "${_harfbuzz_install}"
  "-Dcpp_std=c++14;-Dtests=disabled;-Ddocs=disabled;-Dbenchmark=disabled;-Dutilities=disabled" "${_harfbuzz_sources}"
  freetype)
_media_get_source(libass _libass_src _libass_sources)
set(_libass_install "${_media_root}/components/libass/install")
set(_libass_args -Dtest=disabled -Dcompare=disabled -Dprofile=disabled -Dfuzz=disabled -Dcheckasm=disabled
                 -Dlibunibreak=disabled)
if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
  list(APPEND _libass_args -Dfontconfig=disabled -Dcoretext=enabled)
elseif(AOIDOS_SDK_TARGET STREQUAL "win-x64")
  list(APPEND _libass_args -Dfontconfig=disabled -Ddirectwrite=enabled)
else()
  list(APPEND _libass_args -Dfontconfig=enabled)
endif()
_media_meson(
  libass
  "${_libass_src}"
  "${_libass_install}"
  "${_libass_args}"
  "${_libass_sources}"
  fribidi
  freetype
  harfbuzz)

# C99 桥接库单独安装并作为独立 SDK 组件发布。
set(_bridge_install "${_media_root}/components/media-bridge/install")
ExternalProject_Add(
  media-media-bridge
  DEPENDS media-ffmpeg
  PREFIX "${_media_root}/ep/media-bridge"
  SOURCE_DIR "${AOIDOS_SDK_ROOT}/media-bridge"
  BINARY_DIR "${_media_root}/components/media-bridge/build"
  INSTALL_DIR "${_bridge_install}"
  DOWNLOAD_COMMAND ""
  UPDATE_COMMAND ""
  PATCH_COMMAND ""
  CONFIGURE_COMMAND
    "${CMAKE_COMMAND}" -E env ${_media_deployment_environment} "${CMAKE_COMMAND}" -S <SOURCE_DIR> -B <BINARY_DIR> -G
    "${CMAKE_GENERATOR}" -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=${_bridge_install}"
    "-DAOIDOS_MEDIA_PREFIX=${_ffmpeg_install}" ${_media_common_args}
  BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel "${_media_jobs}"
  INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
  USES_TERMINAL_BUILD TRUE)

foreach(
  _name
  ffmpeg
  dav1d
  libass
  freetype
  harfbuzz
  fribidi
  media-bridge)
  set(_component_stage "${AOIDOS_SDK_OUT}/stages/components/${_name}/${AOIDOS_SDK_TARGET}")
  if(_name STREQUAL "ffmpeg")
    set(_licenses ffmpeg dav1d)
  elseif(_name STREQUAL "media-bridge")
    set(_licenses)
  else()
    set(_licenses "${_name}")
  endif()
  _media_component_package("${_name}" "${_component_stage}" "${_licenses}")
endforeach()

# 从实际归档重建消费方前缀并验证运行时，无需生成第二份组合归档。
add_custom_target(
  media-assemble
  COMMAND
    "${CMAKE_COMMAND}" "-DAOIDOS_SDK_ROOT=${AOIDOS_SDK_ROOT}" "-DAOIDOS_SDK_CACHE=${AOIDOS_SDK_CACHE}"
    "-DAOIDOS_SDK_TARGET=${AOIDOS_SDK_TARGET}" "-DAOIDOS_SDK_OUT=${AOIDOS_SDK_OUT}"
    "-DAOIDOS_SDK_DIST=${AOIDOS_SDK_DIST}" "-DMEDIA_STAGE=${_media_stage_root}" -P
    "${CMAKE_CURRENT_LIST_DIR}/stage-media.cmake"
  BYPRODUCTS "${_media_stage_root}"
  VERBATIM)
add_dependencies(media-assemble media-components)
