# Install or update TreeMCP 2.0.0

## Use an installer

Check [the v2.0.0 release](https://github.com/sigdev2/treemcp/releases?q=tag%3Av2.0.0)
first. If it is empty or lacks `SHA256SUMS.sig`, [build from source](#build-from-source).
For an existing installation, [check the current path](#paths-and-updates) before updating.

Copy the whole command for your shell. It downloads the installer for this
version into a temporary file, verifies its SHA-256 before running it and
removes the file on exit. The installer checks the manifest signature and
archive hash, then runs a self-check before switching the active command.
Use a trusted copy of this guide and confirm the version, installer hash
and key status independently of the download host.

Run from your project root to see [OpenCode skill options](#optional-opencode-skill).
Press Enter to skip the skill. After installation, [check the version](#check-the-installation)
and restart clients.

### Windows x64

In Windows PowerShell 5.1, run

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $expected = 'f36b37bdc8652a46c44c82e254ca57f9912f7963f97e11b73ea6182f62452b90'
    $file = [IO.Path]::GetTempFileName()
    try {
        Invoke-WebRequest -UseBasicParsing 'https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-install.ps1' -OutFile $file
        $bytes = [IO.File]::ReadAllBytes($file)
        if ((Get-FileHash -InputStream ([IO.MemoryStream]::new($bytes)) -Algorithm SHA256).Hash -ne $expected) { throw 'Installer mismatch' }
        & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($bytes)))
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
}
```

If your policy restricts scripts, use [manual installation](#manual-installation).

### Linux x86-64 and WSL

Use Bash, glibc 2.35+, curl, GNU tar, gzip, coreutils, diffutils, grep,
`flock` and OpenSSL. If OpenSSL is missing, the installer may ask for
approval to install it using the system package manager.

```bash
(
  file=$(mktemp) || exit 1
  trap 'rm -f -- "$file"' EXIT
  expected=14e7b316a9aa409fc91d6961b0705fc2e3f14c0d3e1a282abab464a60f6eaa9e
  curl -q -fsSL --proto '=https' --proto-redir '=https' \
    'https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-install.sh' -o "$file" &&
    printf '%s  %s\n' "$expected" "$file" | sha256sum --check --strict - &&
    bash "$file"
) && { [[ $PATH == "$HOME/.local/bin:"* ]] || export PATH="$HOME/.local/bin:$PATH"; }
```

### Installer options

To review the code or use options, download `treemcp-2.0.0-install.ps1` or
`treemcp-2.0.0-install.sh` from the same release into a private directory.
Compare `Get-FileHash` or `sha256sum` with the corresponding `expected`
value above. Stop on any mismatch. Save the verified file as `install.ps1`
or `install.sh` and run it from that directory.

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

The installer also recognizes the original TreeMCP skill header with its
`.treemcp-version` file. If an older manual copy has no version, move the
entire folder outside `skills` to preserve your edits, then run the command
again and choose that location. [Update the server entry](opencode.md#install-in-a-project)
if your client still passes `.` as the workspace root.

## Paths and updates

Use the stable executable path in your MCP client. Expand it to an absolute path.

| Platform | Executable | Release directories |
| --- | --- | --- |
| Windows x64 | `%LOCALAPPDATA%\Programs\TreeMCP\bin\treemcp.exe` | `%LOCALAPPDATA%\Programs\TreeMCP\treemcp-<version>-win64` |
| Linux x86-64 and WSL | `~/.local/bin/treemcp` | `~/.local/share/treemcp/treemcp-<version>-Linux` by default |

Run `Get-Command treemcp.exe -All` in PowerShell or `type -a treemcp` in
Bash to check which copy runs. If a manual installation occupies the stable
path, back it up and move it aside first. Remove stale directories from
`PATH` and point your client at the stable path. The installer leaves
unrelated commands alone.

The Windows installer adds its directory to your user `PATH`. On Linux
the command adds `$HOME/.local/bin` to the current shell and the installer
updates Bash startup files if that directory was missing. An absolute
`XDG_DATA_HOME` overrides the Linux data directory.

Use the [command for the desired release](#use-an-installer) to update.
Repeating this command checks the same version. The installer refuses to
replace a newer active release. Check the version in a new terminal and
restart clients before removing unused release directories.

## Repair an installation

Rerun the same installer to restore a missing command link. If it reports
changed files, stop clients and use the repair option above. Check the
backup path it prints before removing any local edits. Repair the skill
[separately](#updating-the-skill). If a hash or signature check fails, stop.
Confirm the signing key is still trusted before retrying. The installer
cannot detect revoked keys.

## Manual installation

Download the archive for your platform, `SHA256SUMS` and `SHA256SUMS.sig`
from [the v2.0.0 release](https://github.com/sigdev2/treemcp/releases?q=tag%3Av2.0.0).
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
