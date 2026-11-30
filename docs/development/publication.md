# Repository publication

Keep workstation paths in environment variables, `.local` or `CMakeUserPresets.json`.
These local files and generated build/install directories are ignored by Git.
Common secret containers, environment files and private keys are also ignored.
Public configuration templates contain placeholders and no account information.

Review the staged diff before committing or publishing. Git ignores do not remove
previously tracked files or history, and adding an ignore rule does not repair a
credential that was exposed.
Treat credentials outside these build settings as private data, never as examples.

Copyright holders and upstream license notices are intentional public attribution.
Preserve them; they are not machine configuration or access credentials.

Runtime archives are assembled from CMake's explicit install rules. Do not publish
an archive of the whole working directory, which may contain ignored local settings
or logs. CPack source packaging is explicitly blocked; use `git archive` on a reviewed
commit for source distribution. Release evidence should record toolchain versions without usernames,
machine names, private directory layouts or authentication data.

## Binary releases on GitHub

To publish a reviewed version, set the project version in `CMakeLists.txt` and
push a tag of the form `vX.Y.Z` at that commit. Pushing the tag starts automatic
publication. For example, tag `v0.1.0` requires project version `0.1.0`.

The Release jobs configure `-DTREEMCP_RELEASE_AUDIT=ON` on the reference kits.
CPack matches staged libraries to their providers, includes their notices, and
reads the finished ZIP or tar.gz to generate its CycloneDX 1.5 sidecar. A
fresh job extracts each archive and checks self-test, stdio discovery and the
installed OpenCode CLI example inside Windows Server Core LTSC 2022 or Ubuntu
22.04. Python and Docker run on the test driver. Only the package and the
operating system runtime are visible to the executable.

Pushes to `release-candidate/*` run the same signing and verification jobs as
version tags. Retrieve `signed-packages` from that Actions run. A version tag
also publishes the six verified files in GitHub Releases. Signing uses the
GitHub-hosted `.github/workflows/ci.yml` identity in `sigdev2/treemcp` and a
short-lived Sigstore certificate. Only the signing job requests OIDC and
attestation write access. Only the tag publication job requests repository
contents write access.

## Verify downloaded packages

Use a clean directory with the two archives, their two `.cdx.json` SBOMs,
`SHA256SUMS` and `SHA256SUMS.sigstore.json`. Use GitHub CLI with attestation
support and GNU sha256sum (Linux, WSL or Git Bash). Set `REF` to the expected
full tag ref and `COMMIT` to the independently reviewed 40-character Git commit.
For a candidate, use the full candidate branch ref and its reviewed commit.
The signing workflow is the same for both.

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
