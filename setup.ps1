# Bootstrap the optional developer helper without requiring Python first.
[CmdletBinding()]
param([switch]$Check, [switch]$Full)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$FlowVersion = '2.1.0'

function Confirm-Action([string]$Message) {
    try { return (Read-Host "$Message [y/N]") -match '^(y|yes)$' }
    catch { return $false }
}

function Find-Application([string]$Name) {
    return (Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1)
}

function Test-FlowVersion([string]$Text) {
    if ($Text.Trim() -match '^(\d+\.\d+\.\d+)\s+\(git-flow-next\)$') {
        return ([version]$Matches[1] -ge [version]$FlowVersion)
    }
    return $false
}

function Test-PythonCandidate([string]$Candidate) {
    # Never open Store aliases when a runtime is absent.
    if ($Candidate -match '(?i)\\Microsoft\\WindowsApps\\') { return $null }
    if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $null }
    try {
        $version = & $Candidate -B -c 'import sys; print(sys.version.split()[0]); sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>$null
        if ($LASTEXITCODE -eq 0) { return @{ Path = $Candidate; Version = "$version" } }
    } catch { return $null }
    return $null
}

function Find-Python {
    foreach ($name in @('python.exe', 'python3.exe')) {
        foreach ($candidate in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            $result = Test-PythonCandidate $candidate.Source
            if ($result) { return $result }
        }
    }
    # Query the launcher only when PATH contains no suitable interpreter.
    $launcher = Find-Application 'py.exe'
    if ($launcher) {
        try {
            $installed = @(& $launcher.Source -0p 2>$null)
            if ($LASTEXITCODE -eq 0) {
                foreach ($line in $installed) {
                    if ($line -match '(?i)([a-z]:\\.*?python(?:3(?:\.\d+)?)?\.exe)\s*$') {
                        $result = Test-PythonCandidate $Matches[1]
                        if ($result) { return $result }
                    }
                }
            }
        } catch { return $null }
    }
    return $null
}

function Get-CoreTools {
    $python = Find-Python
    $git = Find-Application 'git.exe'
    $gh = Find-Application 'gh.exe'
    return @{ Python = $python; Git = $git; GitHub = $gh }
}

function Get-FlowAsset([string]$Architecture) {
    switch ($Architecture.ToUpperInvariant()) {
        'AMD64' { return @{ Arch = 'amd64'; Sha = '9bfbc2746ea647fe664e0a5be375f7d7e144412d5031064f60efb1f8fbe1b656' } }
        'ARM64' { return @{ Arch = 'arm64'; Sha = '457706041319590a14f7893d60f22951a441de6f4a91a9d5828478e380c945e1' } }
        'X86' { return @{ Arch = '386'; Sha = 'd006ff17b766076e7eeec8f8ade2164d97ca7094227a9d2215f15f7e9f558355' } }
        default { throw "Unsupported Windows architecture: $Architecture. See https://git-flow.sh/docs/installation/" }
    }
}

function Install-Package([string]$Name, [string]$Id) {
    $winget = Find-Application 'winget.exe'
    if (-not $winget) {
        Write-Host "[NOTE] WinGet unavailable. Install $Name manually and rerun setup."
        return $false
    }
    Write-Host "Missing $Name. Proposed: winget install --id $Id --exact --source winget"
    if (-not (Confirm-Action "Install $Name using WinGet?")) { return $false }
    # Leave license and elevation requests to WinGet; never auto-accept them.
    & $winget.Source install --id $Id --exact --source winget | Out-Host
    if ($LASTEXITCODE -ne 0) { Write-Warning "WinGet could not install $Name."; return $false }
    return $true
}

