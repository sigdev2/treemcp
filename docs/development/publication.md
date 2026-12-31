# Publish a release

## Branches

1. Start each task on a branch from current `dev`. Target `dev` for review.
2. Squash the completed task into one commit on `dev`. After pushing it, remove the task branch locally and on GitHub.
3. Once a stage is complete, fast-forward `main` to the stage commits and push. Continue integration on `dev`.
4. Set the version in `CMakeLists.txt`, both installer scripts, the [skill header](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md) and the user guides together. Verify the version and reviewed commit on `origin/main` before creating the release tag.

After changing either script, calculate its SHA-256 over the exact LF
bytes and update the versioned asset names, URLs and pins in the
[installer guide](../user/install.md). Authenticate the version, script
digests, reviewed commit and current certificate fingerprint through a
channel independent of the download host, such as the operator's signed
software catalog. Keep revocation notices there as well. Verify from
another account before directing users to the release.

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
| Prepare the draft | Create the annotated `v1.1.0` tag on the reviewed commit and push the tag. Keep published tags at their original commits. | CI checks membership in `main` and the CMake version, rebuilds and creates a draft with both archives, both CycloneDX SBOMs, both versioned installers, `SHA256SUMS` and its Sigstore bundle. |
| Sign locally | Download all eight assets from the draft and follow the [signing procedure](#sign-the-draft). | The matching draft also contains `SHA256SUMS.sig`. |
| Publish | Download all nine assets into a clean directory. Check both signatures, the workflow, **tag ref and commit**, filenames and six digests. Publish manually only after all checks pass. Repeat the checks on the published downloads. | [Verification commands](../user/install.md#verify-downloaded-packages) · [Release record](release-evidence.md). Record published hashes separately from candidate hashes. |

Only the attestation job needs OIDC and attestation write access. Only draft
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
.\scripts\sign-release.ps1 -Directory $assets -Tag v1.1.0 -Commit $commit -WhatIf
```

The script checks the GitHub-hosted `sigdev2/treemcp/.github/workflows/ci.yml`
attestation for the tag and commit, verifies the six digests and checks
both installer assets byte for byte against the checkout. It compares
their public pins with the local certificate. Review the results and the
certificate thumbprint before confirming the second command.

```powershell
.\scripts\sign-release.ps1 -Directory $assets -Tag v1.1.0 -Commit $commit
```

This writes a detached RSA-3072 PKCS#1 v1.5 signature with SHA-256 and checks
it against the embedded public key. Upload only the new `SHA256SUMS.sig` to
the matching draft. The script cannot publish or overwrite a signature.

## Back up and recover the signing key

Before relying on the key, export a password-protected PFX to removable
storage outside the checkout. Enter the password locally and keep it in a
separate password manager. Disconnect the backup after verifying it.

```powershell
$source = Get-Content -LiteralPath .\scripts\install.ps1 -Raw
$pem = [regex]::Match($source, '(?s)-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----').Value
$pin = [Security.Cryptography.X509Certificates.X509Certificate2]::new([Text.Encoding]::ASCII.GetBytes($pem))
$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$($pin.Thumbprint)"
$backup = Read-Host 'Full path to a new offline .pfx file'
Export-PfxCertificate -Cert $cert -FilePath $backup -CryptoAlgorithmOption AES256_SHA256 -NoClobber -Password (Read-Host 'Backup password' -AsSecureString)
```

Test recovery in a separate, trusted Windows profile. Read the public pin
again using the first three commands above, then restore the backup.

```powershell
$backup = Read-Host 'Full path to the offline .pfx file'
$restored = Import-PfxCertificate -FilePath $backup -CertStoreLocation Cert:\CurrentUser\My -Password (Read-Host 'Backup password' -AsSecureString)
if (!$restored.HasPrivateKey -or $restored.Thumbprint -ne $pin.Thumbprint) { throw 'Wrong signing key' }
```

If the only local key is lost, restore from that backup. If recovery is
impossible, generate a new RSA-3072 signing key and certificate locally,
back it up and replace the public certificate in both installers. Publish
the new fingerprint through an independent trusted channel and distribute
reviewed installers for the new release. Existing installers cannot learn
a new key from a release download. Keep published assets and tags intact.

If compromise is possible, stop signing immediately, announce the revoked
fingerprint and affected releases, and ask users to stop using the affected
installers. Audit the releases and signing machine before rotating the key
on a trusted system. The embedded pins have no online revocation check.

## Rehearse recovery and key rotation

Run `ctest -R installer --output-on-failure` from a configured build.
The Windows fixture exports each disposable certificate to password-protected
PFX bytes, disposes the original signing objects, rejects a wrong password,
then restores an ephemeral key and signs using the normal signing script.
No production certificate store or release assets are used. GitHub verification
is simulated. The Linux fixture uses OpenSSL. Each platform upgrades a local
1.2.3 fixture to 1.2.4 with a new key. A correctly formed new manifest signed
by the retired key must fail before archive download, leaving the working
installation intact. This models revocation by distributing a new trusted
pin. It cannot invalidate installer copies already held by users.
