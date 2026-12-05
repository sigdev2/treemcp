# Install the latest GitHub release for the current user (Windows PowerShell 5.1+).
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

function Install-TreeMcp {
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($arch -ne 'AMD64' -or $env:OS -ne 'Windows_NT') { throw 'The TreeMCP Windows release requires x64 Windows.' }
    $root = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\TreeMCP'))
    [void][IO.Directory]::CreateDirectory($root)
    $bin = Join-Path $root 'bin'
    $previous = Join-Path $root '.previous'
    $stage = Join-Path $root ('.install-' + [Guid]::NewGuid())
    $next = Join-Path $stage 'next'
    $releases = 'https://github.com/sigdev2/treemcp/releases'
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
        Invoke-WebRequest -UseBasicParsing "$releases/latest/download/SHA256SUMS" -OutFile $manifest
        $pattern = '^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-win64)\.zip$'
        $entries = @(Select-String -LiteralPath $manifest -Pattern $pattern)
        if ($entries.Count -ne 1) { throw 'Expected one Windows archive in the release manifest.' }
        $groups = $entries[0].Matches[0].Groups
        $digest = $groups[1].Value
        $package = $groups[2].Value
        $version = $groups[3].Value
        $target = Join-Path $root $package
        $archive = Join-Path $stage "$package.zip"
        Invoke-WebRequest -UseBasicParsing "$releases/download/v$version/$package.zip" -OutFile $archive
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
            [IO.Directory]::Move($unpacked, $target)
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
        Write-Host "Installed TreeMCP $version at $bin\treemcp.exe"
    } finally {
        try {
            if ([IO.Directory]::Exists($next)) { [IO.Directory]::Delete($next) }
            if ([IO.Directory]::Exists($stage) -and [IO.Path]::GetDirectoryName($stage) -eq $root) {
                [IO.Directory]::Delete($stage, $true)
            }
        } finally { $lock.Dispose() }
    }
}

Install-TreeMcp
