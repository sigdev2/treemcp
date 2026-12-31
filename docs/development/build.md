# Build from source

Run the commands from the checkout root. Use CMake 3.22+, C++20
compiler, and Qt Core development files 6.4.1+. Install Python 3.10+ **before
configuring** to include the Python-driven CTest suites. Compilation itself
works offline with the vendored parsers.
The local installer test uses Windows PowerShell 5.1 with .NET Framework
4.7.2+ on Windows and `openssl` and `script` (util-linux) on Linux or WSL.
It generates a disposable key and runs without GitHub access.

| Environment | Configure the shell | Build and run CTest |
| --- | --- | --- |
| Windows x64 | Add CMake, the Qt kit's matching MinGW compiler and `mingw32-make` to `PATH`. Set `CMAKE_PREFIX_PATH` to the Qt kit root. | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 windows-release` |
| Linux or WSL | Install GCC and Ninja. For a non-system Qt kit, set `CMAKE_PREFIX_PATH` to its root. | `bash scripts/build-linux.sh linux-release` |
| WSL from Windows | Ensure tools and Linux Qt are discoverable inside the default WSL distribution. | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-wsl.ps1 linux-release` |

With no preset argument the helpers build Debug. For manual builds run
`cmake --preset <preset>`, `cmake --build --preset <preset>` and
`ctest --preset <preset>`. Output is under `build/<preset>`.

Keep machine-specific paths in the environment or copy a template into the
ignored `.local` directory. Edit it and source it in the shell running the build.
Use `. ./.local/windows.ps1` in PowerShell or `source .local/linux.sh` in Bash.
If Windows blocks local scripts, run `Set-ExecutionPolicy -Scope Process Bypass` in that shell before loading the template. WSL uses its own shell settings. [Windows template](../../config/windows.ps1.example) · [Linux template](../../config/linux.sh.example)

Set `CMAKE_BUILD_PARALLEL_LEVEL` for build parallelism. Set `CC` and `CXX`
before configuring a fresh tree. Use a new build directory when switching Qt
kits or compilers. Private `CMakeUserPresets.json` entries can inherit public
presets and define matching configure, build and test presets.

## Stage and package

Build on the target OS. For example, after a Linux Release build run the following commands.

```sh
cmake --install build/linux-release --prefix install/linux-release --strip
./install/linux-release/bin/treemcp --self-check
cpack --config build/linux-release/CPackConfig.cmake
```

On Windows substitute `windows-release` and run `bin/treemcp.exe`. Install
into a fresh directory. CPack writes the ZIP or tar.gz under
`build/<preset>/packages`. Windows keeps runtime DLLs beside the executable.
Linux uses executable-relative library paths and the host loader and glibc,
so build on the oldest supported distribution. A distribution supplying its
own runtime libraries may set `TREEMCP_BUNDLE_RUNTIME=OFF`.

Keep `TREEMCP_SEARCH_PROFILE=OFF` for packaging. CPack rejects instrumented
builds even when the profile output directory is unset. Enabling both
`TREEMCP_RELEASE_AUDIT` and `TREEMCP_SEARCH_PROFILE` fails at configure time.
Use a separate build directory for [profiling](search-performance.md#profile-a-test-build).

For publishable packages configure Release with `-DTREEMCP_RELEASE_AUDIT=ON`,
runtime bundling, Python 3.10+ and the reference Qt/compiler kit. CPack then
checks native providers and produces an archive-derived SBOM. [Dependency audit](dependencies.md#reference-package-audit) · [Publication](publication.md)
