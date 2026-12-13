include_guard(GLOBAL)
include("${AOIDOS_SDK_ROOT}/cmake/sdk/common.cmake")

function(aoidos_worker_verify_backends stage)
  set(backends cpu)
  if(AOIDOS_SDK_REQUIRE_GPU)
    if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
      list(APPEND backends metal)
    else()
      list(APPEND backends vulkan)
    endif()
  endif()
  foreach(backend IN LISTS backends)
    file(GLOB modules "${stage}/bin/*ggml-${backend}*" "${stage}/lib/*ggml-${backend}*")
    if(NOT modules)
      message(FATAL_ERROR "安装树缺少 GGML ${backend} 插件 ${stage}")
    endif()
  endforeach()
endfunction()

if(NOT CMAKE_SCRIPT_MODE_FILE)
  include(ExternalProject)
  if(NOT DEFINED AOIDOS_SDK_TARGET OR NOT DEFINED AOIDOS_SDK_ROOT)
    message(FATAL_ERROR "workers.cmake 需要 AOIDOS_SDK_ROOT 与 AOIDOS_SDK_TARGET")
  endif()
  set(_aoidos_worker_script_args
      "-DAOIDOS_SDK_ROOT=${AOIDOS_SDK_ROOT}" "-DAOIDOS_SDK_CACHE=${AOIDOS_SDK_CACHE}"
      "-DAOIDOS_SDK_TARGET=${AOIDOS_SDK_TARGET}" "-DAOIDOS_SDK_OUT=${AOIDOS_SDK_OUT}"
      "-DAOIDOS_SDK_REQUIRE_GPU=${AOIDOS_SDK_REQUIRE_GPU}")

  set(_worker_build_common
      -DCMAKE_BUILD_TYPE=Release
      -DCMAKE_INSTALL_LIBDIR=lib
      -DBUILD_SHARED_LIBS=ON
      -DGGML_BACKEND_DL=ON
      -DGGML_CPU=ON
      -DGGML_CPU_ALL_VARIANTS=ON
      -DGGML_NATIVE=OFF
      -DGGML_CCACHE=OFF
      -DGGML_BUILD_TESTS=OFF
      -DGGML_BUILD_EXAMPLES=OFF
      -DWHISPER_BUILD_TESTS=OFF
      -DWHISPER_BUILD_EXAMPLES=OFF
      -DWHISPER_BUILD_SERVER=OFF
      -DLLAMA_BUILD_TESTS=OFF
      -DLLAMA_BUILD_EXAMPLES=OFF
      -DLLAMA_BUILD_TOOLS=OFF
      -DLLAMA_BUILD_COMMON=OFF
      -DLLAMA_BUILD_APP=OFF
      -DLLAMA_BUILD_MTMD=OFF
      -DLLAMA_BUILD_SERVER=OFF
      -DLLAMA_CURL=OFF)

  set(_platform_args)
  if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
    list(APPEND _platform_args -DCMAKE_OSX_ARCHITECTURES=arm64
         -DCMAKE_OSX_DEPLOYMENT_TARGET=${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET})
    set(_gpu_args -DGGML_METAL=ON -DGGML_VULKAN=OFF -DGGML_CUDA=OFF
                  -DGGML_METAL_MACOSX_VERSION_MIN=${AOIDOS_SDK_MACOS_DEPLOYMENT_TARGET})
  elseif(AOIDOS_SDK_TARGET STREQUAL "linux-x64")
    find_program(AOIDOS_GLSLC glslc HINTS "$ENV{VULKAN_SDK}/Bin" "$ENV{VULKAN_SDK}/bin")
    if(AOIDOS_GLSLC OR AOIDOS_SDK_REQUIRE_GPU)
      set(_gpu_args -DGGML_METAL=OFF -DGGML_VULKAN=ON -DGGML_CUDA=OFF)
    else()
      set(_gpu_args -DGGML_METAL=OFF -DGGML_VULKAN=OFF -DGGML_CUDA=OFF)
    endif()
  else()
    find_program(AOIDOS_GLSLC glslc HINTS "$ENV{VULKAN_SDK}/Bin" "$ENV{VULKAN_SDK}/bin")
    if(AOIDOS_GLSLC OR AOIDOS_SDK_REQUIRE_GPU)
      set(_gpu_args -DGGML_METAL=OFF -DGGML_VULKAN=ON -DGGML_CUDA=OFF)
    else()
      set(_gpu_args -DGGML_METAL=OFF -DGGML_VULKAN=OFF -DGGML_CUDA=OFF)
    endif()
  endif()

  if(AOIDOS_SDK_REQUIRE_GPU AND NOT AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
    find_program(AOIDOS_GLSLC glslc HINTS "$ENV{VULKAN_SDK}/Bin" "$ENV{VULKAN_SDK}/bin")
    if(NOT AOIDOS_GLSLC)
      message(FATAL_ERROR "AOIDOS_SDK_REQUIRE_GPU=ON 需要 Vulkan SDK/glslc")
    endif()
  endif()

  function(_aoidos_engine_project component source binary install_dir gpu_args)
    aoidos_sdk_source("${component}" source_dir source_target)
    ExternalProject_Add(
      "${component}-install-tree"
      SOURCE_DIR "${source_dir}"
      BINARY_DIR "${binary}"
      INSTALL_DIR "${install_dir}"
      DOWNLOAD_COMMAND ""
      UPDATE_COMMAND ""
      CMAKE_ARGS ${_worker_build_common} ${_platform_args} ${gpu_args} -DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>
      BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel
      INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
      DEPENDS "${source_target}"
      BUILD_BYPRODUCTS "${install_dir}/lib")
  endfunction()

  function(_aoidos_worker_postprocess target_name action stage dependency)
    add_custom_target(
      "${target_name}-stage"
      COMMAND "${CMAKE_COMMAND}" ${_aoidos_worker_script_args} "-DAOIDOS_WORKER_ACTION=${action}"
              "-DAOIDOS_WORKER_STAGE=${stage}" "-DAOIDOS_WORKER_TARGET=${target_name}" -P "${CMAKE_CURRENT_LIST_FILE}"
      VERBATIM)
    add_dependencies("${target_name}-stage" "${dependency}")
  endfunction()

  function(_aoidos_worker_archive target_name package stage component_flag)
    if(component_flag)
      aoidos_sdk_archive("${target_name}" "${package}" "${stage}" COMPONENT)
    else()
      aoidos_sdk_archive("${target_name}" "${package}" "${stage}")
    endif()
    add_dependencies("${target_name}" "${target_name}-stage")
  endfunction()

  # whisper 与 llama 使用各自上游携带的 GGML 版本，安装到不相交的前缀。
  aoidos_sdk_source("whisper.cpp" _whisper_source _whisper_source_target)
  set(_whisper_prefix "${AOIDOS_SDK_OUT}/engines/whisper-${AOIDOS_SDK_TARGET}")
  ExternalProject_Add(
    whisper-cpp-install-tree
    SOURCE_DIR "${_whisper_source}"
    BINARY_DIR "${AOIDOS_SDK_OUT}/build/whisper-${AOIDOS_SDK_TARGET}"
    INSTALL_DIR "${_whisper_prefix}"
    DOWNLOAD_COMMAND ""
    UPDATE_COMMAND ""
    CMAKE_ARGS ${_worker_build_common} ${_platform_args} ${_gpu_args} -DWHISPER_USE_SYSTEM_GGML=OFF
               -DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>
    BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel
    INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
    DEPENDS "${_whisper_source_target}"
    BUILD_BYPRODUCTS "${_whisper_prefix}/lib")
  _aoidos_worker_postprocess(whisper-cpp-sdk whisper "${_whisper_prefix}" whisper-cpp-install-tree)
  _aoidos_worker_archive(whisper-cpp-sdk whisper-cpp "${_whisper_prefix}" TRUE)

  aoidos_sdk_source("llama.cpp" _llama_source _llama_source_target)
  set(_llama_prefix "${AOIDOS_SDK_OUT}/engines/llama-${AOIDOS_SDK_TARGET}")
  ExternalProject_Add(
    llama-cpp-install-tree
    SOURCE_DIR "${_llama_source}"
    BINARY_DIR "${AOIDOS_SDK_OUT}/build/llama-${AOIDOS_SDK_TARGET}"
    INSTALL_DIR "${_llama_prefix}"
    DOWNLOAD_COMMAND ""
    UPDATE_COMMAND ""
    CMAKE_ARGS ${_worker_build_common} ${_platform_args} ${_gpu_args} -DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>
    BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel
    INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
    DEPENDS "${_llama_source_target}"
    BUILD_BYPRODUCTS "${_llama_prefix}/lib")
  _aoidos_worker_postprocess(llama-cpp-sdk llama "${_llama_prefix}" llama-cpp-install-tree)
  _aoidos_worker_archive(llama-cpp-sdk llama-cpp "${_llama_prefix}" TRUE)

  # Silero 权重独立发布，URL 与散列均来自 manifests/upstream.json。
  aoidos_sdk_source("silero-vad" _silero_source _silero_source_target)
  aoidos_sdk_upstream(_silero_url silero-vad asset_url)
  aoidos_sdk_upstream(_silero_sha silero-vad asset_sha256)
  set(_silero_stage "${AOIDOS_SDK_OUT}/components/silero-vad-${AOIDOS_SDK_TARGET}")
  add_custom_target(
    silero-vad-stage
    COMMAND
      "${CMAKE_COMMAND}" ${_aoidos_worker_script_args} "-DAOIDOS_WORKER_ACTION=silero"
      "-DAOIDOS_WORKER_STAGE=${_silero_stage}" "-DAOIDOS_WORKER_SOURCE=${_silero_source}"
      "-DAOIDOS_WORKER_URL=${_silero_url}" "-DAOIDOS_WORKER_SHA=${_silero_sha}" -P "${CMAKE_CURRENT_LIST_FILE}"
    DEPENDS "${_silero_source_target}"
    VERBATIM)
  aoidos_sdk_archive(silero-vad-sdk silero-vad "${_silero_stage}" COMPONENT)
  add_dependencies(silero-vad-sdk silero-vad-stage)

  # GGML 兼容包直接取自 llama-cpp 安装树，确保动态 ABI 和后端配置完全相同。
  set(_ggml_prefix "${_llama_prefix}")
  set(_ggml_dependency llama-cpp-install-tree)
  if(AOIDOS_SDK_STANDALONE_GGML)
    set(_ggml_prefix "${AOIDOS_SDK_OUT}/engines/ggml-${AOIDOS_SDK_TARGET}")
    set(_ggml_dependency ggml-install-tree)
    ExternalProject_Add(
      ggml-install-tree
      SOURCE_DIR "${AOIDOS_SDK_ROOT}/cmake/sdk/ggml-project"
      BINARY_DIR "${AOIDOS_SDK_OUT}/build/ggml-${AOIDOS_SDK_TARGET}"
      INSTALL_DIR "${_ggml_prefix}"
      DOWNLOAD_COMMAND ""
      UPDATE_COMMAND ""
      CMAKE_ARGS ${_worker_build_common} ${_platform_args} ${_gpu_args} "-DAOIDOS_GGML_SOURCE=${_llama_source}/ggml"
                 -DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>
      BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel
      INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
      DEPENDS "${_llama_source_target}")
  endif()
  set(_ggml_stage "${AOIDOS_SDK_OUT}/components/ggml-${AOIDOS_SDK_TARGET}")
  add_custom_target(
    ggml-sdk-stage
    COMMAND
      "${CMAKE_COMMAND}" ${_aoidos_worker_script_args} "-DAOIDOS_WORKER_ACTION=ggml"
      "-DAOIDOS_WORKER_STAGE=${_ggml_stage}" "-DAOIDOS_WORKER_PREFIX=${_ggml_prefix}" -P "${CMAKE_CURRENT_LIST_FILE}"
    DEPENDS "${_ggml_dependency}"
    VERBATIM)
  aoidos_sdk_archive(ggml-sdk ggml "${_ggml_stage}")
  add_dependencies(ggml-sdk ggml-sdk-stage)

  if(AOIDOS_SDK_INCLUDE_CUDA)
    set(_cuda_prefix "${AOIDOS_SDK_OUT}/engines/ggml-cuda-${AOIDOS_SDK_TARGET}")
    ExternalProject_Add(
      ggml-cuda-install-tree
      SOURCE_DIR "${AOIDOS_SDK_ROOT}/cmake/sdk/ggml-project"
      BINARY_DIR "${AOIDOS_SDK_OUT}/build/ggml-cuda-${AOIDOS_SDK_TARGET}"
      INSTALL_DIR "${_cuda_prefix}"
      DOWNLOAD_COMMAND ""
      UPDATE_COMMAND ""
      CMAKE_ARGS ${_worker_build_common}
                 ${_platform_args}
                 "-DAOIDOS_GGML_SOURCE=${_llama_source}/ggml"
                 -DGGML_METAL=OFF
                 -DGGML_VULKAN=OFF
                 -DGGML_CUDA=ON
                 -DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>
      BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --config Release --parallel
      INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
      DEPENDS "${_llama_source_target}"
      BUILD_BYPRODUCTS "${_cuda_prefix}/lib")
    set(_cuda_stage "${AOIDOS_SDK_OUT}/components/ggml-cuda-${AOIDOS_SDK_TARGET}")
    add_custom_target(
      ggml-cuda-sdk-stage
      COMMAND
        "${CMAKE_COMMAND}" ${_aoidos_worker_script_args} "-DAOIDOS_WORKER_ACTION=ggml-cuda"
        "-DAOIDOS_WORKER_STAGE=${_cuda_stage}" "-DAOIDOS_WORKER_PREFIX=${_cuda_prefix}" -P "${CMAKE_CURRENT_LIST_FILE}"
      DEPENDS ggml-cuda-install-tree
      VERBATIM)
    aoidos_sdk_archive(ggml-cuda-sdk ggml-cuda "${_cuda_stage}")
    add_dependencies(ggml-cuda-sdk ggml-cuda-sdk-stage)
  endif()

  # Worker 阶段安装独立可执行文件；构建期使用对应引擎安装树跑 IPC 冒烟。
  function(_aoidos_add_worker kind engine_prefix engine_package)
    set(_project_dir "${AOIDOS_SDK_ROOT}/workers/${kind}-worker")
    set(_stage "${AOIDOS_SDK_OUT}/workers/${kind}-${AOIDOS_SDK_TARGET}")
    set(_worker_build "${AOIDOS_SDK_OUT}/build/${kind}-worker-${AOIDOS_SDK_TARGET}")
    set(_worker_args -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=${_stage}
                     -DAOIDOS_WORKER_RUNTIME_DIRS=${engine_prefix}/lib -DAOIDOS_WORKER_PLUGIN_DIR=${engine_prefix}/bin)
    if(kind STREQUAL "asr")
      list(APPEND _worker_args -DAOIDOS_ENABLE_WHISPER=ON -DAOIDOS_WHISPER_PREFIX=${engine_prefix})
    else()
      list(APPEND _worker_args -DAOIDOS_ENABLE_LLAMA=ON -DAOIDOS_LLAMA_PREFIX=${engine_prefix})
    endif()
    if(AOIDOS_SDK_TARGET STREQUAL "macos-arm64")
      list(APPEND _worker_args ${_platform_args})
    endif()
    if(kind STREQUAL "asr")
      set(_worker_dependencies whisper-cpp-install-tree)
    else()
      set(_worker_dependencies llama-cpp-install-tree)
    endif()
    ExternalProject_Add(
      "${kind}-worker-install-tree"
      SOURCE_DIR "${_project_dir}"
      BINARY_DIR "${_worker_build}"
      INSTALL_DIR "${_stage}"
      DOWNLOAD_COMMAND ""
      UPDATE_COMMAND ""
      CMAKE_ARGS ${_worker_args}
      BUILD_COMMAND "${CMAKE_COMMAND}" --build <BINARY_DIR> --target all --config Release --parallel
      INSTALL_COMMAND "${CMAKE_COMMAND}" --install <BINARY_DIR> --config Release
      DEPENDS ${_worker_dependencies}
      BUILD_BYPRODUCTS "${_stage}/bin/aoidos-${kind}-worker")
    set(_stage_action "worker-${kind}")
    if(kind STREQUAL "asr")
      set(_license_components whisper.cpp silero-vad)
      set(_target_name asr-worker-sdk)
      set(_package asr-worker)
      set(_license_source_target "${_silero_source_target}")
    else()
      set(_license_components llama.cpp)
      set(_target_name llm-worker-sdk)
      set(_package llm-worker)
      set(_license_source_target)
    endif()
    add_custom_target(
      "${_target_name}-stage"
      COMMAND
        "${CMAKE_COMMAND}" ${_aoidos_worker_script_args} "-DAOIDOS_WORKER_ACTION=${_stage_action}"
        "-DAOIDOS_WORKER_STAGE=${_stage}" "-DAOIDOS_WORKER_KIND=${kind}"
        "-DAOIDOS_WORKER_LICENSES=${_license_components}" -P "${CMAKE_CURRENT_LIST_FILE}"
      DEPENDS "${kind}-worker-install-tree" ${_license_source_target}
      VERBATIM)
    aoidos_sdk_archive("${_target_name}" "${_package}" "${_stage}")
    add_dependencies("${_target_name}" "${_target_name}-stage")
  endfunction()

  _aoidos_add_worker(asr "${_whisper_prefix}" whisper-cpp)
  _aoidos_add_worker(llm "${_llama_prefix}" llama-cpp)

endif() # NOT CMAKE_SCRIPT_MODE_FILE

# -P 模式负责在原生构建步骤后整理安装树、许可证和模型资产。
if(CMAKE_SCRIPT_MODE_FILE)
  include("${AOIDOS_SDK_ROOT}/cmake/sdk/common.cmake")
  if(AOIDOS_WORKER_ACTION STREQUAL "whisper" OR AOIDOS_WORKER_ACTION STREQUAL "llama")
    if(AOIDOS_WORKER_ACTION STREQUAL "whisper")
      set(_licenses whisper.cpp)
      set(_engine_file libwhisper)
    else()
      set(_licenses llama.cpp)
      set(_engine_file libllama)
    endif()
    file(
      GLOB_RECURSE _ggml_files
      LIST_DIRECTORIES false
      "${AOIDOS_WORKER_STAGE}/lib/*ggml*" "${AOIDOS_WORKER_STAGE}/bin/*ggml*")
    if(NOT _ggml_files)
      message(FATAL_ERROR "引擎安装树缺少匹配版本的 GGML 动态运行库: ${AOIDOS_WORKER_STAGE}")
    endif()
    aoidos_worker_verify_backends("${AOIDOS_WORKER_STAGE}")
    aoidos_sdk_install_licenses("${AOIDOS_WORKER_STAGE}" ${_licenses})
    aoidos_sdk_relocate_pkgconfig("${AOIDOS_WORKER_STAGE}")
    aoidos_sdk_relocate("${AOIDOS_WORKER_STAGE}")
    aoidos_sdk_verify_runtime("${AOIDOS_WORKER_STAGE}")
  elseif(AOIDOS_WORKER_ACTION STREQUAL "silero")
    file(REMOVE_RECURSE "${AOIDOS_WORKER_STAGE}")
    file(MAKE_DIRECTORY "${AOIDOS_WORKER_STAGE}/models")
    set(_model "${AOIDOS_WORKER_STAGE}/models/ggml-silero-v6.2.0.bin")
    set(_cached_model "${AOIDOS_SDK_CACHE}/ggml-silero-v6.2.0.bin")
    set(_valid_cached_model OFF)
    if(EXISTS "${_cached_model}")
      file(SHA256 "${_cached_model}" _cached_sha)
      if(_cached_sha STREQUAL AOIDOS_WORKER_SHA)
        set(_valid_cached_model ON)
      endif()
    endif()
    if(_valid_cached_model)
      file(COPY_FILE "${_cached_model}" "${_model}")
    else()
      file(
        DOWNLOAD "${AOIDOS_WORKER_URL}" "${_model}"
        EXPECTED_HASH "SHA256=${AOIDOS_WORKER_SHA}"
        TLS_VERIFY ON
        STATUS _download_status)
      list(GET _download_status 0 _download_code)
      if(NOT _download_code EQUAL 0)
        message(FATAL_ERROR "Silero VAD 权重下载失败: ${_download_status}")
      endif()
    endif()
    aoidos_sdk_install_licenses("${AOIDOS_WORKER_STAGE}" silero-vad)
  elseif(AOIDOS_WORKER_ACTION STREQUAL "ggml" OR AOIDOS_WORKER_ACTION STREQUAL "ggml-cuda")
    file(REMOVE_RECURSE "${AOIDOS_WORKER_STAGE}")
    file(MAKE_DIRECTORY "${AOIDOS_WORKER_STAGE}/lib")
    file(
      GLOB_RECURSE _runtime_files
      LIST_DIRECTORIES false
      "${AOIDOS_WORKER_PREFIX}/lib/*ggml*" "${AOIDOS_WORKER_PREFIX}/bin/*ggml*")
    set(_copied 0)
    foreach(_file IN LISTS _runtime_files)
      get_filename_component(_name "${_file}" NAME)
      if(AOIDOS_WORKER_ACTION STREQUAL "ggml-cuda" AND NOT _name MATCHES "ggml-cuda")
        continue()
      elseif(AOIDOS_WORKER_ACTION STREQUAL "ggml" AND _name MATCHES "ggml-cuda")
        continue()
      endif()
      if(NOT _name MATCHES "[.]so([.][0-9]+)*$|[.]dylib$|[.]dll$|[.]lib$")
        continue()
      endif()
      file(
        COPY "${_file}"
        DESTINATION "${AOIDOS_WORKER_STAGE}/lib"
        FOLLOW_SYMLINK_CHAIN)
      math(EXPR _copied "${_copied} + 1")
    endforeach()
    if(NOT _copied)
      message(FATAL_ERROR "GGML 安装树中找不到目标动态库: ${AOIDOS_WORKER_PREFIX}")
    endif()
    if(AOIDOS_WORKER_ACTION STREQUAL "ggml")
      aoidos_worker_verify_backends("${AOIDOS_WORKER_STAGE}")
      file(MAKE_DIRECTORY "${AOIDOS_WORKER_STAGE}/include")
      file(GLOB _ggml_headers "${AOIDOS_WORKER_PREFIX}/include/ggml*.h" "${AOIDOS_WORKER_PREFIX}/include/gguf*.h")
      if(NOT _ggml_headers)
        message(FATAL_ERROR "GGML 安装树中缺少公开头文件")
      endif()
      file(COPY ${_ggml_headers} DESTINATION "${AOIDOS_WORKER_STAGE}/include")
    endif()
    aoidos_sdk_install_licenses("${AOIDOS_WORKER_STAGE}" llama.cpp)
    aoidos_sdk_relocate("${AOIDOS_WORKER_STAGE}")
    aoidos_sdk_verify_runtime("${AOIDOS_WORKER_STAGE}")
    if(AOIDOS_WORKER_ACTION STREQUAL "ggml-cuda")
      set(_cuda_note
          "# CUDA runtime requirements\n\nThis package contains the GGML CUDA backend plugin. The consuming application must provide a compatible NVIDIA driver and CUDA runtime libraries on its runtime library search path. The base GGML and engine libraries are shipped by the matching llama-cpp component.\n"
      )
      file(WRITE "${AOIDOS_WORKER_STAGE}/README.md" "${_cuda_note}")
    endif()
  elseif(AOIDOS_WORKER_ACTION MATCHES "^worker-")
    aoidos_sdk_install_licenses("${AOIDOS_WORKER_STAGE}" ${AOIDOS_WORKER_LICENSES})
  endif()
endif()
