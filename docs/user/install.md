# Install and update

The commands below install the latest stable release for your user. Linux v1.0.0 requires x86-64 and glibc 2.35 or newer (tested on Ubuntu 22.04). WSL uses the Linux package.

This guide describes **1.1.0**. If `treemcp --version` reports 1.0.0,
follow the [1.0.0 guide](https://github.com/sigdev2/treemcp/blob/v1.0.0/docs/README.md)
for its five tools and matching skill. The `search` command, `symbol_search`,
workspace selection tools and query explanations require 1.1.0.
To use them before a stable upgrade, [build and stage this checkout](../development/build.md).
Run the staged executable under `bin` by its full path and use the skill from
the same installation. This keeps the stable installation available.

**Windows x64** · PowerShell

```powershell
& ([scriptblock]::Create((Invoke-RestMethod -ErrorAction Stop https://raw.githubusercontent.com/sigdev2/treemcp/main/scripts/install.ps1)))
```

**Linux x86-64, including WSL** · Bash

```bash
(set -o pipefail; curl -fsSL https://raw.githubusercontent.com/sigdev2/treemcp/main/scripts/install.sh | bash) && export PATH="$HOME/.local/bin:$PATH"
```

Run `treemcp --version` to check the installation. The installer checks the archive checksum and runs a self-check before switching versions.

Run under an account with read access to the required projects.
See [Windows permissions and the optional Linux container](../development/security.md#runtime-isolation-policy)
for the deployment profiles available in builds from this checkout.

## Optional OpenCode skill

Run the installer from your project to include project-specific locations in
the menu. After installing TreeMCP, choose a directory by number to copy the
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

Run the same command to update, then restart any running TreeMCP clients to
use the new version. Earlier release directories are kept for running processes.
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

Download and verify the release assets, then extract the archive for your platform. Keep its directories together and run `bin/treemcp --self-check` (`bin\treemcp.exe --self-check` on Windows). [Release downloads](https://github.com/sigdev2/treemcp/releases/latest)

## Verify downloaded packages

Use a clean directory with the two archives, their two `.cdx.json` SBOMs,
`SHA256SUMS` and `SHA256SUMS.sigstore.json`. Use GitHub CLI with attestation
support and GNU sha256sum (Linux, WSL or Git Bash). Set `REF` to the expected
full tag ref and `COMMIT` to the independently reviewed 40-character Git commit.
For v1.0.0, REF is `refs/tags/v1.0.0` and COMMIT is `d26cefc2ef72d75e40310d3357a59a67aebdf069`.

```bash
repo=sigdev2/treemcp
gh attestation verify SHA256SUMS -R "$repo" --bundle SHA256SUMS.sigstore.json \
  --signer-workflow "$repo/.github/workflows/ci.yml" --source-ref "${REF:?set expected ref}" \
  --source-digest "${COMMIT:?set expected commit}" --deny-self-hosted-runners &&
  sha256sum --check --strict SHA256SUMS
```

Expect a successful provenance verification and four lines ending in `OK`.
Extract the archive for your platform after these checks pass. The matching
SBOM identifies every packaged file, the target of each library symlink and
the provider of each native library.
