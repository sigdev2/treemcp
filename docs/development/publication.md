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

## Branches and releases

`main` is the default branch. It records completed stages, including intermediate
milestones and final releases. `dev` is the long-lived integration branch.

1. Start each task from the current `dev` in a separate branch. Make intermediate
   commits there and target `dev` when opening a pull request.
2. Squash the completed task into one commit on `dev`. Once the squash commit is
   on the remote `dev`, delete the task branch locally and on GitHub.
3. When all tasks for a stage are in `dev`, merge `dev` into `main` and push
   `main`. Use a fast-forward for this promotion so both branches share the
   stage commits. Keep `dev` for the next stage.
4. To publish a version, tag the reviewed release commit on `main` after the
   promotion. Keep published tags on their original commits so downloaded
   packages can always be verified against the same source.

## Binary releases on GitHub

Set the project version in `CMakeLists.txt` as part of the stage work. After
promotion, verify the commit and version on `origin/main`. Create an annotated
tag of the form `vX.Y.Z` and push that tag to start automatic publication.
For example, these commands publish version `1.2.3` from the reviewed tip of `main`.

```bash
git fetch origin main
git log -1 --oneline origin/main
git tag -a v1.2.3 origin/main -m "TreeMCP 1.2.3"
git push origin refs/tags/v1.2.3
```

The tag workflow checks that the tagged commit belongs to `main` and that the
tag matches the CMake project version before signing or publishing packages.

The Release jobs configure `-DTREEMCP_RELEASE_AUDIT=ON` on the reference kits.
CPack matches staged libraries to their providers, includes their notices, and
reads the finished ZIP or tar.gz to generate its CycloneDX 1.5 sidecar. A
fresh job extracts each archive and checks self-test, stdio discovery and the
installed OpenCode CLI example inside Windows Server Core LTSC 2022 or Ubuntu
22.04. Python and Docker run on the test driver. Only the package and the
operating system runtime are visible to the executable.

For a signed candidate, run the CI workflow manually on `main` after promotion
and retrieve `signed-packages` from that Actions run. A version tag also
publishes the six verified files in GitHub Releases. Signing uses the
GitHub-hosted `.github/workflows/ci.yml` identity in `sigdev2/treemcp` and a
short-lived Sigstore certificate. Only the signing job requests OIDC and
attestation write access. Only the tag publication job requests repository
contents write access.

## Verify downloaded packages

Use a clean directory with the two archives, their two `.cdx.json` SBOMs,
`SHA256SUMS` and `SHA256SUMS.sigstore.json`. Use GitHub CLI with attestation
support and GNU sha256sum (Linux, WSL or Git Bash). Set `REF` to the expected
full tag ref and `COMMIT` to the independently reviewed 40-character Git commit.
For a manually signed candidate, use `refs/heads/main` and the reviewed commit
from its workflow run.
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
