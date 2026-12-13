if(WIN32
   AND EXISTS "${DAV1D_INSTALL}/lib/libdav1d.a"
   AND NOT EXISTS "${DAV1D_INSTALL}/lib/dav1d.lib")
  file(COPY_FILE "${DAV1D_INSTALL}/lib/libdav1d.a" "${DAV1D_INSTALL}/lib/dav1d.lib")
endif()
foreach(_required "${DAV1D_INSTALL}/lib/pkgconfig/dav1d.pc" "${DAV1D_INSTALL}/lib/libdav1d.a")
  if(NOT EXISTS "${_required}")
    message(FATAL_ERROR "dav1d install is missing ${_required}")
  endif()
endforeach()
