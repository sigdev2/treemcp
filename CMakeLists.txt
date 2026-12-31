cmake_minimum_required(VERSION 3.22)

project(treemcp VERSION 2.0.0 LANGUAGES C CXX)

if(PROJECT_SOURCE_DIR STREQUAL PROJECT_BINARY_DIR)
    message(FATAL_ERROR "Use a separate build directory, for example cmake --preset linux-debug.")
endif()

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

include(CTest)
include(GNUInstallDirs)
include(cmake/Warnings.cmake)
include(cmake/Sanitizers.cmake)
option(TREEMCP_SEARCH_PROFILE "Collect search phase timings in a test build" OFF)
option(TREEMCP_RELEASE_AUDIT "Package the reference runtime with notices and a CycloneDX SBOM" OFF)
if(TREEMCP_SEARCH_PROFILE AND TREEMCP_RELEASE_AUDIT)
    message(FATAL_ERROR "TREEMCP_RELEASE_AUDIT requires TREEMCP_SEARCH_PROFILE=OFF. Use a separate build for profiling.")
endif()

# Keep checkout paths out of diagnostics and debug metadata in project-built objects.
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    add_compile_options("-ffile-prefix-map=${PROJECT_SOURCE_DIR}=."
        "-ffile-prefix-map=${PROJECT_BINARY_DIR}=./build")
endif()

include(cmake/Dependencies.cmake)
find_package(Threads REQUIRED)

configure_file(cmake/Version.hpp.in generated/treemcp/Version.hpp @ONLY)

add_library(treemcp_core STATIC
    src/app/SelfCheck.cpp
    src/languages/LanguageRegistry.cpp
    src/mcp/Framer.cpp
    src/mcp/JsonRpc.cpp
    src/scheduler/Scheduler.cpp
    src/scheduler/StartThread.cpp
    src/scheduler/WorkerCount.cpp
    src/mcp/Session.cpp
    src/mcp/StdioServer.cpp
    src/mcp/Tools.cpp
    src/search/BatchSearch.cpp
    src/search/SearchCatalog.cpp
    src/search/ScanMetadata.cpp
    src/search/SearchPlan.cpp
    src/search/SearchResult.cpp
    src/search/NodeAt.cpp
    src/search/FileMetrics.cpp
    src/search/Documentation.cpp
    src/search/References.cpp
    src/search/QueryExplanation.cpp
    src/search/Definitions.cpp
    src/search/DefinitionQueries.cpp
    src/search/DeclarationSelector.cpp
    src/search/DeclarationSource.cpp
    src/search/FileGroup.cpp
    src/search/CallGraph.cpp
    src/search/GraphBindings.cpp
    src/search/GraphCollector.cpp
    src/search/GraphIndex.cpp
    src/search/GraphResolver.cpp
    src/search/ModulePaths.cpp
    src/search/ModuleImports.cpp
    src/search/RustModules.cpp
    src/search/Repository.cpp
    src/search/TestDiscovery.cpp
    src/search/FileSkeleton.cpp
    src/search/GrammarRules.cpp
    src/search/Matches.cpp
    src/search/Query.cpp
    src/search/SingleFile.cpp
    src/workspace/IgnorePattern.cpp
    src/workspace/Workspace.cpp
    src/workspace/WorkspaceFilter.cpp
    src/workspace/WorkspaceScan.cpp
    src/workspace/WorkspaceNode.cpp
)
if(TREEMCP_SEARCH_PROFILE)
    target_sources(treemcp_core PRIVATE src/search/SearchProfile.cpp)
    target_compile_definitions(treemcp_core PUBLIC TREEMCP_SEARCH_PROFILE)
endif()
if(WIN32)
    target_sources(treemcp_core PRIVATE src/workspace/WorkspaceWindows.cpp)
    target_link_libraries(treemcp_core PRIVATE ntdll)
else()
    target_sources(treemcp_core PRIVATE src/workspace/WorkspacePosix.cpp)
endif()
target_include_directories(treemcp_core PUBLIC src/app src/languages src/mcp src/search src/scheduler src/workspace "${PROJECT_BINARY_DIR}/generated")
target_link_libraries(treemcp_core PUBLIC Qt6::Core tree_sitter ${grammar_targets})
target_link_libraries(treemcp_core PRIVATE yyjson Threads::Threads)
treemcp_set_warnings(treemcp_core)

add_executable(treemcp src/main.cpp)
if(WIN32)
    target_sources(treemcp PRIVATE assets/treemcp.rc)
    set_source_files_properties(assets/treemcp.rc PROPERTIES
        INCLUDE_DIRECTORIES "${PROJECT_SOURCE_DIR}/assets"
        OBJECT_DEPENDS "${PROJECT_SOURCE_DIR}/assets/TreeMCP-icon.ico")
endif()
set(tool_descriptors schemas/languages.json schemas/query_validate.json schemas/syntax_tree.json
    schemas/symbol_search.json schemas/structural_search.json schemas/batch_search.json schemas/check_workspace.json schemas/release_workspace.json)
qt_add_resources(treemcp "tool_catalog" PREFIX "/" FILES ${tool_descriptors})
target_link_libraries(treemcp PRIVATE treemcp_core)
treemcp_set_warnings(treemcp)

if(BUILD_TESTING)
    add_subdirectory(tests)
endif()
if(TREEMCP_ENABLE_FUZZING)
    add_subdirectory(tests/fuzz)
endif()

