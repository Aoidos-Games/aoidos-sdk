# 使用锁定源码自带 configure/Make 构建 FFmpeg；Windows configure 由 MSYS Bash 驱动。
if(NOT DEFINED PHASE)
  set(PHASE configure)
endif()
if(NOT DEFINED BINARY_DIR OR NOT DEFINED PLATFORM)
  message(FATAL_ERROR "ffmpeg-build.cmake requires BINARY_DIR and PLATFORM")
endif()
if(NOT DEFINED JOBS)
  set(JOBS 4)
endif()
if(DEFINED FFMPEG_FLAGS)
  string(REPLACE "|" ";" FFMPEG_FLAGS "${FFMPEG_FLAGS}")
endif()
if(PLATFORM STREQUAL "macos-arm64")
  set(ENV{MACOSX_DEPLOYMENT_TARGET} "14.0")
endif()

if(PLATFORM STREQUAL "win-x64")
  set(_msys_bin "C:/msys64/usr/bin")
  if(EXISTS "${_msys_bin}/bash.exe")
    set(_bash "${_msys_bin}/bash.exe")
    set(_make "${_msys_bin}/make.exe")
  else()
    find_program(_bash NAMES bash bash.exe REQUIRED)
    find_program(_make NAMES make make.exe REQUIRED)
  endif()
  set(ENV{CC} "")
  set(ENV{CXX} "")
  set(ENV{CL} "")
  if(DEFINED ENV{PATH})
    cmake_path(CONVERT "$ENV{PATH}" TO_CMAKE_PATH_LIST _paths NORMALIZE)
    set(_filtered_paths)
    foreach(_path IN LISTS _paths)
      string(TOLOWER "${_path}" _path_lower)
      if(NOT _path_lower MATCHES "git[/\\\\]usr[/\\\\]bin/?$")
        list(APPEND _filtered_paths "${_path}")
      endif()
    endforeach()
    if(EXISTS "${_msys_bin}")
      list(APPEND _filtered_paths "${_msys_bin}")
    endif()
    cmake_path(CONVERT "${_filtered_paths}" TO_NATIVE_PATH_LIST _native_path NORMALIZE)
    set(ENV{PATH} "${_native_path}")
  endif()
  set(ENV{MSYS2_ENV_CONV_EXCL} "PKG_CONFIG_PATH;PKG_CONFIG_LIBDIR")
  if(PHASE STREQUAL "configure")
    find_program(_pkg_config NAMES pkg-config.exe pkg-config REQUIRED)
    get_filename_component(_pkg_dir "${_pkg_config}" DIRECTORY)
    set(ENV{PATH} "${_pkg_dir};$ENV{PATH}")
    if(NOT DEFINED SOURCE_DIR)
      message(FATAL_ERROR "FFmpeg configure requires SOURCE_DIR")
    endif()
    execute_process(
      COMMAND "${_bash}" "${SOURCE_DIR}/configure" --pkg-config=pkg-config.exe ${FFMPEG_FLAGS}
      WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT
      RESULT_VARIABLE _result)
  else()
    if(PHASE STREQUAL "build")
      execute_process(
        COMMAND "${_make}" -j "${JOBS}"
        RESULT_VARIABLE _result
        WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT)
    elseif(PHASE STREQUAL "install")
      execute_process(
        COMMAND "${_make}" install
        RESULT_VARIABLE _result
        WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT)
    endif()
  endif()
else()
  if(PHASE STREQUAL "configure")
    if(NOT DEFINED SOURCE_DIR)
      message(FATAL_ERROR "FFmpeg configure requires SOURCE_DIR")
    endif()
    execute_process(
      COMMAND "${SOURCE_DIR}/configure" ${FFMPEG_FLAGS}
      WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT
      RESULT_VARIABLE _result)
  elseif(PHASE STREQUAL "build")
    execute_process(
      COMMAND make -j "${JOBS}"
      RESULT_VARIABLE _result
      WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT)
  elseif(PHASE STREQUAL "install")
    execute_process(
      COMMAND make install
      RESULT_VARIABLE _result
      WORKING_DIRECTORY "${BINARY_DIR}" COMMAND_ECHO STDOUT)
  endif()
endif()

if(NOT DEFINED _result OR NOT _result EQUAL 0)
  if(PHASE STREQUAL "configure" AND EXISTS "${BINARY_DIR}/ffbuild/config.log")
    file(STRINGS "${BINARY_DIR}/ffbuild/config.log" _config_log)
    list(LENGTH _config_log _log_length)
    if(_log_length GREATER 60)
      math(EXPR _log_start "${_log_length} - 60")
      list(SUBLIST _config_log ${_log_start} 60 _config_log)
    endif()
    string(JOIN "\n" _log_text ${_config_log})
    message(STATUS "FFmpeg config.log tail:\n${_log_text}")
  endif()
  message(FATAL_ERROR "FFmpeg ${PHASE} failed with exit code ${_result}")
endif()
