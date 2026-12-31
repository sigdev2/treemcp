# Run only on installer copies in the temporary directory created by check_installer.py.
$ErrorActionPreference = 'Stop'
function New-RecoveredFixture {
    $rsa = [Security.Cryptography.RSACng]::new(3072)
    $request = [Security.Cryptography.X509Certificates.CertificateRequest]::new(
        'CN=Installer fixture', $rsa, [Security.Cryptography.HashAlgorithmName]::SHA256,
        [Security.Cryptography.RSASignaturePadding]::Pkcs1)
    $issued = $request.CreateSelfSigned([DateTimeOffset]::Now.AddDays(-1), [DateTimeOffset]::Now.AddDays(1))
    $expected = $issued.Thumbprint
    $password = [Guid]::NewGuid().ToString()
    $backup = $issued.Export([Security.Cryptography.X509Certificates.X509ContentType]::Pfx, $password)
    $issued.Dispose()
    $rsa.Dispose()
    $ephemeral = [Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet
    try {
        $wrong = [Security.Cryptography.X509Certificates.X509Certificate2]::new($backup, 'wrong', $ephemeral)
        throw 'Recovered with the wrong password'
    } catch [Security.Cryptography.CryptographicException] {}
    $restored = [Security.Cryptography.X509Certificates.X509Certificate2]::new($backup, $password, $ephemeral)
    if (!$restored.HasPrivateKey -or $restored.Thumbprint -ne $expected) { throw 'PFX recovery failed' }
    return $restored
}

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
    $fixture = New-RecoveredFixture
    if ($name -eq 'release') { $old = $fixture }
    $body = [Convert]::ToBase64String($fixture.RawData, [Base64FormattingOptions]::InsertLineBreaks)
    $pem = "-----BEGIN CERTIFICATE-----`n$body`n-----END CERTIFICATE-----"
    $manifest = Join-Path $dir 'SHA256SUMS'
    foreach ($file in 'install.ps1', 'install.sh') {
        $path = Join-Path $dir $file
        $content = [IO.File]::ReadAllText($path).Replace('FIXTURE_CERTIFICATE', $pem)
        [IO.File]::WriteAllText($path, $content)
        $asset = "treemcp-$($releaseTag.Substring(1))-$file"
        Copy-Item -LiteralPath $path -Destination (Join-Path $dir $asset)
        $digest = (Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant()
        [IO.File]::AppendAllText($manifest, "$digest  $asset`n")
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
    $assetPath = Join-Path $dir $asset
    $original = [IO.File]::ReadAllBytes($assetPath)
    $sums = [IO.File]::ReadAllText($manifest)
    [IO.File]::AppendAllText($assetPath, 'modified')
    $newDigest = (Get-FileHash -LiteralPath $assetPath).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($manifest, $sums.Replace($digest, $newDigest))
    try {
        & $signer @options -Confirm:$false
        throw 'Accepted a substituted installer with a matching digest'
    } catch {
        if ($_.Exception.Message -notlike '*differs from the reviewed checkout*') { throw }
    }
    [IO.File]::WriteAllBytes($assetPath, $original)
    [IO.File]::WriteAllText($manifest, $sums)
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
    if ($name -eq 'upgrade') {
        $revoked = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($old)
        $signature = $revoked.SignData([IO.File]::ReadAllBytes($manifest),
            [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pkcs1)
        [IO.File]::WriteAllBytes((Join-Path $dir 'revoked.sig'), $signature)
        $revoked.Dispose()
        $old.Dispose()
        $fixture.Dispose()
    }
}
