add_test(NAME bootstrap.runtime
    COMMAND "${CMAKE_COMMAND}" "-DPROGRAM=$<TARGET_FILE:treemcp>" -DSELF_CHECK=ON
        -P "${CMAKE_CURRENT_SOURCE_DIR}/CheckCli.cmake")
add_test(NAME bootstrap.cli
    COMMAND "${CMAKE_COMMAND}" "-DPROGRAM=$<TARGET_FILE:treemcp>"
        -P "${CMAKE_CURRENT_SOURCE_DIR}/CheckCli.cmake")
add_executable(check-broken-grammar ../src/main.cpp MisregisteredGrammar.cpp)
target_link_libraries(check-broken-grammar PRIVATE treemcp_core)
treemcp_set_warnings(check-broken-grammar)
add_test(NAME bootstrap.broken-grammar
    COMMAND "${CMAKE_COMMAND}" "-DPROGRAM=$<TARGET_FILE:check-broken-grammar>" -DBROKEN_GRAMMAR=ON
        -P "${CMAKE_CURRENT_SOURCE_DIR}/CheckCli.cmake")
add_executable(check-decoder CheckDecoder.cpp)
target_link_libraries(check-decoder PRIVATE treemcp_core)
treemcp_set_warnings(check-decoder)
add_test(NAME protocol.decoder COMMAND check-decoder)

add_executable(check-protocol CheckProtocol.cpp CheckSearch.cpp)
target_link_libraries(check-protocol PRIVATE Qt6::Core)
treemcp_set_warnings(check-protocol)
add_test(NAME protocol.stdio COMMAND check-protocol "$<TARGET_FILE:treemcp>"
    "${PROJECT_SOURCE_DIR}/schemas")
add_test(NAME search.stdio COMMAND check-protocol "$<TARGET_FILE:treemcp>" --search)

if(TREEMCP_SEARCH_PROFILE)
    add_test(NAME package.reject-profile COMMAND "${CMAKE_COMMAND}"
        "-DCONFIG=${PROJECT_BINARY_DIR}/CPackConfig.cmake" -P "${CMAKE_CURRENT_SOURCE_DIR}/CheckProfilePackage.cmake")
    set_tests_properties(package.reject-profile PROPERTIES TIMEOUT 30)
endif()

add_executable(check-scheduler CheckScheduler.cpp)
target_link_libraries(check-scheduler PRIVATE treemcp_core)
treemcp_set_warnings(check-scheduler)
add_test(NAME scheduler.workers COMMAND check-scheduler)
add_executable(check-filters CheckFilters.cpp)
target_link_libraries(check-filters PRIVATE treemcp_core)
treemcp_set_warnings(check-filters)
add_test(NAME workspace.filters COMMAND check-filters)

add_executable(check-scanner-budget CheckScannerBudget.cpp)
target_link_libraries(check-scanner-budget PRIVATE treemcp_core Threads::Threads)
treemcp_set_warnings(check-scanner-budget)
add_test(NAME search.scanner-budget COMMAND check-scanner-budget)
add_test(NAME search.scanner-failure COMMAND check-scanner-budget overflow)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux" OR MINGW)
    target_compile_definitions(check-scanner-budget PRIVATE TREEMCP_WRAP_CALLOC)
    target_link_options(check-scanner-budget PRIVATE "LINKER:--wrap=calloc")
    add_test(NAME search.scanner-oom COMMAND check-scanner-budget oom)
endif()
add_executable(check-query-compile CheckQueryCompile.cpp)
target_link_libraries(check-query-compile PRIVATE treemcp_core)
treemcp_set_warnings(check-query-compile)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux" OR MINGW)
    target_compile_definitions(check-query-compile PRIVATE TREEMCP_WRAP_QUERY)
    target_link_options(check-query-compile PRIVATE "LINKER:--wrap=ts_query_new"
        "LINKER:--wrap=ts_query_predicates_for_pattern" "LINKER:--wrap=ts_query_capture_quantifier_for_id"
        "LINKER:--wrap=ts_query_string_value_for_id")
endif()
add_test(NAME search.query-compile COMMAND check-query-compile)

