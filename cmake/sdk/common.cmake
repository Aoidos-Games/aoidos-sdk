include_guard(GLOBAL)

set(AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET 14.0)
set(AOIDOS_SDK_LOCK "${AOIDOS_SDK_ROOT}/manifests/upstream.json")

function(aoidos_sdk_upstream out component field)
  file(READ "${AOIDOS_SDK_LOCK}" lock)
  string(
    JSON
    value
    GET
    "${lock}"
    components
    "${component}"
    "${field}")
  set("${out}"
      "${value}"
      PARENT_SCOPE)
endfunction()

function(aoidos_sdk_source_path out component)
  aoidos_sdk_upstream(ref "${component}" ref)
  string(REPLACE "/" "_" ref "${ref}")
  set("${out}"
      "${AOIDOS_SDK_CACHE}/src/${component}-${ref}"
      PARENT_SCOPE)
endfunction()

function(aoidos_sdk_source component out_dir out_target)
  aoidos_sdk_source_path(source "${component}")
  set(target "sdk-source-${component}")
  if(NOT TARGET "${target}")
    add_custom_target(
      "${target}"
      COMMAND "${CMAKE_COMMAND}" "-DAOIDOS_SDK_ROOT=${AOIDOS_SDK_ROOT}" "-DAOIDOS_SDK_CACHE=${AOIDOS_SDK_CACHE}"
              "-DCOMPONENT=${component}" -P "${AOIDOS_SDK_ROOT}/cmake/sdk/checkout.cmake"
      VERBATIM)
  endif()
  set("${out_dir}"
      "${source}"
      PARENT_SCOPE)
  set("${out_target}"
      "${target}"
      PARENT_SCOPE)
endfunction()

function(aoidos_sdk_install_licenses stage)
  set(licenses "${stage}/THIRD_PARTY_LICENSES")
  file(MAKE_DIRECTORY "${licenses}" "${stage}/manifests")
  file(COPY "${AOIDOS_SDK_ROOT}/LICENSE" DESTINATION "${stage}")
  file(COPY "${AOIDOS_SDK_ROOT}/THIRD_PARTY_LICENSES/README.md" DESTINATION "${licenses}")
  file(COPY "${AOIDOS_SDK_LOCK}" DESTINATION "${stage}/manifests")
  foreach(component IN LISTS ARGN)
    aoidos_sdk_source_path(source "${component}")
    find_file(
      license
      NAMES LICENSE
            LICENSE.md
            LICENSE.txt
            COPYING
            COPYING.LGPLv2.1
            COPYING.LGPLv3
            FTL.TXT
      PATHS "${source}" "${source}/docs" "${source}/doc"
      NO_DEFAULT_PATH NO_CACHE REQUIRED)
    get_filename_component(name "${license}" NAME)
    file(COPY_FILE "${license}" "${licenses}/${component}-${name}" ONLY_IF_DIFFERENT)
    unset(license)
    if(component STREQUAL "ffmpeg")
      file(COPY_FILE "${source}/COPYING.LGPLv2.1" "${licenses}/ffmpeg-COPYING.LGPLv2.1" ONLY_IF_DIFFERENT)
    endif()
  endforeach()
endfunction()

function(aoidos_sdk_run)
  execute_process(COMMAND ${ARGV} COMMAND_ERROR_IS_FATAL ANY)
endfunction()

function(aoidos_sdk_relocate_pkgconfig stage)
  file(GLOB descriptions "${stage}/lib/pkgconfig/*.pc" "${stage}/lib64/pkgconfig/*.pc")
  foreach(description IN LISTS descriptions)
    file(READ "${description}" content)
    string(REGEX MATCH "(^|\n)prefix=([^\r\n]+)" prefix_line "${content}")
    if(prefix_line)
      set(original_prefix "${CMAKE_MATCH_2}")
      if(NOT original_prefix STREQUAL "\${pcfiledir}/../..")
        string(REPLACE "${original_prefix}" "\${prefix}" content "${content}")
        string(REGEX REPLACE "(^|\n)prefix=[^\r\n]+" "\\1prefix=\${pcfiledir}/../.." content "${content}")
      endif()
    endif()
    file(WRITE "${description}" "${content}")
  endforeach()
endfunction()

