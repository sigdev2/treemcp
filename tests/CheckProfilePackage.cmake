execute_process(COMMAND "${CMAKE_CPACK_COMMAND}" --config "${CONFIG}" -B "${CMAKE_CURRENT_BINARY_DIR}/profile-package"
    RESULT_VARIABLE status OUTPUT_VARIABLE output ERROR_VARIABLE diagnostic)
if(status EQUAL 0 OR NOT diagnostic MATCHES "Binary packaging requires TREEMCP_SEARCH_PROFILE=OFF")
    message(FATAL_ERROR "Expected CPack to reject the profiling build. Exit ${status}\n${output}\n${diagnostic}")
endif()
