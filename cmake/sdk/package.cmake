function(aoidos_sdk_archive target package stage)
  cmake_parse_arguments(PARSE_ARGV 3 archive "COMPONENT;INTERNAL" "" "")
  if(archive_UNPARSED_ARGUMENTS)
    message(FATAL_ERROR "${target} 包含未知归档参数 ${archive_UNPARSED_ARGUMENTS}")
  endif()

  set(dist "${AOIDOS_SDK_DIST}")
  if(archive_INTERNAL)
    set(dist "${AOIDOS_SDK_OUT}/smoke")
  endif()
  if(AOIDOS_SDK_TARGET STREQUAL "win-x64")
    set(extension zip)
  else()
    set(extension tar.gz)
  endif()

  add_custom_target(
    "${target}"
    COMMAND
      "${CMAKE_COMMAND}" "-DSTAGE=${stage}" "-DDIST=${dist}" "-DPACKAGE=${package}"
      "-DAOIDOS_SDK_TARGET=${AOIDOS_SDK_TARGET}" "-DAOIDOS_SDK_ROOT=${AOIDOS_SDK_ROOT}" -P
      "${AOIDOS_SDK_ROOT}/cmake/sdk/archive.cmake"
    BYPRODUCTS "${dist}/aoidos-sdk-${package}-${AOIDOS_SDK_TARGET}.${extension}"
    WORKING_DIRECTORY "${AOIDOS_SDK_ROOT}"
    VERBATIM)
endfunction()
