cmake_minimum_required(VERSION 3.24)
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
include("${CMAKE_CURRENT_LIST_DIR}/manifest.cmake")
file(READ "${root}/manifests/upstream.json" lock)
file(READ "${root}/THIRD_PARTY_LICENSES/README.md" notices)

string(JSON schema GET "${lock}" schema_version)
string(JSON sdk_version GET "${lock}" sdk_version)
string(JSON abi_major GET "${lock}" abi_major)
if(NOT schema EQUAL 1
   OR NOT sdk_version MATCHES "^[0-9]+[.][0-9]+[.][0-9]+$"
   OR NOT abi_major GREATER 0)
  message(FATAL_ERROR "SDK 清单版本、ABI 或结构无效")
endif()
aoidos_json_array(targets "${lock}" targets)
if(NOT targets STREQUAL "win-x64;linux-x64;macos-arm64")
  message(FATAL_ERROR "SDK 平台矩阵无效 ${targets}")
endif()
aoidos_json_array(packages "${lock}" packages)
set(unique_packages "${packages}")
list(REMOVE_DUPLICATES unique_packages)
if(NOT unique_packages STREQUAL packages OR NOT packages)
  message(FATAL_ERROR "SDK 包列表为空或含重复项")
endif()

string(JSON components LENGTH "${lock}" components)
if(NOT components)
  message(FATAL_ERROR "SDK 清单缺少上游组件")
endif()
math(EXPR last_component "${components} - 1")
set(allowed
    Apache-2.0
    BSD-2-Clause
    BSD-3-Clause
    FTL
    ISC
    LGPL-2.1-only
    LGPL-2.1-or-later
    LGPL-3.0-only
    LGPL-3.0-or-later
    MIT
    Zlib)
foreach(index RANGE "${last_component}")
  string(JSON component MEMBER "${lock}" components "${index}")
  foreach(key repo ref commit license package)
    string(
      JSON
      "${key}"
      GET
      "${lock}"
      components
      "${component}"
      "${key}")
  endforeach()
  string(LENGTH "${commit}" commit_length)
  string(FIND "${notices}" "`${component}`" notice)
  if(NOT repo MATCHES "^https://"
     OR ref MATCHES "^(main|master|HEAD|latest|nightly|trunk)?$"
     OR NOT commit_length EQUAL 40
     OR NOT commit MATCHES "^[0-9a-f]+$")
    message(FATAL_ERROR "${component} 缺少有效的上游锁定记录")
  endif()
  if(NOT license IN_LIST allowed
     OR NOT package IN_LIST packages
     OR notice EQUAL -1)
    message(FATAL_ERROR "${component} 的归档或第三方许可记录无效")
  endif()
endforeach()

string(JSON dependencies LENGTH "${lock}" package_dependencies)
if(dependencies)
  math(EXPR last_dependency "${dependencies} - 1")
  foreach(index RANGE "${last_dependency}")
    string(JSON package MEMBER "${lock}" package_dependencies "${index}")
    aoidos_json_array(required "${lock}" package_dependencies "${package}")
    if(NOT package IN_LIST packages OR package IN_LIST required)
      message(FATAL_ERROR "${package} 的依赖声明无效")
    endif()
    foreach(dependency IN LISTS required)
      if(NOT dependency IN_LIST packages)
        message(FATAL_ERROR "${package} 引用未知依赖 ${dependency}")
      endif()
    endforeach()
  endforeach()
endif()

file(
  GLOB_RECURSE recipes
  LIST_DIRECTORIES false
  "${root}/cmake/*.cmake" "${root}/workers/*.cmake" "${root}/workers/CMakeLists.txt"
  "${root}/media-bridge/CMakeLists.txt")
list(APPEND recipes "${root}/CMakeLists.txt")
list(REMOVE_ITEM recipes "${CMAKE_CURRENT_LIST_FILE}")
foreach(recipe IN LISTS recipes)
  file(STRINGS "${recipe}" flags
       REGEX "--enable-(gpl|nonfree|libx264|libx265|libfdk-aac|libxvid|frei0r|avisynth)([ \t\")]|$)")
  foreach(flag IN LISTS flags)
    if(NOT flag MATCHES "^[ \t]*#")
      message(FATAL_ERROR "${recipe} 含禁用的 FFmpeg 构建参数 ${flag}")
    endif()
  endforeach()
endforeach()
message(STATUS "Aoidos SDK 许可与上游锁定检查通过")
