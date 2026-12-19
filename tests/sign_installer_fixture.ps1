# Run only on installer copies in the temporary directory created by check_installer.py.
$ErrorActionPreference = 'Stop'
$rsa = [Security.Cryptography.RSACng]::new(3072)
$request = [Security.Cryptography.X509Certificates.CertificateRequest]::new(
    'CN=Installer fixture', $rsa, [Security.Cryptography.HashAlgorithmName]::SHA256,
    [Security.Cryptography.RSASignaturePadding]::Pkcs1)
$fixture = $request.CreateSelfSigned([DateTimeOffset]::Now.AddDays(-1), [DateTimeOffset]::Now.AddDays(1))
$body = [Convert]::ToBase64String($fixture.RawData, [Base64FormattingOptions]::InsertLineBreaks)
$pem = "-----BEGIN CERTIFICATE-----`n$body`n-----END CERTIFICATE-----"

# Never open the operator's certificate store or contact GitHub.
function Get-Item([string]$LiteralPath) {
    if ($LiteralPath -like 'Cert:*') {
        if ($LiteralPath -ne "Cert:\CurrentUser\My\$($fixture.Thumbprint)") { throw 'Unexpected key' }
        return $fixture
    }
    Microsoft.PowerShell.Management\Get-Item -LiteralPath $LiteralPath
}

function Test-Attestation {
    $repo = 'sigdev2/treemcp'
    $expected = @('attestation', 'verify', "$dir\SHA256SUMS", '-R', $repo,
        '--bundle', "$dir\SHA256SUMS.sigstore.json", '--signer-workflow', "$repo/.github/workflows/ci.yml",
        '--source-ref', "refs/tags/$releaseTag", '--source-digest', $revision, '--deny-self-hosted-runners')
    if (($args -join '|') -cne ($expected -join '|')) { throw "Unexpected attestation arguments: $args" }
    $global:LASTEXITCODE = $verificationStatus
}

$revision = 'a' * 40
foreach ($name in 'release', 'upgrade') {
    $dir = (Resolve-Path -LiteralPath $name).Path
    $releaseTag = if ($name -eq 'release') { 'v1.2.3' } else { 'v1.2.4' }
    foreach ($file in 'install.ps1', 'install.sh') {
        $path = Join-Path $dir $file
        $content = [IO.File]::ReadAllText($path).Replace('FIXTURE_CERTIFICATE', $pem)
        [IO.File]::WriteAllText($path, $content)
    }
    $signer = Join-Path $dir 'sign-release.ps1'
    $options = @{ Directory = $dir; Tag = $releaseTag; Commit = $revision; GitHubCli = 'Test-Attestation' }
    $verificationStatus = 1
    try {
        & $signer @options -Confirm:$false
        throw 'Accepted a failed attestation'
    } catch {
        if ($_.Exception.Message -notlike '*attestation verification failed*') { throw }
    }
    $verificationStatus = 0
    $sbom = Join-Path $dir "treemcp-$($releaseTag.Substring(1))-Linux.tar.gz.cdx.json"
    $original = [IO.File]::ReadAllBytes($sbom)
    [IO.File]::WriteAllText($sbom, 'modified')
    try {
        & $signer @options -Confirm:$false
        throw 'Accepted a changed inventory'
    } catch {
        if ($_.Exception.Message -notlike '*incorrect checksum*') { throw }
    }
    [IO.File]::WriteAllBytes($sbom, $original)
    $manifest = Join-Path $dir 'SHA256SUMS'
    $text = [IO.File]::ReadAllText($manifest)
    foreach ($invalid in $text.Replace("`n", "`r`n"), $text.TrimEnd(), ([char]0xfeff + $text)) {
        [IO.File]::WriteAllText($manifest, $invalid)
        try {
            & $signer @options -Confirm:$false
            throw 'Accepted a reformatted manifest'
        } catch {
            if ($_.Exception.Message -notlike '*LF*') { throw }
        }
    }
    [IO.File]::WriteAllText($manifest, $text)
    & $signer @options -WhatIf
    if (Test-Path -LiteralPath "$dir\SHA256SUMS.sig") { throw 'Unexpected signature' }
    & $signer @options -Confirm:$false
}
