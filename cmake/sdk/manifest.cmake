cmake_minimum_required(VERSION 3.24)
include_guard(GLOBAL)

function(aoidos_json_array out json)
  string(
    JSON
    length
    LENGTH "${json}" ${ARGN})
  set(items)
  while(length GREATER 0)
    math(EXPR length "${length} - 1")
    string(JSON item GET "${json}" ${ARGN} "${length}")
    list(PREPEND items "${item}")
  endwhile()
  set("${out}"
      "${items}"
      PARENT_SCOPE)
endfunction()

function(aoidos_sdk_manifest lock_path assets output)
  file(READ "${lock_path}" lock)
  aoidos_json_array(packages "${lock}" packages)
  aoidos_json_array(targets "${lock}" targets)

  set(manifest "{}")
  foreach(key schema_version abi_major sdk_version targets package_dependencies)
    string(JSON value GET "${lock}" "${key}")
    if(key STREQUAL "sdk_version")
      set(value "\"${value}\"")
    endif()
    string(JSON manifest SET "${manifest}" "${key}" "${value}")
  endforeach()
  string(JSON upstream GET "${lock}" components)
  string(JSON manifest SET "${manifest}" upstream "${upstream}")
  string(JSON manifest SET "${manifest}" artifacts "[]")

  set(count 0)
  set(checksums "")
  set(seen)
  string(
    JSON
    length
    LENGTH "${assets}")
  while(count LESS length)
    string(JSON filename GET "${assets}" "${count}" name)
    string(JSON bytes GET "${assets}" "${count}" size)
    string(JSON sha GET "${assets}" "${count}" sha256)
    if(NOT filename MATCHES "^aoidos-sdk-([a-z0-9-]+)-(win-x64|linux-x64|macos-arm64)([.]zip|[.]tar[.]gz)$")
      message(FATAL_ERROR "SDK 归档名称无效 ${filename}")
    endif()
    set(package "${CMAKE_MATCH_1}")
    set(target "${CMAKE_MATCH_2}")
    set(extension "${CMAKE_MATCH_3}")
    if(NOT package IN_LIST packages
       OR NOT target IN_LIST targets
       OR (package STREQUAL "ggml-cuda" AND NOT target STREQUAL "linux-x64"))
      message(FATAL_ERROR "SDK 归档未在包和平台矩阵中声明 ${filename}")
    endif()
    if((target STREQUAL "win-x64" AND NOT extension STREQUAL ".zip") OR (NOT target STREQUAL "win-x64"
                                                                         AND NOT extension STREQUAL ".tar.gz"))
      message(FATAL_ERROR "SDK 归档格式与平台不匹配 ${filename}")
    endif()
    set(pair "${package}/${target}")
    if(pair IN_LIST seen)
      message(FATAL_ERROR "重复 SDK 归档 ${pair}")
    endif()
    list(APPEND seen "${pair}")
    string(LENGTH "${sha}" sha_length)
    if(NOT bytes MATCHES "^[1-9][0-9]*$"
       OR NOT sha_length EQUAL 64
       OR NOT sha MATCHES "^[0-9a-f]+$")
      message(FATAL_ERROR "SDK 归档大小或 SHA-256 无效 ${filename}")
    endif()
    set(entry
        "{\"package\": \"${package}\", \"target\": \"${target}\", \"filename\": \"${filename}\", \"size_bytes\": ${bytes}, \"sha256\": \"${sha}\"}"
    )
    string(
      JSON
      manifest
      SET
      "${manifest}"
      artifacts
      "${count}"
      "${entry}")
    string(APPEND checksums "${sha}  ${filename}\n")
    math(EXPR count "${count} + 1")
  endwhile()

  if(NOT count)
    message(FATAL_ERROR "没有可入册的 SDK 归档")
  endif()
  if(COMPLETE_RELEASE)
    foreach(package IN LISTS packages)
      foreach(target IN LISTS targets)
        if(package STREQUAL "ggml-cuda" AND (NOT REQUIRE_CUDA OR NOT target STREQUAL "linux-x64"))
          continue()
        endif()
        if(NOT "${package}/${target}" IN_LIST seen)
          message(FATAL_ERROR "完整发布缺少归档 ${package}/${target}")
        endif()
      endforeach()
    endforeach()
  endif()
  file(MAKE_DIRECTORY "${output}")
  file(WRITE "${output}/manifest.json" "${manifest}\n")
  file(WRITE "${output}/SHA256SUMS" "${checksums}")
endfunction()

if(CMAKE_SCRIPT_MODE_FILE STREQUAL CMAKE_CURRENT_LIST_FILE)
  if(NOT DEFINED LOCK)
    set(LOCK "${CMAKE_CURRENT_LIST_DIR}/../../manifests/upstream.json")
  endif()
  if(DEFINED ASSET_INDEX)
    file(READ "${ASSET_INDEX}" assets)
  elseif(DEFINED DIST)
    set(assets "[]")
    file(
      GLOB archives
      RELATIVE "${DIST}"
      LIST_DIRECTORIES false
      "${DIST}/aoidos-sdk-*")
    list(SORT archives)
    set(index 0)
    foreach(filename IN LISTS archives)
      file(SIZE "${DIST}/${filename}" bytes)
      file(SHA256 "${DIST}/${filename}" sha)
      string(JSON assets SET "${assets}" "${index}"
             "{\"name\": \"${filename}\", \"size\": ${bytes}, \"sha256\": \"${sha}\"}")
      math(EXPR index "${index} + 1")
    endforeach()
  else()
    message(FATAL_ERROR "需要 -DASSET_INDEX 或 -DDIST")
  endif()
  if(NOT DEFINED OUTPUT)
    set(OUTPUT "${DIST}")
  endif()
  aoidos_sdk_manifest("${LOCK}" "${assets}" "${OUTPUT}")
endif()
