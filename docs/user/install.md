# Install and update

## Stable download

For **1.0.0**, choose the [Windows ZIP](https://github.com/sigdev2/treemcp/releases/download/v1.0.0/treemcp-1.0.0-win64.zip)
or [Linux / WSL archive](https://github.com/sigdev2/treemcp/releases/download/v1.0.0/treemcp-1.0.0-Linux.tar.gz).
Check the SHA-256 against a trusted copy of [SHA256SUMS](https://github.com/sigdev2/treemcp/releases/download/v1.0.0/SHA256SUMS)
using `Get-FileHash` in PowerShell or `sha256sum` on Linux. Stop if it differs.
Extract the archive into a new folder, keep the files together and add its
`bin` directory to `PATH`. Follow the [1.0.0 guide](https://github.com/sigdev2/treemcp/blob/v1.0.0/README.md).

## Build 1.1.0 from source

For a preview of 1.1.0 before publication, install the
[build prerequisites](https://github.com/sigdev2/treemcp/blob/dev/docs/development/build.md),
then run

```sh
git clone --branch dev --single-branch https://github.com/sigdev2/treemcp.git
cd treemcp
```

| System | Build and test | Install into a new directory |
| --- | --- | --- |
| Windows | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 windows-release` | `cmake --install build/windows-release --prefix install/windows-release --strip` |
| Linux / WSL | `bash scripts/build-linux.sh linux-release` | `cmake --install build/linux-release --prefix install/linux-release --strip` |

Add the installed `bin` directory to `PATH`. Check `treemcp --version`.
For OpenCode, use the [manual setup](opencode.md).

## Install 1.1.0

Check [Releases](https://github.com/sigdev2/treemcp/releases) for **1.1.0**.
If it is missing, [build from source](#build-110-from-source) instead.
The steps below require the published installers.

Use a trusted copy of this guide. Confirm the version, installer hash and
any key revocations with your distributor independently of the download.
Run the commands for your OS in an empty directory only you can write to.
Stop on any error or mismatch.

### Windows x64

```powershell
$ErrorActionPreference = 'Stop'
$asset = 'treemcp-1.1.0-install.ps1'
$expected = 'c2214a00154199d46524fa29898a52b6924ee110dd5246b91205b7eebb56988c'
Invoke-WebRequest -UseBasicParsing "https://github.com/sigdev2/treemcp/releases/download/v1.1.0/$asset" -OutFile $asset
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
asset=treemcp-1.1.0-install.sh
expected=e728c4f647e4071b6a7c8d9139f8691e684babadd0e0766f11f7a92bfa09dd08
curl -q -fsSL --proto '=https' --proto-redir '=https' "https://github.com/sigdev2/treemcp/releases/download/v1.1.0/$asset" -o "$asset" &&
  printf '%s  %s\n' "$expected" "$asset" | sha256sum --check --strict - &&
  mv -- "$asset" install.sh
```

Review the script, then run `bash ./install.sh && export PATH="$HOME/.local/bin:$PATH"`.

### Check the installation

Both installers verify the signature and archive hash. Run `treemcp --version`
and expect `treemcp 1.1.0`. Try a [first search](README.md) or
[connect OpenCode](opencode.md). The offline guide is in
`share/doc/treemcp/docs/user/README.md` inside the release directory.

| Task | Windows PowerShell | Bash |
| --- | --- | --- |
| Show options | `.\install.ps1 -Help` | `bash ./install.sh --help` |
| Install or update without the skill menu | `.\install.ps1 -SkipSkill` | `bash ./install.sh --skip-skill` |
| [Restore damaged files](#repair-an-installation) | `.\install.ps1 -Repair` | `bash ./install.sh --repair` |
| [Verify local files only](#verify-downloaded-packages) | `.\install.ps1 -VerifyOnly` | `bash ./install.sh --verify-only` |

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
Choose **Update** for an older copy or **Repair** for missing or edited files.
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
Only remove old releases after all clients have restarted.

## Repair an installation

Rerun the same installer to restore a missing command link. If it reports
changed files, stop clients and use the repair option above. Check the
backup path it prints before removing any local edits. Repair the skill
[separately](#updating-the-skill). If a hash or signature check fails, stop.
Get current trusted downloads before retrying. Old installers cannot
detect revoked keys.

## Manual installation

Download the matching 1.1.0 assets from [Releases](https://github.com/sigdev2/treemcp/releases).
[Verify the archive](#verify-downloaded-packages). If PowerShell scripts are blocked,
use [Bash or WSL to verify the signature and all six hashes](https://github.com/sigdev2/treemcp/blob/dev/docs/development/publication.md#check-all-release-assets)
or compare `Get-FileHash` with the independently authenticated SHA-256
for the archive. Stop on any mismatch. Extract the verified archive into
a new folder and keep its contents together. Run `bin/treemcp --self-check`
(`bin\treemcp.exe --self-check` on Windows). Point your MCP client at that file.

## Verify downloaded packages

In an empty directory put `SHA256SUMS`, `SHA256SUMS.sig` and your archive
alongside a trusted copy of the corresponding installer. From that directory run
`.\install.ps1 -VerifyOnly` for `treemcp-1.1.0-win64.zip`, or
`bash ./install.sh --verify-only` for `treemcp-1.1.0-Linux.tar.gz`.
The Bash check requires OpenSSL and `sha256sum` to be installed already.
Look for `Verified signature and SHA-256` followed by the archive name.
This check works offline and leaves the installation unchanged.

For a full check of both platforms and the workflow signature see
[release verification](https://github.com/sigdev2/treemcp/blob/dev/docs/development/publication.md#check-all-release-assets).
