cmake_minimum_required(VERSION 3.24)
include("${CMAKE_CURRENT_LIST_DIR}/common.cmake")

if(NOT EXISTS "${STAGE}/THIRD_PARTY_LICENSES/README.md")
  message(FATAL_ERROR "安装树缺少第三方许可文件 ${STAGE}")
endif()

if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
  file(
    GLOB_RECURSE binaries
    LIST_DIRECTORIES false
    "${STAGE}/*.dylib" "${STAGE}/*.so")
  if(PACKAGE MATCHES "^(asr|llm)-worker$")
    list(APPEND binaries "${STAGE}/bin/aoidos-${PACKAGE}")
  endif()
  if(NOT binaries AND NOT PACKAGE MATCHES "^(dav1d|silero-vad)$")
    message(FATAL_ERROR "${PACKAGE} 缺少 macOS 运行时产物")
  endif()
  foreach(binary IN LISTS binaries)
    if(IS_SYMLINK "${binary}")
      continue()
    endif()
    execute_process(
      COMMAND lipo -archs "${binary}"
      OUTPUT_VARIABLE arch
      OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
    execute_process(COMMAND vtool -show-build "${binary}" OUTPUT_VARIABLE versions COMMAND_ERROR_IS_FATAL ANY)
    string(REGEX MATCH "[ \t](minos|version)[ \t]+([0-9]+[.][0-9]+([.][0-9]+)?)" minimum "${versions}")
    if(NOT arch STREQUAL "arm64"
       OR NOT minimum
       OR CMAKE_MATCH_2 VERSION_GREATER AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET)
      message(FATAL_ERROR "${binary} 未通过 macOS ${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET} arm64 部署检查")
    endif()
  endforeach()
endif()

set(base "aoidos-sdk-${PACKAGE}-${AOIDOS_SDK_TARGET}")
if(AOIDOS_SDK_TARGET STREQUAL "win-x64")
  set(extension zip)
  set(options cf --format=zip)
else()
  set(extension tar.gz)
  set(options czf --format=gnutar)
endif()
list(POP_FRONT options mode)

string(RANDOM LENGTH 12 suffix)
set(work "${DIST}/.package-${base}-${suffix}")
file(MAKE_DIRECTORY "${work}/${base}")
# 归档的顶层目录使用包名。尽量用硬链接准备归档树，避免复制大型运行库。
file(
  GLOB_RECURSE entries
  LIST_DIRECTORIES true
  RELATIVE "${STAGE}"
  "${STAGE}/*")
foreach(entry IN LISTS entries)
  set(source "${STAGE}/${entry}")
  set(destination "${work}/${base}/${entry}")
  if(IS_SYMLINK "${source}")
    file(READ_SYMLINK "${source}" link_target)
    file(CREATE_LINK "${link_target}" "${destination}" SYMBOLIC)
  elseif(IS_DIRECTORY "${source}")
    file(MAKE_DIRECTORY "${destination}")
  else()
    file(CREATE_LINK "${source}" "${destination}" COPY_ON_ERROR)
  endif()
endforeach()
set(archive "${base}.${extension}")
execute_process(
  COMMAND "${CMAKE_COMMAND}" -E tar "${mode}" "${archive}" ${options} "${base}"
  WORKING_DIRECTORY "${work}"
  RESULT_VARIABLE result)
if(result EQUAL 0)
  file(RENAME "${work}/${archive}" "${DIST}/${archive}" RESULT result)
endif()
file(REMOVE_RECURSE "${work}")
if(NOT result STREQUAL "0")
  message(FATAL_ERROR "归档 ${archive} 失败 ${result}")
endif()