function(aoidos_sdk_relocate stage)
  if(AOIDOS_SDK_TARGET STREQUAL "win-x64")
    return()
  endif()
  file(
    GLOB_RECURSE libraries
    LIST_DIRECTORIES false
    "${stage}/lib/*.so*" "${stage}/bin/*.so*" "${stage}/lib/*.dylib" "${stage}/bin/*.dylib")
  foreach(library IN LISTS libraries)
    if(IS_SYMLINK "${library}")
      continue()
    endif()
    get_filename_component(name "${library}" NAME)
    file(RELATIVE_PATH relative "${stage}" "${library}")
    if(AOIDOS_SDK_TARGET STREQUAL "linux-x64")
      if(relative MATCHES "^bin/")
        set(rpath "$ORIGIN:$ORIGIN/../lib")
      else()
        set(rpath "$ORIGIN")
      endif()
      aoidos_sdk_run(patchelf --set-rpath "${rpath}" "${library}")
      continue()
    endif()
    if(name MATCHES "[.]dylib$")
      aoidos_sdk_run(install_name_tool -id "@rpath/${name}" "${library}")
    endif()
    execute_process(COMMAND otool -L "${library}" OUTPUT_VARIABLE dependencies COMMAND_ERROR_IS_FATAL ANY)
    string(REGEX MATCHALL "\n[ \t]+[^\n]+ \\(compatibility version" lines "${dependencies}")
    foreach(line IN LISTS lines)
      string(REGEX REPLACE "^\n[ \t]+| \\(compatibility version$" "" dependency "${line}")
      string(FIND "${dependency}" "${AOIDOS_SDK_OUT}/" position)
      if(position EQUAL 0)
        get_filename_component(dependency_name "${dependency}" NAME)
        aoidos_sdk_run(install_name_tool -change "${dependency}" "@rpath/${dependency_name}" "${library}")
      endif()
    endforeach()
    execute_process(COMMAND otool -l "${library}" OUTPUT_VARIABLE load_commands COMMAND_ERROR_IS_FATAL ANY)
    string(REGEX MATCHALL "\n[ \t]+path [^\n]+ \\(offset [0-9]+\\)" paths "${load_commands}")
    set(rpath "@loader_path")
    if(relative MATCHES "^bin/")
      set(rpath "@loader_path/../lib")
    endif()
    set(rpath_present OFF)
    foreach(path IN LISTS paths)
      string(REGEX REPLACE "^\n[ \t]+path | \\(offset [0-9]+\\)$" "" path "${path}")
      string(FIND "${path}" "${AOIDOS_SDK_OUT}/" position)
      if(position EQUAL 0)
        aoidos_sdk_run(install_name_tool -delete_rpath "${path}" "${library}")
      elseif(path STREQUAL rpath)
        set(rpath_present ON)
      endif()
    endforeach()
    if(NOT rpath_present)
      aoidos_sdk_run(install_name_tool -add_rpath "${rpath}" "${library}")
    endif()
    aoidos_sdk_run(codesign --force --sign - "${library}")
  endforeach()
endfunction()

# CUDA 插件依赖配套 GGML 包和由消费端提供的 CUDA 驱动及运行时。
function(aoidos_sdk_unresolved_linux_dependencies out binary ldd_output)
  get_filename_component(name "${binary}" NAME)
  string(REGEX MATCHALL "[^ \t\r\n]+[ \t]+=>[ \t]+not found" missing "${ldd_output}")
  set(unresolved)
  foreach(entry IN LISTS missing)
    string(REGEX REPLACE "[ \t]+=>[ \t]+not found$" "" dependency "${entry}")
    string(TOLOWER "${dependency}" dependency_lower)
    if(name MATCHES "^libggml-cuda[.]so([.][0-9]+)*$"
       AND dependency_lower MATCHES
           "^lib(ggml-(base|cpu)|cuda|cudart|cublas(lt)?|nvrtc|nvjitlink|nvfatbin|nvtoolsext)[.]so([.][0-9]+)*$")
      continue()
    endif()
    list(APPEND unresolved "${dependency}")
  endforeach()
  set("${out}"
      "${unresolved}"
      PARENT_SCOPE)
endfunction()

function(aoidos_sdk_verify_runtime stage)
  file(
    GLOB_RECURSE files
    LIST_DIRECTORIES false
    "${stage}/lib/*.so*" "${stage}/bin/*.so*" "${stage}/lib/*.dylib" "${stage}/bin/*.dylib" "${stage}/bin/*.dll"
    "${stage}/lib/*.dll")
  foreach(binary IN LISTS files)
    if(IS_SYMLINK "${binary}")
      continue()
    endif()
    if(AOIDOS_SDK_TARGET STREQUAL "linux-x64")
      execute_process(COMMAND ldd "${binary}" OUTPUT_VARIABLE output COMMAND_ERROR_IS_FATAL ANY)
      aoidos_sdk_unresolved_linux_dependencies(missing "${binary}" "${output}")
      if(missing)
        string(JOIN ", " dependencies ${missing})
        message(FATAL_ERROR "${binary} 缺少动态依赖 ${dependencies}")
      endif()
      execute_process(COMMAND readelf -d "${binary}" OUTPUT_VARIABLE metadata COMMAND_ERROR_IS_FATAL ANY)
    elseif(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
      execute_process(COMMAND otool -L "${binary}" OUTPUT_VARIABLE output COMMAND_ERROR_IS_FATAL ANY)
      string(REGEX REPLACE "^[^\n]*\n" "" output "${output}")
      set(metadata "${output}")
    else()
      execute_process(COMMAND dumpbin /dependents "${binary}" OUTPUT_VARIABLE output COMMAND_ERROR_IS_FATAL ANY)
      set(metadata "")
    endif()
    string(FIND "${metadata}" "${AOIDOS_SDK_OUT}/" absolute_path)
    if(NOT absolute_path EQUAL -1)
      message(FATAL_ERROR "${binary} 含构建目录的绝对依赖路径")
    endif()
    string(TOLOWER "${output}" output)
    if(output MATCHES "(lib)?(x264|x265|fdk-aac|xvidcore|postproc)[.-]")
      message(FATAL_ERROR "${binary} 含禁用的动态依赖")
    endif()
  endforeach()
endfunction()