set(catalog_files ${tool_descriptors})
list(TRANSFORM catalog_files PREPEND "${PROJECT_SOURCE_DIR}/")
add_executable(check-thread-start-driver ../src/main.cpp StartThreadProbe.cpp)
qt_add_resources(check-thread-start-driver "thread_start_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}"
    FILES ${catalog_files})
target_link_libraries(check-thread-start-driver PRIVATE treemcp_core)
treemcp_set_warnings(check-thread-start-driver)
add_executable(check-thread-start CheckThreadStart.cpp)
target_link_libraries(check-thread-start PRIVATE Qt6::Core)
treemcp_set_warnings(check-thread-start)
add_test(NAME scheduler.thread-start COMMAND check-thread-start "$<TARGET_FILE:check-thread-start-driver>")
add_executable(check-publication CheckPublication.cpp)
qt_add_resources(check-publication "publication_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}" FILES ${catalog_files})
target_link_libraries(check-publication PRIVATE treemcp_core)
treemcp_set_warnings(check-publication)
add_test(NAME scheduler.publication COMMAND check-publication)

add_executable(check-ignore-pattern CheckIgnorePattern.cpp)
target_link_libraries(check-ignore-pattern PRIVATE treemcp_core)
treemcp_set_warnings(check-ignore-pattern)
add_test(NAME workspace.ignore-pattern COMMAND check-ignore-pattern)

add_executable(check-entry-replacement CheckEntryReplacement.cpp)
target_link_libraries(check-entry-replacement PRIVATE treemcp_core)
treemcp_set_warnings(check-entry-replacement)
add_test(NAME workspace.entry-replacement COMMAND check-entry-replacement)

set(protocol_tests workspace.filters search.scanner-budget search.scanner-failure scheduler.workers scheduler.thread-start search.query-compile bootstrap.runtime bootstrap.cli bootstrap.broken-grammar protocol.decoder protocol.stdio search.stdio
    workspace.ignore-pattern workspace.entry-replacement scheduler.publication)
if(TEST search.scanner-oom)
    list(APPEND protocol_tests search.scanner-oom)
