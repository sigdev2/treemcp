add_custom_target(fuzz-targets)
foreach(surface rpc workspace query)
    add_executable(fuzz-${surface} ${surface}.cpp)
    target_link_libraries(fuzz-${surface} PRIVATE treemcp_core)
    # Clang 15 ASan can fail before reading the corpus with randomized PIE
    # placement. Use a fixed executable base only for these Linux harnesses.
    target_link_options(fuzz-${surface} PRIVATE -fsanitize=fuzzer -no-pie)
    treemcp_set_warnings(fuzz-${surface})
    add_dependencies(fuzz-targets fuzz-${surface})
endforeach()
