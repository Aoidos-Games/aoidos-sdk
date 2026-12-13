string(TOLOWER "${CMAKE_HOST_SYSTEM_PROCESSOR}" host_arch)
if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin" AND host_arch STREQUAL "arm64")
  set(host_target macos-arm64)
elseif(host_arch MATCHES "^(amd64|x86_64)$" AND CMAKE_HOST_SYSTEM_NAME STREQUAL "Windows")
  set(host_target win-x64)
elseif(host_arch MATCHES "^(amd64|x86_64)$" AND CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux")
  set(host_target linux-x64)
else()
  message(FATAL_ERROR "不支持的 SDK 构建主机 ${CMAKE_HOST_SYSTEM_NAME}/${CMAKE_HOST_SYSTEM_PROCESSOR}")
endif()

set(AOIDOS_SDK_TARGET
    "${host_target}"
    CACHE STRING "SDK 平台")
set_property(CACHE AOIDOS_SDK_TARGET PROPERTY STRINGS win-x64 linux-x64 macos-arm64)
if(NOT AOIDOS_SDK_TARGET STREQUAL host_target)
  message(FATAL_ERROR "SDK 平台 ${AOIDOS_SDK_TARGET} 需要原生构建主机，当前为 ${host_target}")
endif()
if(AOIDOS_SDK_INCLUDE_CUDA AND NOT AOIDOS_SDK_TARGET STREQUAL "linux-x64")
  message(FATAL_ERROR "独立 CUDA 插件仅支持 linux-x64")
endif()

message(STATUS "Aoidos SDK ${AOIDOS_SDK_TARGET} 将归档到 ${AOIDOS_SDK_DIST}")
