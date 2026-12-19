# Install the matching GitHub release for the current user (Windows PowerShell 5.1+).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Add-TreeMcpToPath([string]$Bin) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    try {
        # Preserve %VARIABLE% entries and their registry type.
        $raw = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
        if ([Environment]::ExpandEnvironmentVariables($raw).Split(';') -notcontains $Bin) {
            $kind = if ($raw) { $key.GetValueKind('Path') } else { 'ExpandString' }
            $key.SetValue('Path', "$Bin;$raw".TrimEnd(';'), $kind)
            if (-not ('TreeMcp.EnvironmentUpdate' -as [type])) {
                Add-Type -Namespace TreeMcp -Name EnvironmentUpdate -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
public static extern System.IntPtr SendMessageTimeout(System.IntPtr window, uint message,
    System.UIntPtr wParam, string lParam, uint flags, uint timeout, out System.UIntPtr result);
'@
            }
            $result = [UIntPtr]::Zero
            [void][TreeMcp.EnvironmentUpdate]::SendMessageTimeout(
                [IntPtr]65535, 0x1a, [UIntPtr]::Zero, 'Environment', 2, 1000, [ref]$result)
        }
    } finally {
        $key.Dispose()
    }
    if ($env:Path.Split(';') -notcontains $Bin) { $env:Path = "$Bin;$env:Path" }
}

function Get-TreeMcpJunction([string]$Path, [string]$Root) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($null -eq $item) { return }
    if ($item.LinkType -eq 'Junction') {
        $target = [string]$item.Target
        $package = Split-Path -Parent $target
        if ((Split-Path -Leaf $target) -eq 'bin' -and (Split-Path -Parent $package) -eq $Root -and
            (Split-Path -Leaf $package) -match '^treemcp-\d+\.\d+\.\d+-win64$' -and
            [IO.File]::Exists((Join-Path $package '.archive-sha256'))) {
            return $target
        }
    }
    throw "Existing $Path belongs to another installation."
}

