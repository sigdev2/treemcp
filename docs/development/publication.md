# Publish a release

## Branches

1. Start each task on a branch from current `dev`. Target `dev` for review.
2. Squash the completed task into one commit on `dev`. After pushing it, remove the task branch locally and on GitHub.
3. Before release review, set the version in `CMakeLists.txt`, both installer scripts and the [skill header](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md). Update the README, [documentation index](../README.md), user guides and tag examples on this page together.
4. Once the release is ready, fast-forward `main` to the reviewed commit and push. Verify the version and commit on `origin/main` before creating the release tag. Continue integration on `dev`.

Document one TreeMCP version per checkout. Describe the current API and
keep links between guides relative so they work within the same Git tag.
In the packaged user guide, links to developer documentation and project
policies open the matching release tag on GitHub.

After changing either script, calculate its SHA-256 over the exact LF
bytes and update the versioned asset names, URLs and pins in the
[installer guide](../user/install.md). Authenticate the version, script
digests, reviewed commit and current certificate fingerprint through a
channel independent of the download host, such as the operator's signed
software catalog. Keep revocation notices there as well. Verify from
another account before directing users to the release.

Until the signed release is public, the tag-filtered release list can be
empty. Confirm that the source-build instructions work during this interval.
After publication, run each command from the installation guide in a fresh
account, then repeat it on a managed installation. Check the active path,
`treemcp --version` and the OpenCode skill update menu.

Review the staged diff for credentials, machine paths and generated files.
Preserve upstream copyright and license notices. Build binary archives from
CMake install rules. For a source archive use `git archive` on the reviewed
commit. CPack source packaging is disabled because its directory walk can
include ignored files.

## Qualify and publish

| When | Action | Expected evidence |
| --- | --- | --- |
| Candidate on `main` | Manually dispatch CI on the reviewed commit. Verify the eight files from the `signed-packages` artifact using `refs/heads/main` and the exact workflow commit. | Windows and Linux Release tests, audited archives and inventories, clean-container smoke checks, signed checksum manifest. [Acceptance](testing.md) |
| Before tagging | Build the same commit locally in Release and run the [performance check](search-performance.md#check-a-release-candidate) separately on Windows and Linux under WSL2. Stop if either check is missing, invalid or fails. | Two passing local reports for the reviewed revision. Keep the reports and thresholds on the calibration machine. |
| Prepare the draft | Create the annotated `v2.0.0` tag on the reviewed commit and push the tag. Keep published tags at their original commits. | CI checks membership in `main` and the CMake version, rebuilds and creates a draft with both archives, both CycloneDX SBOMs, both versioned installers, `SHA256SUMS` and its Sigstore bundle. |
| Sign locally | Download all eight assets from the draft and follow the [signing procedure](#sign-the-draft). | The matching draft also contains `SHA256SUMS.sig`. |
| Publish | Download all nine assets into a clean directory. Check both signatures, the workflow, **tag ref and commit**, filenames and six digests. Publish manually only after all checks pass. Repeat the checks on the published downloads. | [Verification commands](#check-all-release-assets). Record published hashes separately from candidate hashes. |

In the release workflow only the attestation job needs OIDC and attestation write access. Only draft
creation needs repository contents write access. Keep the project signing key
on the maintainer's Windows account. Never upload the key to GitHub or CI.

## Sign the draft

Use a trusted checkout of the reviewed tag, Windows PowerShell 5.1 and
GitHub CLI with attestation support on the signing machine. The installers
do not need GitHub CLI. Use a private staging directory and preserve the
exact bytes of `SHA256SUMS`, including line endings.

```powershell
$assets = Read-Host 'Full path to the eight draft assets'
$commit = Read-Host 'Independently reviewed 40-character commit ID'
.\scripts\sign-release.ps1 -Directory $assets -Tag v2.0.0 -Commit $commit -WhatIf
```

The script checks the GitHub-hosted `sigdev2/treemcp/.github/workflows/ci.yml`
attestation for the tag and commit, verifies the six digests and checks
both installer assets byte for byte against the checkout. It compares
their public pins with the local certificate. Review the results and the
certificate thumbprint before confirming the second command.

```powershell
.\scripts\sign-release.ps1 -Directory $assets -Tag v2.0.0 -Commit $commit
```

This writes a detached RSA-3072 PKCS#1 v1.5 signature with SHA-256 and checks
it against the embedded public key. Upload only the new `SHA256SUMS.sig` to
the matching draft. The script cannot publish or overwrite a signature.

## Check all release assets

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
filenames match TreeMCP 2.0.0 before extracting the archive.

For an independent check of the build workflow, also download
`SHA256SUMS.sigstore.json`. Maintainers must verify the attestation before publication.
Use GitHub CLI with attestation support. Set `COMMIT` to the independently reviewed
40-character Git commit for the release.

```bash
repo=sigdev2/treemcp
gh attestation verify SHA256SUMS -R "$repo" --bundle SHA256SUMS.sigstore.json \
  --signer-workflow "$repo/.github/workflows/ci.yml" --source-ref refs/tags/v2.0.0 \
  --source-digest "${COMMIT:?set expected commit}" --deny-self-hosted-runners &&
  sha256sum --check --strict SHA256SUMS
```

The matching SBOM identifies every packaged file, the target of each
library symlink and the provider of each native library.

## Key recovery and rotation

Keep an encrypted offline backup separate from its password. Rehearse
restoration under an isolated account with disposable certificates. Check
that the restored key matches the installers' public certificate and can
sign a test manifest. Run `ctest --test-dir <build> -R installer` to cover
tampering, local verification, updates and rejection of a retired signing key.

On suspected compromise, stop signing and identify the revoked fingerprint
and affected releases through an independent channel. Replace both public
pins in a new release, update the independently authenticated digests and
repeat the full audit. Installers cannot detect key revocation.
Keep published tags and assets immutable.

## GitHub Pages

Select **Settings → Pages → Build and deployment → GitHub Actions** once.
The [workflow](../../.github/workflows/pages.yml) builds the root README on
pull requests and pushes to `dev` and `main`. Only `main` can deploy via
the `github-pages` environment. After publication, open the deployment URL
and check the installation link and the version shown in the quick start.

To preview with Python 3.12 in a virtual environment, run

```sh
python -m pip install --require-hashes --only-binary=:all: -r packaging/pages-requirements.txt
python scripts/build-pages.py
python -m http.server 8000 --bind 127.0.0.1 --directory build/pages
```

The output directory contains only the rendered page and its assets.
GitHub and guide links use the workflow commit in CI and `HEAD` in a local
checkout. They require a commit available on GitHub. Source archives without
Git metadata use the release tag from CMake. Keep page content in [README.md](../../README.md)
and presentation in [site](../../site).