include(cmake/Deployment.cmake)
# Keep the offline user guide and its linked resources. Never copy whole
# checkout directories, which may also contain local settings or test data.
install(FILES LICENSE DESTINATION "${CMAKE_INSTALL_DOCDIR}")
install(FILES assets/TreeMCP-logo.png DESTINATION "${CMAKE_INSTALL_DOCDIR}/assets")
# Keep local links in Git. In the offline guide, pin unbundled pages to this release.
function(install_guide page)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PROJECT_SOURCE_DIR}/${page}")
    file(READ "${PROJECT_SOURCE_DIR}/${page}" guide)
    get_filename_component(directory "${page}" DIRECTORY)
    set(repository "https://github.com/sigdev2/treemcp/blob/v${PROJECT_VERSION}")
    foreach(target docs/development CONTRIBUTING.md SECURITY.md)
        file(RELATIVE_PATH link "${PROJECT_SOURCE_DIR}/${directory}" "${PROJECT_SOURCE_DIR}/${target}")
        string(REPLACE "](${link}" "](${repository}/${target}" guide "${guide}")
    endforeach()
    set(output "${PROJECT_BINARY_DIR}/generated/guide/${page}")
    # Supply the final LF in the template so CMake writes it once on both platforms.
    string(REGEX REPLACE "\n$" "" guide "${guide}")
    file(CONFIGURE OUTPUT "${output}" CONTENT "@guide@\n" @ONLY NEWLINE_STYLE LF)
    install(FILES "${output}" DESTINATION "${CMAKE_INSTALL_DOCDIR}/${directory}")
endfunction()
foreach(page README.md docs/user/README.md docs/user/install.md docs/user/opencode.md docs/user/tools.md)
    install_guide("${page}")
endforeach()
install(FILES ${tool_descriptors} DESTINATION "${CMAKE_INSTALL_DOCDIR}/schemas")
set(opencode integrations/opencode-v2)
set(skill "${opencode}/.opencode/skills/structural-search")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PROJECT_SOURCE_DIR}/${skill}/SKILL.md")
file(STRINGS "${skill}/SKILL.md" skill_version REGEX "^version:")
if(NOT skill_version STREQUAL "version: \"${PROJECT_VERSION}\"")
    message(FATAL_ERROR "Set the structural-search SKILL.md version to ${PROJECT_VERSION}.")
endif()
install(FILES "${opencode}/opencode.json" DESTINATION "${CMAKE_INSTALL_DOCDIR}/${opencode}")
install(FILES "${skill}/SKILL.md" DESTINATION "${CMAKE_INSTALL_DOCDIR}/${skill}")
install(FILES "${skill}/references/cli-call.md" "${skill}/references/requests.md" "${skill}/references/workflows.md"
    DESTINATION "${CMAKE_INSTALL_DOCDIR}/${skill}/references")
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    install(FILES config/linux-isolated.py DESTINATION "${CMAKE_INSTALL_DOCDIR}/config")
endif()
foreach(dependency tree-sitter tree-sitter-cpp tree-sitter-python tree-sitter-c tree-sitter-rust
        tree-sitter-javascript tree-sitter-typescript tree-sitter-go tree-sitter-java tree-sitter-ruby
        tree-sitter-kotlin tree-sitter-swift tree-sitter-php tree-sitter-haskell tree-sitter-zig
        tree-sitter-c-sharp yyjson)
    install(FILES "third_party/${dependency}/LICENSE"
        DESTINATION "${CMAKE_INSTALL_DOCDIR}/third_party/${dependency}")
endforeach()
install(FILES third_party/tree-sitter/lib/src/unicode/LICENSE
    DESTINATION "${CMAKE_INSTALL_DOCDIR}/third_party/tree-sitter/unicode")

set(CPACK_PACKAGE_NAME treemcp)
set(CPACK_PACKAGE_VERSION "${PROJECT_VERSION}")
set(CPACK_PACKAGE_DIRECTORY "${PROJECT_BINARY_DIR}/packages")
set(CPACK_STRIP_FILES ON)
if(TREEMCP_RELEASE_AUDIT)
    if(MINGW)
        target_link_options(treemcp PRIVATE "LINKER:--no-insert-timestamp")
    endif()
    if(NOT TREEMCP_BUNDLE_RUNTIME OR NOT CMAKE_BUILD_TYPE STREQUAL "Release")
        message(FATAL_ERROR "Release auditing requires a bundled Release build.")
    endif()
    find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
    get_target_property(qt_release_library Qt6::Core IMPORTED_LOCATION_RELEASE)
    foreach(step Prepare Inventory)
        configure_file("cmake/Package${step}.cmake.in" "Package${step}.cmake" @ONLY)
    endforeach()
    set(CPACK_PRE_BUILD_SCRIPTS "${PROJECT_BINARY_DIR}/PackagePrepare.cmake")
    set(CPACK_POST_BUILD_SCRIPTS "${PROJECT_BINARY_DIR}/PackageInventory.cmake")
endif()
if(WIN32)
    set(CPACK_GENERATOR ZIP)
else()
    set(CPACK_GENERATOR TGZ)
endif()
include(CPack)
if(TREEMCP_SEARCH_PROFILE)
    configure_file(cmake/RejectProfilePackage.cmake "${CPACK_OUTPUT_CONFIG_FILE}" COPYONLY)
endif()
# CPack's source directory walk does not honor Git ignores.
configure_file(cmake/RejectSourcePackage.cmake "${CPACK_SOURCE_OUTPUT_CONFIG_FILE}" COPYONLY)