endif()
find_package(Python3 3.10 COMPONENTS Interpreter)
if(Python3_Interpreter_FOUND)
    if(CMAKE_NM AND (CMAKE_SYSTEM_NAME STREQUAL "Linux" OR MINGW))
        set(scanner_archives)
        foreach(grammar IN LISTS grammar_targets)
            list(APPEND scanner_archives "$<TARGET_FILE:${grammar}>")
        endforeach()
        add_test(NAME search.scanner-imports COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/check_scanner_imports.py" "${CMAKE_NM}" ${scanner_archives})
    endif()
    add_test(NAME docs.examples COMMAND "${Python3_EXECUTABLE}" -B
        "${PROJECT_SOURCE_DIR}/scripts/check_docs.py" "$<TARGET_FILE:treemcp>")
    list(APPEND protocol_tests docs.examples)
    if(WIN32 OR (CMAKE_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64" AND EXISTS "/lib64/ld-linux-x86-64.so.2"))
        add_test(NAME installer.local-release COMMAND "${Python3_EXECUTABLE}"
            -B "${CMAKE_CURRENT_SOURCE_DIR}/check_installer.py" "$<TARGET_FILE:treemcp>")
        add_test(NAME installer.inputs COMMAND "${Python3_EXECUTABLE}"
            -B "${CMAKE_CURRENT_SOURCE_DIR}/check_release_inputs.py")
        list(APPEND protocol_tests installer.local-release installer.inputs)
    endif()
    add_test(NAME workspace.read-only COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_read_only.py" "$<TARGET_FILE:treemcp>")
    list(APPEND protocol_tests workspace.read-only)
    add_test(NAME search.cli COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_cli.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME workspace.source-limits COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_source_limits.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.analysis COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_analysis.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.repository COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_symbols.py" "$<TARGET_FILE:treemcp>" --repository)
    add_test(NAME search.inspection COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_symbols.py" "$<TARGET_FILE:treemcp>" --inspection)
    add_test(NAME search.symbols COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_symbols.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.plan COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_plan.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.trials COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_trials.py" "$<TARGET_FILE:treemcp>")
    list(APPEND protocol_tests search.trials)
    add_test(NAME search.graph COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_graph.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.skeleton COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_skeleton.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME search.queries COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_search_queries.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME workspace.stdio COMMAND "${Python3_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/check_workspace.py" "$<TARGET_FILE:treemcp>")
    add_test(NAME workspace.ignore COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_ignore.py" "$<TARGET_FILE:treemcp>")
    foreach(suite correctness corpus)
        add_test(NAME batch.${suite} COMMAND "${Python3_EXECUTABLE}"
            -B "${CMAKE_CURRENT_SOURCE_DIR}/check_batch.py" "$<TARGET_FILE:treemcp>" "${suite}")
    endforeach()
    add_test(NAME scheduler.stdio COMMAND "${Python3_EXECUTABLE}"
        -B "${CMAKE_CURRENT_SOURCE_DIR}/check_concurrency.py" "$<TARGET_FILE:treemcp>")
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux" OR MINGW)
        add_executable(check-stdio-gates CheckStdioGates.cpp)
        qt_add_resources(check-stdio-gates "stdio_gates_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}"
            FILES ${catalog_files})
        target_link_libraries(check-stdio-gates PRIVATE treemcp_core)
        target_link_options(check-stdio-gates PRIVATE "LINKER:--wrap=ts_query_new"
            "LINKER:--wrap=_ZN7treemcp9Scheduler6submitERK10QJsonValueSt8functionIFvvEE"
            "LINKER:--wrap=_ZNK7treemcp13WorkspaceNode4readEPcx"
            "LINKER:--wrap=_ZN7treemcp13WorkspaceGlob7compileE7QString")
        if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_SIZEOF_VOID_P EQUAL 8)
            target_compile_definitions(check-stdio-gates PRIVATE TREEMCP_WRAP_QT_ARRAY)
            target_link_options(check-stdio-gates PRIVATE "LINKER:--wrap=_ZN10QArrayData8allocateEPPS_xxxNS_16AllocationOptionE")
        endif()
        treemcp_set_warnings(check-stdio-gates)
        add_test(NAME scheduler.stdio-gates COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/check_stdio_gates.py" "$<TARGET_FILE:check-stdio-gates>" "$<TARGET_FILE:treemcp>")
        list(APPEND protocol_tests scheduler.stdio-gates)
    endif()
    add_test(NAME benchmark.mixed COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/check_benchmark.py")
    add_test(NAME benchmark.thresholds COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/check_search_thresholds.py")
    list(APPEND protocol_tests benchmark.mixed benchmark.thresholds)
    if(TREEMCP_SEARCH_PROFILE)
        add_test(NAME benchmark.serialization COMMAND "${Python3_EXECUTABLE}"
            -B "${CMAKE_CURRENT_SOURCE_DIR}/check_benchmark.py" "$<TARGET_FILE:treemcp>")
        list(APPEND protocol_tests benchmark.serialization)
    endif()
    list(APPEND protocol_tests scheduler.stdio search.cli search.plan search.analysis search.symbols search.inspection search.repository search.queries search.skeleton search.graph workspace.source-limits workspace.stdio workspace.ignore batch.correctness batch.corpus)
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_executable(check-batch-work CheckBatchWork.cpp)
    qt_add_resources(check-batch-work "batch_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}"
        FILES ${catalog_files})
    target_link_libraries(check-batch-work PRIVATE treemcp_core)
    target_link_options(check-batch-work PRIVATE "LINKER:--wrap=read"
        "LINKER:--wrap=ts_parser_parse_with_options" "LINKER:--wrap=ts_tree_delete" "LINKER:--wrap=readdir")
    treemcp_set_warnings(check-batch-work)
    add_test(NAME batch.shared-work COMMAND check-batch-work)
    set_tests_properties(batch.shared-work PROPERTIES TIMEOUT 30)

    add_executable(check-parallel-search CheckParallelSearch.cpp)
    qt_add_resources(check-parallel-search "parallel_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}"
        FILES ${catalog_files})
    target_link_libraries(check-parallel-search PRIVATE treemcp_core)
    target_link_options(check-parallel-search PRIVATE
        "LINKER:--wrap=read" "LINKER:--wrap=readdir" "LINKER:--wrap=ts_tree_delete")
    treemcp_set_warnings(check-parallel-search)
    add_test(NAME search.parallel-order COMMAND check-parallel-search)
    set_tests_properties(search.parallel-order PROPERTIES TIMEOUT 30)

    add_executable(check-changed-read CheckChangedRead.cpp)
    target_link_libraries(check-changed-read PRIVATE treemcp_core)
    target_link_options(check-changed-read PRIVATE "LINKER:--wrap=read")
    treemcp_set_warnings(check-changed-read)
    add_test(NAME workspace.changed-read COMMAND check-changed-read)

    add_executable(check-traversal CheckTraversal.cpp)
    qt_add_resources(check-traversal "traversal_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}"
        FILES ${catalog_files})
    target_link_libraries(check-traversal PRIVATE treemcp_core)
    target_link_options(check-traversal PRIVATE
        "LINKER:--wrap=readdir" "LINKER:--wrap=fstat" "LINKER:--wrap=fstatat" "LINKER:--wrap=fstatfs"
        "LINKER:--wrap=openat" "LINKER:--wrap=__openat_2" "LINKER:--wrap=_ZNK23QRegularExpressionMatch7isValidEv")
    treemcp_set_warnings(check-traversal)
    add_test(NAME workspace.traversal-limits COMMAND check-traversal)
    set_tests_properties(workspace.traversal-limits PROPERTIES TIMEOUT 30)
elseif(WIN32)
    add_executable(check-changed-read CheckWindowsChangedRead.cpp)
    target_link_libraries(check-changed-read PRIVATE treemcp_core)
    treemcp_set_warnings(check-changed-read)
    add_test(NAME workspace.changed-read COMMAND check-changed-read)
    list(APPEND protocol_tests workspace.changed-read)
endif()

if(TREEMCP_ENABLE_SANITIZERS)
    add_executable(check-request-cleanup CheckRequestCleanup.cpp)
    qt_add_resources(check-request-cleanup "cleanup_catalog" PREFIX "/" BASE "${PROJECT_SOURCE_DIR}" FILES ${catalog_files})
    target_link_libraries(check-request-cleanup PRIVATE treemcp_core)
    treemcp_set_warnings(check-request-cleanup)
    add_test(NAME search.request-cleanup COMMAND check-request-cleanup)
    set_tests_properties(search.request-cleanup PROPERTIES TIMEOUT 30)
    add_executable(check-session-memory CheckSessionMemory.cpp)
    target_link_libraries(check-session-memory PRIVATE treemcp_core)
    treemcp_set_warnings(check-session-memory)
    add_test(NAME protocol.session-memory COMMAND check-session-memory)
endif()

set_tests_properties(${protocol_tests} PROPERTIES TIMEOUT 30)
if(WIN32 AND TEST installer.local-release)
    # Each install, repair and upgrade starts a separate PowerShell process.
    set_tests_properties(installer.local-release PROPERTIES TIMEOUT 90)
endif()
if(TARGET check-stdio-gates)
    set_tests_properties(scheduler.stdio-gates PROPERTIES TIMEOUT 60)
endif()
if(Python3_Interpreter_FOUND)
    # Each parity assertion also starts a fresh CLI process. Sanitizer
    # initialization across the sixteen grammar matrices dominates these suites.
    if(TREEMCP_ENABLE_SANITIZERS)
        set_tests_properties(search.symbols search.inspection search.repository search.graph search.trials
            PROPERTIES TIMEOUT 120)
    endif()
    if(TREEMCP_ENABLE_TSAN)
        set_tests_properties(batch.correctness PROPERTIES TIMEOUT 90)
        # An explicit graph run also starts the TSan runtime for every CLI comparison.
        set_tests_properties(search.graph PROPERTIES TIMEOUT 120)
    endif()
    set_tests_properties(workspace.source-limits PROPERTIES TIMEOUT 300)
    set_tests_properties(batch.corpus PROPERTIES TIMEOUT 600)
endif()
if(WIN32)
    get_filename_component(compiler_directory "${CMAKE_CXX_COMPILER}" DIRECTORY)
    set_tests_properties(${protocol_tests} PROPERTIES ENVIRONMENT_MODIFICATION
        "PATH=path_list_prepend:$<TARGET_FILE_DIR:Qt6::Core>;PATH=path_list_prepend:${compiler_directory}")
endif()
