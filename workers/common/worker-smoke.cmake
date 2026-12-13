if(NOT DEFINED AOIDOS_WORKER
   OR NOT DEFINED AOIDOS_WORKER_KIND
   OR NOT DEFINED AOIDOS_WORKER_VERSION
   OR NOT DEFINED AOIDOS_SMOKE_HELPER
   OR NOT DEFINED AOIDOS_SMOKE_DIR)
  message(FATAL_ERROR "worker-smoke.cmake 缺少 worker、kind 或 helper 参数")
endif()

set(_input "${AOIDOS_SMOKE_DIR}/aoidos-${AOIDOS_WORKER_KIND}-smoke.in")
set(_output "${AOIDOS_SMOKE_DIR}/aoidos-${AOIDOS_WORKER_KIND}-smoke.out")
set(_stderr "${AOIDOS_SMOKE_DIR}/aoidos-${AOIDOS_WORKER_KIND}-smoke.err")
execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" make "${_input}" "${AOIDOS_WORKER_KIND}" RESULT_VARIABLE _result)
if(NOT _result EQUAL 0)
  message(FATAL_ERROR "无法生成 ${AOIDOS_WORKER_KIND} IPC 冒烟输入")
endif()

if(WIN32)
  set(_runtime_name PATH)
  set(_path_separator ";")
elseif(APPLE)
  set(_runtime_name DYLD_LIBRARY_PATH)
  set(_path_separator ":")
else()
  set(_runtime_name LD_LIBRARY_PATH)
  set(_path_separator ":")
endif()
set(_runtime_value "${AOIDOS_WORKER_RUNTIME_DIRS}${_path_separator}$ENV{${_runtime_name}}")
if(WIN32
   AND DEFINED AOIDOS_WORKER_PLUGIN_DIR
   AND NOT AOIDOS_WORKER_PLUGIN_DIR STREQUAL "")
  string(PREPEND _runtime_value "${AOIDOS_WORKER_PLUGIN_DIR}${_path_separator}")
endif()
set(ENV{${_runtime_name}} "${_runtime_value}")
if(DEFINED AOIDOS_WORKER_PLUGIN_DIR AND NOT AOIDOS_WORKER_PLUGIN_DIR STREQUAL "")
  set(ENV{AOIDOS_GGML_PLUGIN_DIR} "${AOIDOS_WORKER_PLUGIN_DIR}")
endif()

execute_process(
  COMMAND "${AOIDOS_WORKER}" --version
  RESULT_VARIABLE _result
  OUTPUT_VARIABLE _version
  TIMEOUT 15)
if(NOT _result EQUAL 0
   OR NOT _version MATCHES "abi_major="
   OR NOT _version MATCHES "${AOIDOS_WORKER_VERSION}")
  message(FATAL_ERROR "${AOIDOS_WORKER_KIND} Worker --version 冒烟失败: ${_version}")
endif()
execute_process(
  COMMAND "${AOIDOS_WORKER}" --self-test
  RESULT_VARIABLE _result
  TIMEOUT 15)
if(NOT _result EQUAL 0)
  message(FATAL_ERROR "${AOIDOS_WORKER_KIND} Worker --self-test 冒烟失败")
endif()

if(AOIDOS_WORKER_KIND STREQUAL "asr")
  unset(ENV{AOIDOS_ASR_VAD_MODE})
  execute_process(
    COMMAND "${AOIDOS_WORKER}"
    INPUT_FILE "${_input}"
    OUTPUT_FILE "${_output}"
    ERROR_FILE "${_stderr}"
    RESULT_VARIABLE _result
    TIMEOUT 15)
else()
  execute_process(
    COMMAND "${AOIDOS_WORKER}"
    INPUT_FILE "${_input}"
    OUTPUT_FILE "${_output}"
    ERROR_FILE "${_stderr}"
    RESULT_VARIABLE _result
    TIMEOUT 15)
endif()
if(NOT _result EQUAL 0)
  message(FATAL_ERROR "${AOIDOS_WORKER_KIND} Worker IPC 进程冒烟失败: ${_result}")
endif()
execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" check "${_output}" normal "${AOIDOS_WORKER_VERSION}"
                RESULT_VARIABLE _result)
if(NOT _result EQUAL 0)
  message(FATAL_ERROR "${AOIDOS_WORKER_KIND} Worker IPC 响应帧校验失败")
endif()

