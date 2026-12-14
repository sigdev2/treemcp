# Publish a release

## Branches

1. Start each task on a branch from current `dev`. Target `dev` for review.
2. Squash the completed task into one commit on `dev`. After pushing it, remove the task branch locally and on GitHub.
3. Once a stage is complete, fast-forward `main` to the stage commits and push. Continue integration on `dev`.
4. Set the version in `CMakeLists.txt` during stage work. Verify the version and reviewed commit on `origin/main` before creating the release tag.

Review the staged diff for credentials, machine paths and generated files.
Preserve upstream copyright and license notices. Build binary archives from
CMake install rules. For a source archive use `git archive` on the reviewed
commit. CPack source packaging is disabled because its directory walk can
include ignored files.

## Qualify and publish

| When | Action | Expected evidence |
| --- | --- | --- |
| Candidate on `main` | Manually dispatch CI on the reviewed commit. Verify the six files from the `signed-packages` artifact using `refs/heads/main` and the exact workflow commit. | Windows and Linux Release tests, audited archives and inventories, clean-container smoke checks, signed checksum manifest. [Acceptance](testing.md) |
| Before tagging | Build the same commit locally in Release and run the [performance check](search-performance.md#check-a-release-candidate) separately on Windows and Linux under WSL2. Stop if either check is missing, invalid or fails. | Two passing local reports for the reviewed revision. Keep the reports and thresholds on the calibration machine. |
| Publish | Create an annotated `vX.Y.Z` tag on that commit and push the tag. Keep published tags at their original commits. | The workflow checks membership in `main` and the CMake version, rebuilds, signs and publishes both archives, both CycloneDX SBOMs, `SHA256SUMS` and its Sigstore bundle. |
| Verify the release | Download all six published assets. Verify the workflow identity, **tag ref and commit**, then all four digests. Record published hashes separately from candidate hashes. | [Verification commands](../user/install.md#verify-downloaded-packages) · [Release record](release-evidence.md) |

The signer is the GitHub-hosted `.github/workflows/ci.yml` in `sigdev2/treemcp`.
Only the signing job needs OIDC and attestation write access. Only tag
publication needs repository contents write access.
