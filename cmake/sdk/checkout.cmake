cmake_minimum_required(VERSION 3.24)
include("${CMAKE_CURRENT_LIST_DIR}/common.cmake")

aoidos_sdk_upstream(repo "${COMPONENT}" repo)
aoidos_sdk_upstream(ref "${COMPONENT}" ref)
aoidos_sdk_upstream(expected "${COMPONENT}" commit)
aoidos_sdk_source_path(source "${COMPONENT}")
get_filename_component(parent "${source}" DIRECTORY)
file(MAKE_DIRECTORY "${parent}")
file(
  LOCK "${source}.lock"
  GUARD PROCESS
  TIMEOUT 300)
if(NOT EXISTS "${source}/.git")
  set(staging "${source}.checkout")
  file(REMOVE_RECURSE "${staging}")
  aoidos_sdk_run(git init -q "${staging}")
  aoidos_sdk_run(
    git
    -C
    "${staging}"
    fetch
    -q
    --depth
    1
    "${repo}"
    "${ref}")
  aoidos_sdk_run(
    git
    -C
    "${staging}"
    checkout
    -q
    --detach
    FETCH_HEAD)
  set(checkout "${staging}")
else()
  set(checkout "${source}")
endif()

execute_process(
  COMMAND git -C "${checkout}" rev-parse HEAD
  OUTPUT_VARIABLE actual
  OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
if(NOT actual STREQUAL expected)
  message(FATAL_ERROR "${COMPONENT} 锁定提交 ${expected}，实际为 ${actual}")
endif()
execute_process(
  COMMAND git -C "${checkout}" status --porcelain
  OUTPUT_VARIABLE status
  OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
if(status)
  message(FATAL_ERROR "${COMPONENT} 源码缓存存在本地修改，路径为 ${checkout}")
endif()
if(DEFINED staging)
  if(IS_SYMLINK "${source}" OR (EXISTS "${source}" AND NOT IS_DIRECTORY "${source}"))
    message(FATAL_ERROR "${COMPONENT} 源码缓存路径必须是实际目录 ${source}")
  endif()
  if(IS_DIRECTORY "${source}")
    file(GLOB existing "${source}/*")
    if(existing)
      message(FATAL_ERROR "${COMPONENT} 源码缓存非空且缺少 Git 元数据 ${source}")
    endif()
    # ExternalProject 可能先创建空目录，Windows 不能通过 rename 覆盖该目录。
    file(REMOVE_RECURSE "${source}")
  endif()
  file(RENAME "${staging}" "${source}")
endif()