if(AOIDOS_WORKER_KIND STREQUAL "asr")
  set(ENV{AOIDOS_ASR_VAD_MODE} on)
  execute_process(
    COMMAND "${AOIDOS_WORKER}"
    INPUT_FILE "${_input}"
    OUTPUT_FILE "${_output}"
    ERROR_FILE "${_stderr}"
    RESULT_VARIABLE _result
    TIMEOUT 15)
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "ASR VAD 显式开启冒烟失败")
  endif()
  execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" check "${_output}" normal "${AOIDOS_WORKER_VERSION}"
                  RESULT_VARIABLE _result)
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "ASR VAD 显式开启时 ControlHello 配置异常")
  endif()
  set(ENV{AOIDOS_ASR_VAD_MODE} off)
  execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" make "${_input}" "asr" handshake RESULT_VARIABLE _result)
  execute_process(
    COMMAND "${AOIDOS_WORKER}" --model "unused-model-for-handshake.bin" --cpu
    INPUT_FILE "${_input}"
    OUTPUT_FILE "${_output}"
    ERROR_FILE "${_stderr}"
    RESULT_VARIABLE _result
    TIMEOUT 15)
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "ASR VAD 关闭时模型配置握手意外失败")
  endif()
  execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" check "${_output}" handshake "${AOIDOS_WORKER_VERSION}"
                  RESULT_VARIABLE _result)
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "ASR 模型配置握手未保持 inference=true")
  endif()
  file(STRINGS "${_stderr}" _events)
  list(LENGTH _events _event_count)
  if(NOT _event_count EQUAL 2)
    message(FATAL_ERROR "ASR 配置模型握手触发了额外后端/模型加载事件: ${_events}")
  endif()
  set(ENV{AOIDOS_ASR_VAD_MODE} invalid)
  execute_process(
    COMMAND "${AOIDOS_WORKER}"
    OUTPUT_FILE "${_output}"
    ERROR_FILE "${_stderr}"
    RESULT_VARIABLE _result
    TIMEOUT 15)
  if(NOT _result EQUAL 2)
    message(FATAL_ERROR "ASR 非法 VAD 模式应以状态码 2 退出，实际为 ${_result}")
  endif()
  file(SIZE "${_output}" _output_size)
  if(NOT _output_size EQUAL 0)
    message(FATAL_ERROR "ASR 非法 VAD 模式不应输出 stdout")
  endif()
  file(READ "${_stderr}" _invalid_vad_error)
  string(FIND "${_invalid_vad_error}" "AOIDOS_ASR_VAD_MODE must be 'on' or 'off'" _invalid_vad_error_pos)
  if(_invalid_vad_error_pos EQUAL -1)
    message(FATAL_ERROR "ASR 非法 VAD 模式错误日志缺少预期提示")
  endif()
endif()

if(WIN32)
  set(_unicode_model "${AOIDOS_SMOKE_DIR}/模型路径回归/missing-model.gguf")
  if(AOIDOS_WORKER_KIND STREQUAL "asr")
    set(ENV{AOIDOS_ASR_VAD_MODE} off)
    execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" make "${_input}" asr RESULT_VARIABLE _result)
    execute_process(
      COMMAND "${AOIDOS_WORKER}" --model "${_unicode_model}" --cpu
      INPUT_FILE "${_input}"
      OUTPUT_FILE "${_output}"
      ERROR_FILE "${_stderr}"
      RESULT_VARIABLE _result
      TIMEOUT 15)
  else()
    execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" make "${_input}" llm RESULT_VARIABLE _result)
    execute_process(
      COMMAND "${AOIDOS_WORKER}" --model "${_unicode_model}" --gpu-layers 0
      INPUT_FILE "${_input}"
      OUTPUT_FILE "${_output}"
      ERROR_FILE "${_stderr}"
      RESULT_VARIABLE _result
      TIMEOUT 15)
  endif()
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "${AOIDOS_WORKER_KIND} Unicode 模型路径冒烟进程异常退出")
  endif()
  execute_process(COMMAND "${AOIDOS_SMOKE_HELPER}" check "${_output}" unicode "${AOIDOS_WORKER_VERSION}"
                          "${_unicode_model}" RESULT_VARIABLE _result)
  if(NOT _result EQUAL 0)
    message(FATAL_ERROR "${AOIDOS_WORKER_KIND} 错误帧未保留 Unicode 模型路径")
  endif()
endif()
