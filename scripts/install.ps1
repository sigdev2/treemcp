# Install the matching GitHub release for the current user (Windows PowerShell 5.1+).
[CmdletBinding()]
param([switch]$Repair, [switch]$SkipSkill, [switch]$VerifyOnly, [switch]$Help)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

if ($Help) {
    Write-Host 'Usage: .\install.ps1 [-Repair] [-SkipSkill]'
    Write-Host '       .\install.ps1 -VerifyOnly'
    Write-Host 'Install or update TreeMCP for this account. Rerun to verify the installed files.'
    Write-Host '  -Repair     Back up a damaged release and restore it from the verified archive.'
    Write-Host '  -SkipSkill  Leave OpenCode skills unchanged without prompting.'
    Write-Host '  -VerifyOnly Check the manifest signature and Windows archive in the current directory, then exit.'
    return
}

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
    if ($env:Path.Split(';')[0] -ne $Bin) {
        $env:Path = (@($Bin) + @($env:Path.Split(';') -ne $Bin)) -join ';'
    }
}

function Get-TreeMcpJunction([string]$Path, [string]$Root, [string]$ExpectedPackage) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($null -eq $item) { return }
    if ($item.LinkType -eq 'Junction') {
        $target = [string]$item.Target
        $package = Split-Path -Parent $target
        if ((Split-Path -Leaf $target) -eq 'bin' -and (Split-Path -Parent $package) -eq $Root -and
            (Split-Path -Leaf $package) -match '^treemcp-\d+\.\d+\.\d+-win64$' -and
            ($package -eq $ExpectedPackage -or [IO.File]::Exists((Join-Path $package '.archive-sha256')))) {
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
            # Keep old SKILL.md files outside the skill discovery directory.
            $backup = Join-Path (Split-Path -Parent $Skills) ('.structural-search.backup.' + [IO.Path]::GetRandomFileName())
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

function Get-TreeMcpSkillVersion([string]$Directory) {
    $file = Get-Item -Force -LiteralPath (Join-Path $Directory 'SKILL.md') -ErrorAction SilentlyContinue
    if (!$file -or $file.PSIsContainer -or $file.Length -gt 1MB -or
        ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return }
    # Only the flat header identifies the skill. Ignore Markdown examples below it.
    $name = $description = $false
    $value = $null
    $count = 0
    # Close the file before moving the directory, including on early returns.
    $body = [IO.File]::ReadAllText($file.FullName)
    if ($body.IndexOf([char]0) -ge 0) { return }
    foreach ($line in ($body -split '\r?\n', 34)) {
        if (++$count -gt 32 -or $line.Length -ge 4096) { return }
        if ($count -eq 1) {
            if ($line -cne '---') { return }
        } elseif ($line -ceq '---') {
            if ($name -and $description -and $value) { return $value }
            # The original installer wrote a separate stamp. Require the exact
            # shipped header as well, so a stray stamp cannot identify a skill.
            if ($count -eq 4 -and $name -and $description -and $legacy) {
                $stamp = Get-Item -Force -LiteralPath (Join-Path $Directory '.treemcp-version') -ErrorAction SilentlyContinue
                if ($stamp -and !$stamp.PSIsContainer -and $stamp.Length -eq 6 -and
                    !($stamp.Attributes -band [IO.FileAttributes]::ReparsePoint) -and
                    [IO.File]::ReadAllText($stamp.FullName) -ceq "1.0.0`n") { return '1.0.0' }
            }
            return
        } elseif (!$name -and $line -ceq 'name: structural-search') {
            $name = $true
        } elseif (!$description -and $line -clike 'description: *TreeMCP*') {
            $description = $true
            $legacy = $count -eq 3 -and $line -ceq 'description: Find declarations, calls and other syntax patterns with TreeMCP when searching source files by their code structure.'
        } elseif ($line -clike 'version:*') {
            if ($value -or $line -cnotmatch '^version:\s+(["'']?)([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})\1\s*$') { return }
            $value = $Matches[2]
        } elseif ($line -cmatch '^\s*["'']?(name|description|version)["'']?\s*:') {
            return
        }
    }
}

function Install-TreeMcpOpenCodeSkill([string]$Package, [string]$Version) {
    $source = Join-Path $Package 'share\doc\treemcp\integrations\opencode-v2\.opencode\skills\structural-search'
    if ((Get-TreeMcpSkillVersion $source) -ne $Version -or
        ![IO.File]::Exists((Join-Path $source 'references\cli-call.md')) -or
        ![IO.File]::Exists((Join-Path $source 'references\requests.md')) -or
        ![IO.File]::Exists((Join-Path $source 'references\workflows.md'))) {
        throw "Incomplete or mismatched packaged skill for TreeMCP $Version."
    }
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
        # Offer the account location on a fresh system. Create it only on selection.
        if (![IO.Directory]::Exists($base) -and
            ($base -ne $roots[0] -or (Test-Path -LiteralPath $base))) { continue }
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
            $old = Get-TreeMcpSkillVersion $dest
            if (!$old) {
                Write-Host "Keeping unrecognized structural-search skill in $skills"
                continue
            }
            if ([version]$old -gt [version]$Version) {
                Write-Host "Keeping newer TreeMCP skill $old at $dest"
                continue
            }
            if (Test-TreeMcpPayload $source $dest) {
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
        Publish-TreeMcpOpenCodeSkill $source $option.Path ([bool]$option.Action) $Version
    }
}

# A just-exited self-check can briefly block a directory rename with
# ERROR_ACCESS_DENIED as well as a sharing or lock violation.
function Invoke-TreeMcpFileOperation([scriptblock]$Operation) {
    for ($attempt = 0; ; $attempt++) {
        try {
            & $Operation
            return
        } catch {
            $cause = $_.Exception.GetBaseException()
            if ($attempt -ge 4 -or ($cause -isnot [IO.IOException] -and $cause -isnot [UnauthorizedAccessException]) -or
                ($cause.HResult -band 0xffff) -notin 5, 32, 33) {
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

function Confirm-TreeMcpRelease([string]$Directory, [string]$Tag, [string]$Assets) {
    $manifest = Join-Path $Directory 'SHA256SUMS'
    $signature = Join-Path $Directory 'SHA256SUMS.sig'
    Write-Host "Checking the signed TreeMCP $Tag release manifest..."
    if ($Assets) {
        Invoke-WebRequest -UseBasicParsing "$Assets/SHA256SUMS" -OutFile $manifest
        Invoke-WebRequest -UseBasicParsing "$Assets/SHA256SUMS.sig" -OutFile $signature
    }
    Confirm-TreeMcpManifest $manifest $signature
    $pattern = '^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-win64)\.zip$'
    $entries = @(Select-String -LiteralPath $manifest -Pattern $pattern -CaseSensitive)
    if ($entries.Count -ne 1) { throw 'Expected one Windows archive in the release manifest.' }
    $groups = $entries[0].Matches[0].Groups
    $digest = $groups[1].Value
    $package = $groups[2].Value
    if ("v$($groups[3].Value)" -cne $Tag) { throw 'Windows archive does not match the release tag.' }
    $archive = Join-Path $Directory "$package.zip"
    if ($Assets) {
        Write-Host "Downloading $package.zip..."
        Invoke-WebRequest -UseBasicParsing "$Assets/$package.zip" -OutFile $archive
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest) {
        throw "$package.zip failed SHA-256 verification."
    }
    Write-Host "Verified signature and SHA-256 for $package.zip"
    return $digest
}

function Install-TreeMcp {
    $tag = 'v2.0.0'
    if ($VerifyOnly) {
        if ($Repair -or $SkipSkill) { throw 'Use -VerifyOnly on its own.' }
        $directory = $ExecutionContext.SessionState.Path.CurrentFileSystemLocation.ProviderPath
        [void](Confirm-TreeMcpRelease $directory $tag)
        return
    }
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($arch -ne 'AMD64' -or $env:OS -ne 'Windows_NT') { throw 'The TreeMCP Windows release requires x64 Windows.' }
    $root = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\TreeMCP'))
    [void][IO.Directory]::CreateDirectory($root)
    $bin = Join-Path $root 'bin'
    $previous = Join-Path $root '.previous'
    # Leave room for nested skill references on Windows PowerShell 5.1.
    $stage = Join-Path $root ('.install-' + [IO.Path]::GetRandomFileName())
    $next = Join-Path $stage 'next'
    $assets = "https://github.com/sigdev2/treemcp/releases/download/$tag"
    $version = $tag.Substring(1)
    $package = "treemcp-$version-win64"
    $target = Join-Path $root $package
    $installed = $false
    try { $lock = [IO.File]::Open((Join-Path $root '.install.lock'), 'OpenOrCreate', 'Write', 'None') }
    catch [IO.IOException] {
        if (($_.Exception.GetBaseException().HResult -band 0xffff) -ne 32) { throw }
        throw 'Another TreeMCP installer is running. Try again later.'
    }
    try {
        $active = Get-TreeMcpJunction $bin $root $target
        if (Get-TreeMcpJunction $previous $root $target) {
            # Recover if power was lost between the two directory renames.
            if ($active) { [IO.Directory]::Delete($previous) }
            else {
                [IO.Directory]::Move($previous, $bin)
                $active = Get-TreeMcpJunction $bin $root $target
            }
        }

        if ($active) {
            $current = (Split-Path -Leaf (Split-Path -Parent $active)).Split('-')[1]
            if ([version]$current -gt [version]$version) {
                throw "A newer TreeMCP $current is active. Use its installer or a later release."
            }
        }
        [void][IO.Directory]::CreateDirectory($stage)
        $digest = Confirm-TreeMcpRelease $stage $tag $assets
        $archive = Join-Path $stage "$package.zip"
        # The .NET extractor also preserves the package's dot-prefixed directories.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $stage)
        $unpacked = Join-Path $stage $package
        [IO.File]::WriteAllText((Join-Path $unpacked '.archive-sha256'), $digest)
        $targetBin = Join-Path $target 'bin'
        $existing = Get-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
        if ($existing -and (!$existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
            throw "Unexpected contents at $target. Cannot replace this path."
        }
        if ($existing -and (Test-TreeMcpPayload $unpacked $target)) {
            & (Join-Path $target 'bin\treemcp.exe') --self-check
            if ($LASTEXITCODE -ne 0) { throw 'Installed TreeMCP failed its self-check.' }
        } else {
            if ($existing -and $active -ne $targetBin) {
                $marker = Get-Item -LiteralPath (Join-Path $target '.archive-sha256') -Force -ErrorAction SilentlyContinue
                if (!$marker -or $marker.PSIsContainer -or ($marker.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw "Unexpected contents at $target. Cannot replace an unmanaged directory."
                }
            }
            if ($existing -and !$Repair) {
                throw "Unexpected contents at $target. Stop clients and rerun with -Repair to back up and restore this version."
            }
            & (Join-Path $unpacked 'bin\treemcp.exe') --self-check
            if ($LASTEXITCODE -ne 0) { throw 'Downloaded TreeMCP failed its self-check.' }
            if ($existing) {
                $backup = Join-Path $root (".$package.backup." + [IO.Path]::GetRandomFileName())
                Invoke-TreeMcpFileOperation { [IO.Directory]::Move($target, $backup) }
                Write-Host "Saved previous release at $backup"
            }
            try { Invoke-TreeMcpFileOperation { [IO.Directory]::Move($unpacked, $target) } }
            catch {
                if ($existing) { Invoke-TreeMcpFileOperation { [IO.Directory]::Move($backup, $target) } }
                throw
            }
        }

        if ($active -ne $targetBin) {
            # Windows PowerShell expands wildcards in -Target, including brackets in usernames.
            [void](New-Item -ItemType Junction -Path $next -Target ([WildcardPattern]::Escape($targetBin)))
            if ((Get-TreeMcpJunction $next $root $target) -ne $targetBin) { throw "Invalid junction for $targetBin" }
            if ($active) { Invoke-TreeMcpFileOperation { [IO.Directory]::Move($bin, $previous) } }
            try { Invoke-TreeMcpFileOperation { [IO.Directory]::Move($next, $bin) } }
            catch {
                if ($active) { Invoke-TreeMcpFileOperation { [IO.Directory]::Move($previous, $bin) } }
                throw
            }
            if ($active) { Invoke-TreeMcpFileOperation { [IO.Directory]::Delete($previous) } }
        }
        $installed = $true
        Add-TreeMcpToPath $bin
        Write-Host "Installed TreeMCP $version at $bin\treemcp.exe"
        Write-Host "User guide: $target\share\doc\treemcp\docs\user\README.md"
        if ($SkipSkill) { return }
        try { Install-TreeMcpOpenCodeSkill $target $version }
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
