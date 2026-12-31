# Install and update

The **TreeMCP 1.1.0** installers target the `v1.1.0` release. They install
for your account and need no GitHub CLI or GitHub login. Before the release
assets are published, [build from source](https://github.com/sigdev2/treemcp/blob/main/docs/development/build.md).

Start from an independently authenticated copy of this guide or the
reviewed release tag. Confirm the version and check for revoked keys with
your distributor before downloading. A digest from the same untrusted
download as the installer cannot authenticate it. You can also use the
[workflow attestation](#verify-downloaded-packages) and the independently
reviewed commit to authenticate the six checksums before running any script.
Use an empty directory writable only by you. Stop on any error or mismatch.

**Windows x64** · PowerShell

```powershell
$ErrorActionPreference = 'Stop'
$asset = 'treemcp-1.1.0-install.ps1'
$expected = 'dc5c9f0c519cc3a4f275406c04d0bc12c8d479c20d51473c3d36c75aa2ca0af1'
Invoke-WebRequest -UseBasicParsing "https://github.com/sigdev2/treemcp/releases/download/v1.1.0/$asset" -OutFile $asset
if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ne $expected) { throw 'Installer mismatch' }
Rename-Item -LiteralPath $asset -NewName install.ps1
```

After review, run `.\install.ps1` in Windows PowerShell 5.1. It uses the
built-in .NET signature verifier. You do not need OpenSSL on Windows.
If your execution policy blocks the script, see
[manual installation](#manual-installation).

**Linux x86-64, including WSL** · Bash

Use glibc 2.35 or newer, curl, GNU tar, gzip, coreutils, diffutils, grep,
`flock` (util-linux) and the OpenSSL command-line tool. When
OpenSSL is missing, the installer shows the system package command and
asks for confirmation on the terminal. Only `y` or `yes` approves it.
It supports apt-get, dnf, yum, zypper and pacman, using sudo if needed.
The package manager may ask for administrator credentials or confirmation.
On unattended systems, install OpenSSL first. Without consent, a supported
package manager or a working verifier, installation stops.

```bash
asset=treemcp-1.1.0-install.sh
expected=56b5451ef7609f7d1533ffb957025c72cc725c9309c6df42c67fb15afd2a5389
curl -q -fsSL --proto '=https' --proto-redir '=https' "https://github.com/sigdev2/treemcp/releases/download/v1.1.0/$asset" -o "$asset" &&
  printf '%s  %s\n' "$expected" "$asset" | sha256sum --check --strict - &&
  mv -- "$asset" install.sh
```

After review, run `bash ./install.sh && export PATH="$HOME/.local/bin:$PATH"`.

Both installers verify `SHA256SUMS.sig` against `SHA256SUMS` before
downloading the archive. They require a matching version, verify the archive
SHA-256 before extraction and run a self-check before switching versions.
Run `treemcp --version` and expect `treemcp 1.1.0`.

| Task | Windows PowerShell | Bash |
| --- | --- | --- |
| Show options | `.\install.ps1 -Help` | `bash ./install.sh --help` |
| Install or update without the skill menu | `.\install.ps1 -SkipSkill` | `bash ./install.sh --skip-skill` |
| [Restore damaged files](#repair-an-installation) | `.\install.ps1 -Repair` | `bash ./install.sh --repair` |
| [Verify local files only](#verify-downloaded-packages) | `.\install.ps1 -VerifyOnly` | `bash ./install.sh --verify-only` |

The offline guide is in `share/doc/treemcp/docs/user/README.md` inside
each release directory. The installer prints its full path.

Run under an account with read access to the required projects.
See [Windows permissions and the optional Linux container](https://github.com/sigdev2/treemcp/blob/main/docs/development/security.md#runtime-isolation-policy)
for deployment options.

## Optional OpenCode skill

To include project-specific locations in the menu, open a terminal in your
project and run the reviewed installer by its absolute path. After installing
TreeMCP, choose a directory by number to copy the
bundled `structural-search` skill and its `references/` files. Press Enter or
choose `0` to skip installation or updates.

See the [OpenCode example](opencode.md) for direct MCP and CLI setup.
The installer leaves your project configuration unchanged. You can skip
this step for [direct MCP or standalone CLI use](README.md).

The installer checks [OpenCode's standard skill locations](https://opencode.ai/docs/skills/#discovery).

- For your account, it checks `~/.config/opencode/skills`, `~/.claude/skills`
  and `~/.agents/skills`. An absolute `XDG_CONFIG_HOME` replaces `~/.config`.
- In the current directory and each parent, it checks `.opencode/skills`,
  `.claude/skills` and `.agents/skills`.

You can select the account location even before the first OpenCode run.
For a new project, create `.opencode` in the project root to include it
in the menu. Selecting an OpenCode location creates missing directories.
The installer only offers existing `skills` directories for Claude and Agents.
With no interactive input, installation finishes without copying the skill.
You can also
[install it manually and configure the MCP server](opencode.md).

### Updating the skill

The `version` field at the top of `structural-search/SKILL.md` identifies
the matching TreeMCP release, including for manual copies. For this
release, look for `version: "1.1.0"` and compare it with `treemcp --version`.
Copy the whole directory when updating manually so the references match.

- Choose **Update** by number to replace an older version. **Repair**
  restores edited files and missing references when the version matches.
  An identical copy needs no action.
- The installer leaves newer versions and unrecognized copies alone.
  If `SKILL.md` is missing or the header is damaged, move that skill
  directory outside `skills` before reinstalling.
- If several copies need attention, choose `a` to update them all. This
  leaves empty destinations alone.
- Each replacement moves the old directory, including local edits, to
  `.structural-search.backup.<id>` next to the `skills` directory.
  The installer prints the backup path. Review any edits before reapplying them.

Skipping leaves existing skills unchanged even if TreeMCP itself was updated.
Run the installer again from the relevant project to bring its skill up to date.

## Paths and updates

Use the stable executable path in your MCP client. Expand it to an absolute path.

| Platform | Executable | Release directories |
| --- | --- | --- |
| Windows x64 | `%LOCALAPPDATA%\Programs\TreeMCP\bin\treemcp.exe` | `%LOCALAPPDATA%\Programs\TreeMCP\treemcp-<version>-win64` |
| Linux x86-64 and WSL | `~/.local/bin/treemcp` | `~/.local/share/treemcp/treemcp-<version>-Linux` by default |

Windows adds the executable directory to your user `PATH` and the current
PowerShell session. The Linux command adds `~/.local/bin` to the current shell's
`PATH`. If that directory was missing, the installer also adds it to `~/.bashrc`
and the active Bash login profile for future terminals.

Verify the new installer and its version using the current trusted guide
before each update. Run that installer, then restart
running clients. Repeating the same script checks the same version.
Release directories are kept for running processes. If a release key is
revoked, discard the affected installers and use the newly authenticated
version. Old copies cannot detect revocation. Only roll back to a release
that your distributor still trusts.
On Linux, an absolute `XDG_DATA_HOME` replaces `~/.local/share`. An empty
or relative value uses the default.
You can remove older versions after restarting your clients. For a previous
manual installation, point your MCP client at the stable path above. If a
different command already occupies that path, move it before installing.

## Repair an installation

Rerun the installer for the same version. It recreates a missing command
link and compares the entire release directory with a fresh verified copy
before running the installed self-check.

If the installer reports unexpected contents, stop clients using that version,
then run `.\install.ps1 -Repair` or `bash ./install.sh --repair`.
The installer tests the new copy, moves the damaged directory to a sibling
named `.treemcp-<version>-<platform>.backup.<id>` and puts the verified
release in its place. The installer prints the backup path. Review any
local edits before deleting the backup. The skill has a separate
[repair option](#updating-the-skill).

If signature or SHA-256 verification fails, stop. Check that the trusted
script and downloads are for the same release. Repair also requires both
checks to pass.

## Manual installation

Download the [1.1.0 release assets](https://github.com/sigdev2/treemcp/releases/tag/v1.1.0)
and [verify them](#verify-downloaded-packages),
then extract the archive for your platform. Keep its directories together
and run `bin/treemcp --self-check` (`bin\treemcp.exe --self-check` on Windows).
Point your MCP client directly at this executable.

## Verify downloaded packages

In an empty directory put `SHA256SUMS`, `SHA256SUMS.sig` and your archive
alongside a trusted copy of the corresponding installer. From that directory run
`.\install.ps1 -VerifyOnly` for `treemcp-1.1.0-win64.zip`, or
`bash ./install.sh --verify-only` for `treemcp-1.1.0-Linux.tar.gz`.
The Bash check requires OpenSSL and `sha256sum` to be installed already.
Look for `Verified signature and SHA-256` followed by the archive name.
This check works offline and leaves the installation unchanged.

### Check all release assets

Put both archives, both `.cdx.json` software inventories, both versioned
installer assets, `SHA256SUMS` and `SHA256SUMS.sig` in a clean directory. Place a trusted copy of
`install.sh` beside them. In Bash with OpenSSL and GNU sha256sum, extract
the pinned public key, check the 384-byte RSA signature and verify all six
hashes.

```bash
sed -n '/^-----BEGIN CERTIFICATE-----$/,/^-----END CERTIFICATE-----$/p' install.sh |
  openssl x509 -pubkey -noout > release.pub &&
  test "$(wc -c < SHA256SUMS.sig)" -eq 384 &&
  openssl dgst -sha256 -verify release.pub -signature SHA256SUMS.sig SHA256SUMS &&
  sha256sum --check --strict SHA256SUMS
```

Expect a verified signature and six lines ending in `OK`. Check that the
filenames match version 1.1.0 before extracting the archive.

For an independent check of the build workflow, also download
`SHA256SUMS.sigstore.json`. This optional check uses GitHub CLI with
attestation support. Set `COMMIT` to the independently reviewed
40-character Git commit for the release.

```bash
repo=sigdev2/treemcp
gh attestation verify SHA256SUMS -R "$repo" --bundle SHA256SUMS.sigstore.json \
  --signer-workflow "$repo/.github/workflows/ci.yml" --source-ref refs/tags/v1.1.0 \
  --source-digest "${COMMIT:?set expected commit}" --deny-self-hosted-runners &&
  sha256sum --check --strict SHA256SUMS
```

The matching SBOM identifies every packaged file, the target of each
library symlink and the provider of each native library.
