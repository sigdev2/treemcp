# Maintainer only. Run from a trusted checkout and a private, local staging directory.
[CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
param(
    [Parameter(Mandatory)][string]$Directory,
    [Parameter(Mandatory)][ValidatePattern('\Av[0-9]+\.[0-9]+\.[0-9]+\z')][string]$Tag,
    [Parameter(Mandatory)][ValidatePattern('\A[0-9a-fA-F]{40}\z')][string]$Commit,
    [string]$GitHubCli = 'gh.exe'
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Directory).FullName
$manifest = Join-Path $root 'SHA256SUMS'
$bundle = Join-Path $root 'SHA256SUMS.sigstore.json'
$signature = Join-Path $root 'SHA256SUMS.sig'
$repo = 'sigdev2/treemcp'
$version = $Tag.Substring(1)
$archives = @("treemcp-$version-win64.zip", "treemcp-$version-Linux.tar.gz")
$expected = $archives + @($archives | ForEach-Object { "$_.cdx.json" })

$expected += @("treemcp-$version-install.ps1", "treemcp-$version-install.sh")

# Lock the exact manifest bytes while verifying the workflow and all six files.
$stream = [IO.File]::Open($manifest, 'Open', 'Read', 'Read')
$public = $null
try {
    & $GitHubCli attestation verify $manifest -R $repo --bundle $bundle `
        --signer-workflow "$repo/.github/workflows/ci.yml" --source-ref "refs/tags/$Tag" `
        --source-digest $Commit --deny-self-hosted-runners
    if ($LASTEXITCODE -ne 0) { throw 'GitHub workflow attestation verification failed.' }
    # Verify the exact sha256sum output from CI. ReadAllLines would hide a BOM
    # or CRLF conversion that the Linux installer cannot parse.
    $data = [IO.File]::ReadAllBytes($manifest)
    $lines = [Text.Encoding]::ASCII.GetString($data).Split([char]10)
    if ($lines.Length -ne ($expected.Count + 1) -or $lines[-1].Length -ne 0) {
        throw 'Expected exactly six LF-terminated SHA256SUMS entries.'
    }
    foreach ($name in $expected) {
        $digest = (Get-FileHash -LiteralPath (Join-Path $root $name) -Algorithm SHA256).Hash.ToLowerInvariant()
        if ([Array]::IndexOf($lines, "$digest  $name") -lt 0) {
            throw "Missing or incorrect checksum for $name. Preserve the original LF line endings."
        }
    }

    $pins = foreach ($file in 'install.ps1', 'install.sh') {
        $trusted = Join-Path $PSScriptRoot $file
        $asset = Join-Path $root "treemcp-$version-$file"
        if ((Get-FileHash -LiteralPath $trusted).Hash -ne (Get-FileHash -LiteralPath $asset).Hash) {
            throw "$file differs from the reviewed checkout."
        }
        $source = [IO.File]::ReadAllText($trusted)
        if (!$source.Contains("'$Tag'")) { throw "$file does not target $Tag." }
        $pem = [regex]::Match($source, '(?s)-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----').Value
        [Security.Cryptography.X509Certificates.X509Certificate2]::new([Text.Encoding]::ASCII.GetBytes($pem))
    }
    if ($pins[0].GetRawCertDataString() -cne $pins[1].GetRawCertDataString()) { throw 'Installer certificates differ.' }
    $public = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($pins[0])
    if (!$public -or $public.KeySize -ne 3072) { throw 'The installers require an RSA-3072 signing key.' }
    $thumbprint = $pins[0].Thumbprint
    $cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$thumbprint"
    if (!$cert.HasPrivateKey -or $cert.NotBefore -gt (Get-Date) -or $cert.NotAfter -le (Get-Date) -or
        $cert.GetRawCertDataString() -cne $pins[0].GetRawCertDataString()) { throw 'No matching current local signing key.' }
    $hash = [Security.Cryptography.HashAlgorithmName]::SHA256
    $padding = [Security.Cryptography.RSASignaturePadding]::Pkcs1
    Write-Host "Verified the tag, commit, workflow and all six files for $Tag ($Commit)."
    if (!$PSCmdlet.ShouldProcess($signature, "Sign $Tag with local key $thumbprint")) { return }

    $key = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($cert)
    try {
        $bytes = $key.SignData($data, $hash, $padding)
        if (!$public.VerifyData($data, $bytes, $hash, $padding)) { throw 'Local signature check failed.' }
        $output = [IO.File]::Open($signature, 'CreateNew', 'Write', 'None')
        try { $output.Write($bytes, 0, $bytes.Length) } finally { $output.Dispose() }
        Write-Host "Created $signature. Attach it to the matching draft before publication."
    } finally { $key.Dispose() }
} finally {
    if ($public) { $public.Dispose() }
    $stream.Dispose()
}
