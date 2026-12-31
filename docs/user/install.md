# Install TreeMCP 2.0.0

[Build from source](#build-from-source) on Windows x64 or Linux x86-64,
including WSL. When **v2.0.0** appears on the [Releases page](https://github.com/sigdev2/treemcp/releases),
you can also [use an installer](#use-an-installer) or
[install the archive manually](#manual-installation).

## Build from source

Install the [build prerequisites](../development/build.md). Before the
release, build from the checkout containing this guide. Once the tag is
available, you can get the exact release source with

```sh
git clone --branch v2.0.0 --single-branch https://github.com/sigdev2/treemcp.git
cd treemcp
```

Run the build and install commands for your platform from the repository root.

| System | Build and test | Install into a new directory |
| --- | --- | --- |
| Windows | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 windows-release` | `cmake --install build/windows-release --prefix install/windows-release --strip` |
| Linux / WSL | `bash scripts/build-linux.sh linux-release` | `cmake --install build/linux-release --prefix install/linux-release --strip` |

Add the installed `bin` directory to `PATH` and [check the installation](#check-the-installation).
For OpenCode, use the [manual setup](opencode.md).

## Use an installer

Both installers verify the signature and archive hash.
Use a trusted copy of this guide. Confirm the version, installer hash and
any key revocations with your distributor independently of the download.
Run the commands for your OS in an empty directory only you can write to.
Stop on any error or mismatch.

### Windows x64

```powershell
$ErrorActionPreference = 'Stop'
$asset = 'treemcp-2.0.0-install.ps1'
$expected = '8c7b55e315c5639a5c018ae390bba4988a4ca521d73ad386b23236f3db02a8c5'
Invoke-WebRequest -UseBasicParsing "https://github.com/sigdev2/treemcp/releases/download/v2.0.0/$asset" -OutFile $asset
if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ne $expected) { throw 'Installer mismatch' }
Rename-Item -LiteralPath $asset -NewName install.ps1
```

Review the script, then run `.\install.ps1` in Windows PowerShell 5.1.
If your execution policy blocks it, use [manual installation](#manual-installation).

### Linux x86-64 and WSL

Use Bash, glibc 2.35+, curl, GNU tar, gzip, coreutils, diffutils, grep,
`flock` and OpenSSL. If OpenSSL is missing, the installer may ask for
approval to install it using the system package manager.

```bash
asset=treemcp-2.0.0-install.sh
expected=d4322b60b84bea52ec3c9fafd6a2c0bb7d3549a7df03e15a50708a9db91750c2
curl -q -fsSL --proto '=https' --proto-redir '=https' "https://github.com/sigdev2/treemcp/releases/download/v2.0.0/$asset" -o "$asset" &&
  printf '%s  %s\n' "$expected" "$asset" | sha256sum --check --strict - &&
  mv -- "$asset" install.sh
```

Review the script, then run `bash ./install.sh && export PATH="$HOME/.local/bin:$PATH"`.

### Installer options

| Task | Windows PowerShell | Bash |
| --- | --- | --- |
| Show options | `.\install.ps1 -Help` | `bash ./install.sh --help` |
| Install or update without the skill menu | `.\install.ps1 -SkipSkill` | `bash ./install.sh --skip-skill` |
| [Restore damaged files](#repair-an-installation) | `.\install.ps1 -Repair` | `bash ./install.sh --repair` |
| [Verify local files only](#verify-downloaded-packages) | `.\install.ps1 -VerifyOnly` | `bash ./install.sh --verify-only` |

## Check the installation

Run `treemcp --version` and expect `treemcp 2.0.0`. Try a [first search](README.md)
or [connect OpenCode](opencode.md). The offline guide is in
`share/doc/treemcp/docs/user/README.md` inside the installation directory.

## Optional OpenCode skill

Run the verified installer from your project directory to include local
skill locations. Choose a directory by number or press Enter to skip.
The installer leaves `opencode.json` unchanged. Follow [OpenCode setup](opencode.md)
to connect the server.

For a new project create `.opencode` at the root first. You can also install
for your account. The menu shows [supported skill locations](https://opencode.ai/docs/skills/#discovery).
Without interactive input, the installer skips the skill.

### Updating the skill

Check the version in `structural-search/SKILL.md` against `treemcp --version`.
Choose **Update** when offered or **Repair** for missing or edited files.
The installer saves a backup and prints its location. It leaves newer or
unrecognized copies alone. For manual updates copy the entire skill folder,
including `references`.

## Paths and updates

Use the stable executable path in your MCP client. Expand it to an absolute path.

| Platform | Executable | Release directories |
| --- | --- | --- |
| Windows x64 | `%LOCALAPPDATA%\Programs\TreeMCP\bin\treemcp.exe` | `%LOCALAPPDATA%\Programs\TreeMCP\treemcp-<version>-win64` |
| Linux x86-64 and WSL | `~/.local/bin/treemcp` | `~/.local/share/treemcp/treemcp-<version>-Linux` by default |

Open a new terminal after installation. If needed, add `~/.local/bin` to
your shell's `PATH`. Linux honors an absolute `XDG_DATA_HOME` for release
directories. For updates verify the new version's installer, run it and
restart clients. Repeating the same installer checks the same version.
Wait for all clients to restart before removing unused release directories.

## Repair an installation

Rerun the same installer to restore a missing command link. If it reports
changed files, stop clients and use the repair option above. Check the
backup path it prints before removing any local edits. Repair the skill
[separately](#updating-the-skill). If a hash or signature check fails, stop.
Confirm the signing key is still trusted before retrying. The installer
cannot detect revoked keys.

## Manual installation

Download the archive for your platform, `SHA256SUMS` and `SHA256SUMS.sig`
from the **v2.0.0** entry on the [Releases page](https://github.com/sigdev2/treemcp/releases).
[Verify the archive](#verify-downloaded-packages). If PowerShell scripts are blocked,
use [Bash or WSL to verify the signature and all six hashes](../development/publication.md#check-all-release-assets)
or compare `Get-FileHash` with the independently authenticated SHA-256
for the archive. Stop on any mismatch. Extract the verified archive into
a new folder and keep its contents together. From the extracted directory,
run `./bin/treemcp --self-check` (`.\bin\treemcp.exe --self-check` on Windows).
Add the extracted `bin` directory to `PATH` and [check the installation](#check-the-installation).

## Verify downloaded packages

In an empty directory put `SHA256SUMS`, `SHA256SUMS.sig` and your archive
alongside a trusted copy of the corresponding installer. From that directory run
`.\install.ps1 -VerifyOnly` for `treemcp-2.0.0-win64.zip`, or
`bash ./install.sh --verify-only` for `treemcp-2.0.0-Linux.tar.gz`.
The Bash check requires OpenSSL and `sha256sum` to be installed already.
Look for `Verified signature and SHA-256` followed by the archive name.
This check works offline and leaves the installation unchanged.

For a full check of both platforms and the workflow signature see
[release verification](../development/publication.md#check-all-release-assets).