function Test-TreeMcpPayload([string]$Expected, [string]$Installed) {
    $actual = Get-Item -Force -LiteralPath $Installed -ErrorAction SilentlyContinue
    if ($null -eq $actual -or !$actual.PSIsContainer -or
        ($actual.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
    $entries = @(Get-ChildItem -Force -LiteralPath $Expected)
    if ($entries.Count -ne @(Get-ChildItem -Force -LiteralPath $Installed).Count) { return $false }
    foreach ($entry in $entries) {
        $path = Join-Path $Installed $entry.Name
        if ($entry.PSIsContainer) {
            if (!(Test-TreeMcpPayload $entry.FullName $path)) { return $false }
        } else {
            $file = Get-Item -Force -LiteralPath $path -ErrorAction SilentlyContinue
            if ($null -eq $file -or $file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
                $entry.Length -ne $file.Length -or
                (Get-FileHash -LiteralPath $entry.FullName -Algorithm SHA256).Hash -ne
                (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash) { return $false }
        }
    }
    return $true
}

function Publish-TreeMcpOpenCodeSkill([string]$Source, [string]$Skills, [bool]$Update, [string]$Version) {
    $dest = Join-Path $Skills 'structural-search'
    [void][IO.Directory]::CreateDirectory($Skills)
    $tmp = Join-Path $Skills ('.structural-search-' + [Guid]::NewGuid())
    $backup = $null
    try {
        Copy-Item -LiteralPath $Source -Destination $tmp -Recurse -Force
        if ($Update) {
            $item = Get-Item -Force -LiteralPath $dest
            if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw "Skill directory changed at $dest"
            }
            $backup = Join-Path $Skills ('.structural-search.backup.' + [Guid]::NewGuid())
            [IO.Directory]::Move($dest, $backup)
            Write-Host "Saved previous skill at $backup"
        }
        try { [IO.Directory]::Move($tmp, $dest) }
        catch {
            if ($backup -and !(Test-Path -LiteralPath $dest)) { [IO.Directory]::Move($backup, $dest) }
            throw
        }
        Write-Host "Installed OpenCode skill for TreeMCP $Version at $dest"
    } finally {
        if ([IO.Directory]::Exists($tmp)) { [IO.Directory]::Delete($tmp, $true) }
    }
}

function Install-TreeMcpOpenCodeSkill([string]$Package, [string]$Version, [string]$Stage) {
    $source = Join-Path $Package 'share\doc\treemcp\integrations\opencode-v2\.opencode\skills\structural-search'
    if (![IO.File]::Exists((Join-Path $source 'SKILL.md')) -or
        ![IO.File]::Exists((Join-Path $source 'references\cli-call.md'))) { throw 'Incomplete packaged skill.' }
    $expected = Join-Path $Stage 'skill'
    Copy-Item -LiteralPath $source -Destination $expected -Recurse -Force
    [IO.File]::WriteAllText((Join-Path $expected '.treemcp-version'), "$Version`n")
    $config = $env:XDG_CONFIG_HOME
    if ($config -notmatch '^(?:[A-Za-z]:[\\/]|\\\\)') { $config = Join-Path $env:USERPROFILE '.config' }
    $roots = @(
        Join-Path $config 'opencode'
        Join-Path $env:USERPROFILE '.claude'
        Join-Path $env:USERPROFILE '.agents'
    )
    $dir = [IO.DirectoryInfo]$ExecutionContext.SessionState.Path.CurrentFileSystemLocation.ProviderPath
    while ($dir) {
        foreach ($name in '.opencode', '.claude', '.agents') {
            $base = Join-Path $dir.FullName $name
            if ($roots -notcontains $base) { $roots += $base }
        }
        $dir = $dir.Parent
    }

    $options = @()
    $seen = @{}
    foreach ($base in $roots) {
        if (![IO.Directory]::Exists($base)) { continue }
        # USERPROFILE and the working directory can use different 8.3 spellings.
        # Normalize the existing parent even when 'skills' has yet to be created.
        $base = [IO.Path]::GetFullPath($base)
        if ($seen.ContainsKey($base)) { continue }
        $seen[$base] = $true
        $skills = Join-Path $base 'skills'
        # Only create a missing skills directory for OpenCode itself.
        if (![IO.Directory]::Exists($skills)) {
            if ((Split-Path -Leaf $base) -notin 'opencode', '.opencode') { continue }
            if (Test-Path -LiteralPath $skills) { continue }
        }
        $dest = Join-Path $skills 'structural-search'
        $action = ''
        $item = Get-Item -Force -LiteralPath $dest -ErrorAction SilentlyContinue
        if ((Test-Path -LiteralPath "$dest.md") -or
            ($item -and (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)))) {
            Write-Host "Keeping existing structural-search skill in $skills"
            continue
        }
        if ($item) {
            $old = 'unknown'
            $stamp = Get-Item -Force -LiteralPath (Join-Path $dest '.treemcp-version') -ErrorAction SilentlyContinue
            if ($stamp -and !$stamp.PSIsContainer -and $stamp.Length -le 64 -and
                !($stamp.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                $value = [IO.File]::ReadAllText($stamp.FullName).Trim()
                if ($value -match '^[0-9]+\.[0-9]+\.[0-9]+$') { $old = $value }
            }
            if ($old -eq 'unknown') {
                $skill = Get-Item -Force -LiteralPath (Join-Path $dest 'SKILL.md') -ErrorAction SilentlyContinue
                if (!$skill -or $skill.PSIsContainer -or ($skill.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
                    !(Select-String -LiteralPath $skill.FullName -Pattern 'TreeMCP' -SimpleMatch -Quiet)) {
                    Write-Host "Keeping existing structural-search skill in $skills"
                    continue
                }
            }
            if ((Test-TreeMcpPayload $expected $dest) -or
                ($old -eq 'unknown' -and (Test-TreeMcpPayload $source $dest))) {
                Write-Host "OpenCode skill matches TreeMCP $Version at $dest"
                continue
            }
            $action = if ($old -eq $Version) { "Repair $Version (files differ)" } else { "Update $old -> $Version" }
        }
        $options += [pscustomobject]@{ Path = $skills; Action = $action }
    }
    if (!$options.Count) { return }
    $updates = @($options | Where-Object Action)
    Write-Host "Install the OpenCode structural-search skill for TreeMCP ${Version}?"
    Write-Host '  0) Skip (default)'
    for ($i = 0; $i -lt $options.Count; $i++) {
        $label = if ($options[$i].Action) { "  [$($options[$i].Action)]" } else { '' }
        Write-Host "  $($i + 1)) $($options[$i].Path)$label"
    }
    if ($updates.Count) { Write-Host 'Updates keep a backup of the previous skill.' }
    if ($updates.Count -gt 1) { Write-Host '  a) Update all existing TreeMCP skills listed above' }
    $index = 0
    while ($true) {
        try { $choice = Read-Host 'Choose [0]' }
        catch { return } # PowerShell -NonInteractive
        if (!$choice -or $choice -eq '0') { return }
        if ($choice -eq 'a' -and $updates.Count -gt 1) { $selected = $updates; break }
        if ([int]::TryParse($choice, [ref]$index) -and $index -gt 0 -and $index -le $options.Count) {
            $selected = $options[$index - 1]
            break
        }
        Write-Host 'Choose a listed option or press Enter to skip.'
    }
    foreach ($option in $selected) {
        Publish-TreeMcpOpenCodeSkill $expected $option.Path ([bool]$option.Action) $Version
    }
}

# The self-check can leave a short-lived sharing violation on the staged binary.
function Invoke-TreeMcpFileOperation([scriptblock]$Operation) {
    for ($attempt = 0; ; $attempt++) {
        try {
            & $Operation
            return
        } catch {
            $cause = $_.Exception.GetBaseException()
            if ($attempt -ge 4 -or $cause -isnot [IO.IOException] -or
                ($cause.HResult -band 0xffff) -notin 32, 33) {
                throw
            }
            Start-Sleep -Milliseconds (50 -shl $attempt)
        }
    }
}

function Confirm-TreeMcpManifest([string]$Manifest, [string]$Signature) {
    # Pin the public key in the installer. Never import it into a trust store.
    $pem = @'
-----BEGIN CERTIFICATE-----
MIID/zCCAmegAwIBAgIQQcSKp5wdSIFHfG1k0iNvTTANBgkqhkiG9w0BAQsFADAiMSAwHgYDVQQD
DBdUcmVlTUNQIFJlbGVhc2UgU2lnbmluZzAeFw0yNjEyMTkxODEzMDBaFw0zNjEyMTkxODIzMDBa
MCIxIDAeBgNVBAMMF1RyZWVNQ1AgUmVsZWFzZSBTaWduaW5nMIIBojANBgkqhkiG9w0BAQEFAAOC
AY8AMIIBigKCAYEAo7ToZzSZIY3NwXIJEzGx5Y4pY1YrpBtj9L3WXw7CroK3sgNi/BhJCqdWTuCs
5RrivDHTIGHbTTjafdhOgjEQnxavqZutnEgFLBeaLZPljtEhRxG6dCukx0mv2duCYrYvfqYe70F4
lvHEiwLzxMpuK3YYJQ2lw7al33hDbaok/+mq3IwErFDS98WC+3MQabPBvN1jYWwYd35CDzqg5a6R
VvEST3PtTEUDf6f0etHpS7fJ3VTCFd1XzNMHuixFUEolwAiNne8iPd5Hfi24ucJiyQImAtuiOIov
KhosTQoiby8eOj8JJbC+LWPMifoJMeNyU12O4WPpvdPgv+nymYegTH6UwYztZsDnpSeHVIxk5dWx
/MC6vBZT8jpHmUl70fXkkfWXgtJTnhCG2d1yHuP3Z+Sbp+0XlOCcuSxjJzlmYPzcqxIDEJxfYxCY
TrOPvxa0aPeMTpF+c8bvDupWwSNbVb1DD1YQPYRdAu9iVDN0JQXhO4pgY2QGlbZxbYexCITdAgMB
AAGjMTAvMA4GA1UdDwEB/wQEAwIHgDAdBgNVHQ4EFgQU0Pb1Wuf1q/WHpQYpVegGHOE0poQwDQYJ
KoZIhvcNAQELBQADggGBAAi/lZDZjFZ1cJLfvAqkE1gZyCxrdXUTNmmD+7KPUYcsDI2QTwhbWt5U
SWNkSHjY8Krbc1QuGpP1K+lNuQzdO89qruxNcGCPiGnrMJZkcQL72CjtfZEef6031d69bVOElO9/
65cpW9kclXP7dHSd2yaqSHOjIAG9Hp6iHkfsxn9EOvPa+Q7lgDowKF7TmN9C4OGg7e9U5Pwgvwei
sPWBYiUjcGH3EVTn74UEKizpy/3p41B+WJjOs0MeVLtOke2mDknINl4ic7HaJC4uhbD4N9PodV/c
3OT9hEPDUWf6xjQXfYlNefGY5XASdlWpPEMBu6nK7TlIp7VGsRT4xUTgsNvxwdUeTqPVMAWJj5xI
fP4givaHDdFi6HcGvY3LFD2KNX8DS8tFeUG4M+9uZg/o4606M/MPhNY6/kPkgxDaZoZYU6LWewh7
fkh0Ruj61oRLtu8pXhJ1Ps5TTZhrWLOWrNIYNMG0ODyoJmNd13xVcRcyk8KiGVZH4FEGBgfJ4CsP
Jw==
-----END CERTIFICATE-----
'@
    $certificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new([Text.Encoding]::ASCII.GetBytes($pem))
    $rsa = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($certificate)
    try {
        if ([IO.FileInfo]::new($Signature).Length -ne ($rsa.KeySize / 8) -or
            -not $rsa.VerifyData([IO.File]::ReadAllBytes($Manifest), [IO.File]::ReadAllBytes($Signature),
                [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pkcs1)) {
            throw 'TreeMCP manifest signature verification failed.'
        }
    } finally {
        $rsa.Dispose()
        $certificate.Dispose()
    }
}

function Install-TreeMcp {
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($arch -ne 'AMD64' -or $env:OS -ne 'Windows_NT') { throw 'The TreeMCP Windows release requires x64 Windows.' }
    $root = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\TreeMCP'))
    [void][IO.Directory]::CreateDirectory($root)
    $bin = Join-Path $root 'bin'
    $previous = Join-Path $root '.previous'
    $stage = Join-Path $root ('.install-' + [Guid]::NewGuid())
    $next = Join-Path $stage 'next'
    $tag = 'v1.1.0'
    $assets = "https://github.com/sigdev2/treemcp/releases/download/$tag"
    $installed = $false
    $lock = [IO.File]::Open((Join-Path $root '.install.lock'), 'OpenOrCreate', 'Write', 'None')
    try {
        $active = Get-TreeMcpJunction $bin $root
        if (Get-TreeMcpJunction $previous $root) {
            # Recover if power was lost between the two directory renames.
            if ($active) { [IO.Directory]::Delete($previous) }
            else {
                [IO.Directory]::Move($previous, $bin)
                $active = Get-TreeMcpJunction $bin $root
            }
        }

        [void][IO.Directory]::CreateDirectory($stage)
        $manifest = Join-Path $stage 'SHA256SUMS'
        $signature = Join-Path $stage 'SHA256SUMS.sig'
        Invoke-WebRequest -UseBasicParsing "$assets/SHA256SUMS" -OutFile $manifest
        Invoke-WebRequest -UseBasicParsing "$assets/SHA256SUMS.sig" -OutFile $signature
        Confirm-TreeMcpManifest $manifest $signature
        $pattern = '^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-win64)\.zip$'
        $entries = @(Select-String -LiteralPath $manifest -Pattern $pattern -CaseSensitive)
        if ($entries.Count -ne 1) { throw 'Expected one Windows archive in the release manifest.' }
        $groups = $entries[0].Matches[0].Groups
        $digest = $groups[1].Value
        $package = $groups[2].Value
        $version = $groups[3].Value
        if ("v$version" -cne $tag) { throw 'Windows archive does not match the release tag.' }
        $target = Join-Path $root $package
        $archive = Join-Path $stage "$package.zip"
        Invoke-WebRequest -UseBasicParsing "$assets/$package.zip" -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest) {
            throw 'TreeMCP download failed SHA-256 verification.'
        }
        # The .NET extractor also preserves the package's dot-prefixed directories.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $stage)
        $unpacked = Join-Path $stage $package
        [IO.File]::WriteAllText((Join-Path $unpacked '.archive-sha256'), $digest)
        if ([IO.Directory]::Exists($target)) {
            if (!(Test-TreeMcpPayload $unpacked $target)) {
                throw "Unexpected contents at $target. Move that directory before retrying."
            }
            & (Join-Path $target 'bin\treemcp.exe') --self-check
            if ($LASTEXITCODE -ne 0) { throw 'Installed TreeMCP failed its self-check.' }
        } else {
            & (Join-Path $unpacked 'bin\treemcp.exe') --self-check
            if ($LASTEXITCODE -ne 0) { throw 'Downloaded TreeMCP failed its self-check.' }
            Invoke-TreeMcpFileOperation { [IO.Directory]::Move($unpacked, $target) }
        }

        $targetBin = Join-Path $target 'bin'
        Add-TreeMcpToPath $bin
        if ($active -ne $targetBin) {
            [void](New-Item -ItemType Junction -Path $next -Target $targetBin)
            if ($active) { [IO.Directory]::Move($bin, $previous) }
            try { [IO.Directory]::Move($next, $bin) }
            catch {
                if ($active) { [IO.Directory]::Move($previous, $bin) }
                throw
            }
            if ($active) { [IO.Directory]::Delete($previous) }
        }
        $installed = $true
        Write-Host "Installed TreeMCP $version at $bin\treemcp.exe"
        try { Install-TreeMcpOpenCodeSkill $target $version $stage }
        catch { Write-Warning "Could not install the optional OpenCode skill. $_" }
    } finally {
        try {
            Invoke-TreeMcpFileOperation {
                if ([IO.Directory]::Exists($next)) { [IO.Directory]::Delete($next) }
                if ([IO.Directory]::Exists($stage) -and [IO.Path]::GetDirectoryName($stage) -eq $root) {
                    [IO.Directory]::Delete($stage, $true)
                }
            }
        } catch {
            if ($installed) { throw }
            Write-Warning "Could not clean up installer staging directory $stage. $_"
        } finally { $lock.Dispose() }
    }
}

Install-TreeMcp