function Enable-FlowPath([string]$Directory) {
    Write-Host "Git Flow Next is available at $Directory"
    if (-not (Confirm-Action 'Add this directory to the beginning of your user PATH? (Existing entries are preserved)')) {
        Write-Host "Add it to PATH manually and open a new terminal before rerunning setup."
        return $false
    }
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $entries = @($userPath -split ';' | Where-Object { $_ -and $_.TrimEnd('\') -ine $Directory.TrimEnd('\') })
    [Environment]::SetEnvironmentVariable('Path', ((@($Directory) + $entries) -join ';'), 'User')
    # The approved user PATH change does not automatically refresh this process.
    $env:Path = "$Directory;$env:Path"
    return $true
}

function Install-Flow {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $asset = Get-FlowAsset $architecture
    $directory = Join-Path $env:LOCALAPPDATA "Programs\TiforeDevTools\GitFlowNext\$FlowVersion"
    $target = Join-Path $directory 'git-flow.exe'
    $filename = "git-flow-next-v$FlowVersion-windows-$($asset.Arch).zip"
    $url = "https://github.com/gittower/git-flow-next/releases/download/v$FlowVersion/$filename"
    if (Test-Path -LiteralPath $target) {
        Write-Host "[NOTE] $target already exists. It will not be overwritten."
        Write-Host 'Review the existing executable and resolve PATH manually, then rerun setup.'
        return $false
    }
    Write-Host "Proposed download: $url"
    Write-Host "Destination: $target (per-user installation)"
    if (-not (Confirm-Action "Download and install Git Flow Next $FlowVersion after SHA-256 validation?")) { return $false }
    $zip = Join-Path ([IO.Path]::GetTempPath()) ("tifore-flow-" + [guid]::NewGuid().ToString('N') + '.zip')
    $binary = "$zip.exe"
    try {
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ine $asset.Sha) { throw 'Git Flow Next archive SHA-256 mismatch.' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead($zip)
        try {
            $entries = @($archive.Entries | Where-Object { $_.Name -ceq 'git-flow.exe' })
            if ($entries.Count -ne 1) { throw 'Expected exactly one git-flow.exe in the official archive.' }
            # Extract only the expected binary to a newly created file, not archive paths.
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entries[0], $binary, $false)
        } finally { $archive.Dispose() }
        New-Item -ItemType Directory -Force -Path $directory | Out-Null
        [IO.File]::Copy($binary, $target, $false)
        Write-Host '[OK] Official archive verified and Git Flow Next installed.'
    } finally {
        foreach ($file in @($zip, $binary)) { if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file -Force } }
    }
    return (Enable-FlowPath $directory)
}

function Invoke-Bootstrap {
    if (-not (Test-Path -LiteralPath (Join-Path $Root 'tools/tifore.py') -PathType Leaf)) { throw 'Run this script from a trusted Tifore checkout.' }
    $tools = Get-CoreTools
    $missing = @()
    if ($tools.Python) { Write-Host "[OK] Python $($tools.Python.Version)" } else { Write-Host '[MISSING] Python 3.11+'; $missing += @(@{ Name='Python 3.14'; Id='Python.Python.3.14' }) }
    if ($tools.Git) { Write-Host '[OK] Git' } else { Write-Host '[MISSING] Git'; $missing += @(@{ Name='Git'; Id='Git.Git' }) }
    if ($tools.GitHub) { Write-Host '[OK] GitHub CLI' } elseif (-not $Full) { Write-Host '[NOTE] GitHub CLI is optional for local work.' } else { Write-Host '[MISSING] GitHub CLI'; $missing += @(@{ Name='GitHub CLI'; Id='GitHub.cli' }) }
    $flowOk = -not $Full
    if ($Full -and $tools.Git) {
        try {
            $flow = & $tools.Git.Source flow version 2>$null
            $flowOk = ($LASTEXITCODE -eq 0 -and (Test-FlowVersion "$flow"))
        } catch { $flowOk = $false }
    }
    if ($Full) {
        if ($flowOk) { Write-Host "[OK] Git Flow Next $flow" } else { Write-Host '[MISSING/OLD] Git Flow Next 2.1.0+' }
    }
    if ($Check) { if ($missing.Count -eq 0 -and $flowOk) { return 0 }; return 1 }
    if ($missing.Count -gt 0) {
        foreach ($package in $missing) { $null = Install-Package $package.Name $package.Id }
        Write-Host 'Open a new terminal after installing the missing tools; rerun this script. No alias was installed yet.'
        return 1
    }
    if (-not $flowOk) {
        if (-not (Install-Flow)) { return 1 }
        $flow = & $tools.Git.Source flow version 2>$null
        if ($LASTEXITCODE -ne 0 -or -not (Test-FlowVersion "$flow")) {
            Write-Warning 'Git still resolves another git-flow executable. Check where.exe git-flow and reopen your terminal; no alias installed.'
            return 1
        }
    }
    # The Python helper performs its own review/confirmation before changing Git config.
    & $tools.Python.Path -B (Join-Path $Root 'tools/tifore.py') setup | Out-Host
    if ($LASTEXITCODE -ne 0) { return 1 }
    $null = & $tools.Git.Source -C $Root config --local --get alias.tifore
    if ($LASTEXITCODE -ne 0) { Write-Host '[NOTE] Local alias was not installed. Rerun setup when ready.'; return 1 }
    & $tools.Python.Path -B (Join-Path $Root 'tools/tifore.py') doctor | Out-Host
    return $LASTEXITCODE
}

if ($MyInvocation.InvocationName -ne '.') {
    try { exit (Invoke-Bootstrap) } catch { Write-Error $_ -ErrorAction Continue; exit 1 }
}
