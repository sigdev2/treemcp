# Install and update

The **TreeMCP 1.1.0** installers target the `v1.1.0` release. They install
for your account and need no GitHub CLI or GitHub login. Before the release
assets are published, [build this checkout](../development/build.md).

Use the script from a trusted checkout of the tag or download it below
into an empty directory you control. Review the script before running it.
It contains the public key used to verify the release. An untrusted copy
of the script could replace that key.

**Windows x64** · PowerShell

```powershell
Invoke-WebRequest -UseBasicParsing -ErrorAction Stop https://raw.githubusercontent.com/sigdev2/treemcp/v1.1.0/scripts/install.ps1 -OutFile install.ps1
```

After review, run `.\install.ps1` in Windows PowerShell 5.1. It uses the
built-in .NET signature verifier. If your execution policy blocks the
script, use the [manual installation](#manual-installation) instructions.

**Linux x86-64, including WSL** · Bash

Use glibc 2.35 or newer, curl and the OpenSSL command-line tool. When
OpenSSL is missing, the installer shows the system package command and
asks for confirmation on the terminal. Only `y` or `yes` approves it.
The package manager may ask for administrator credentials or confirmation.
On unattended systems, install OpenSSL first. Without consent, a supported
package manager or a working verifier, installation stops.

```bash
curl -q -fsSL --proto '=https' https://raw.githubusercontent.com/sigdev2/treemcp/v1.1.0/scripts/install.sh -o install.sh
```

After review, run `bash ./install.sh && export PATH="$HOME/.local/bin:$PATH"`.

Both installers verify `SHA256SUMS.sig` against `SHA256SUMS` before
downloading the archive. They require a matching version, verify the archive
SHA-256 before extraction and run a self-check before switching versions.
Run `treemcp --version` and expect `treemcp 1.1.0`.

Run under an account with read access to the required projects.
See [Windows permissions and the optional Linux container](../development/security.md#runtime-isolation-policy)
for the deployment profiles available in builds from this checkout.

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

If an OpenCode directory exists, selecting it can create its missing `skills`
subdirectory. The installer only offers existing `skills` directories for
Claude and Agents. With no available destination or no interactive input,
installation finishes without copying the skill. You can also
[install it manually and configure the MCP server](opencode.md).

### Updating the skill

The installer uses the skill from the same verified release as TreeMCP. It
records that release in `structural-search/.treemcp-version` and compares
all installed files with the package on each run. A matching copy needs no
action, even if it predates the version file.

- Choose **Update** by number to replace a different version or an older
  unversioned copy. **Repair** restores changed or missing files when the
  recorded version already matches.
- If several copies need attention, choose `a` to update them all. This
  leaves empty destinations alone.
- Each replacement moves the old directory, including local edits, to
  `.structural-search.backup.<id>` under the same `skills` directory.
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

Run the installer from the target release tag to update, then restart
running clients. Repeating the same script checks the same version.
Release directories are kept for running processes.
When reusing a release directory, the installer compares its files with a
freshly downloaded, checksum-verified archive before running the installed
self-check. If they differ, stop clients using that release and move the
affected directory aside. If the stable symlink (Linux) or `bin` junction
(Windows) points there, remove the dangling link before rerunning the installer.
On Linux, an absolute `XDG_DATA_HOME` replaces `~/.local/share`. An empty
or relative value uses the default.
You can remove older versions after restarting your clients. For a previous
manual installation, point your MCP client at the stable path above. If a
different command already occupies that path, move it before installing.

## Manual installation

Download and verify the [1.1.0 release assets](https://github.com/sigdev2/treemcp/releases/tag/v1.1.0),
then extract the archive for your platform. Keep its directories together
and run `bin/treemcp --self-check` (`bin\treemcp.exe --self-check` on Windows).

## Verify downloaded packages

Put both archives, both `.cdx.json` software inventories, `SHA256SUMS`
and `SHA256SUMS.sig` in a clean directory. Place a trusted copy of
`install.sh` beside them. In Bash with OpenSSL and GNU sha256sum, extract
the pinned public key, check the 384-byte RSA signature and verify all four
hashes.

```bash
sed -n '/^-----BEGIN CERTIFICATE-----$/,/^-----END CERTIFICATE-----$/p' install.sh |
  openssl x509 -pubkey -noout > release.pub &&
  test "$(wc -c < SHA256SUMS.sig)" -eq 384 &&
  openssl dgst -sha256 -verify release.pub -signature SHA256SUMS.sig SHA256SUMS &&
  sha256sum --check --strict SHA256SUMS
```

Expect a verified signature and four lines ending in `OK`. Check that the
filenames match version 1.1.0 before extracting the archive.

For an independent check of the build workflow, also download
`SHA256SUMS.sigstore.json`. This optional check uses GitHub CLI with
attestation support. Set `COMMIT` to the independently reviewed
40-character Git commit for the release.

```bash
repo=sigdev2/treemcp
gh attestation verify SHA256SUMS -R "$repo" --bundle SHA256SUMS.sigstore.json \
  --signer-workflow "$repo/.github/workflows/ci.yml" --source-ref refs/tags/v1.1.0 \
  --source-digest "${COMMIT:?set expected commit}" --deny-self-hosted-runners
```

The matching SBOM identifies every packaged file, the target of each
library symlink and the provider of each native library.
