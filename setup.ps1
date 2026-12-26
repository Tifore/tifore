# Bootstrap the optional developer helper without requiring Python first.
[CmdletBinding()]
param([switch]$Check, [switch]$Full, [switch]$SkipNative, [switch]$Repair)

$PSNativeCommandUseErrorActionPreference = $false

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$FlowVersion = '2.1.0'

function Confirm-Action([string]$Message) {
    try { return (Read-Host "$Message [y/N]") -match '^(y|yes|o|oui)$' }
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
    if ($git -and -not (Get-ToolVersion $git.Source)) { $git = $null }
    if ($Full -and $gh -and -not (Get-ToolVersion $gh.Source)) { $gh = $null }
    return @{ Python = $python; Git = $git; GitHub = $gh }
}

function Get-FlowAsset([string]$Architecture) {
    switch ($Architecture.ToUpperInvariant()) {
        'AMD64' { return @{ Arch = 'amd64'; BinarySha = 'fbb19f796e6773c5c32de038015ada617642aaf31b42334e0e7e501d5da91ad8'; Sha = '9bfbc2746ea647fe664e0a5be375f7d7e144412d5031064f60efb1f8fbe1b656' } }
        'ARM64' { return @{ Arch = 'arm64'; BinarySha = '4d542ae4b426e330acf59dfac9c0792536786388f0e34478d3f0fc520a8ba3ba'; Sha = '457706041319590a14f7893d60f22951a441de6f4a91a9d5828478e380c945e1' } }
        'X86' { return @{ Arch = '386'; BinarySha = '491ba27fee6a26156eeaae85eaedf924a5088935a0c0c8228a266c518f6be2eb'; Sha = 'd006ff17b766076e7eeec8f8ade2164d97ca7094227a9d2215f15f7e9f558355' } }
        default { throw "Unsupported Windows architecture: $Architecture. See https://git-flow.sh/docs/installation/" }
    }
}

# Build the complete plan before making persistent changes.
function Get-ToolVersion([string]$File, [string[]]$Arguments = @('--version')) {
    if (-not $File) { return '' }
    # Windows PowerShell can turn native stderr notices into terminating errors.
    # Check the exit code and stdout even when git-flow emits a sync reminder.
    $ErrorActionPreference = 'Continue'
    try {
        $lines = @(& $File @Arguments 2>$null)
        if ($LASTEXITCODE -eq 0 -and $lines.Count) { return ([string]$lines[0]).Trim() }
    } catch { }
    return ''
}

function Test-CMakeVersion([string]$Line) {
    return ($Line -match '^(?:cmake|ctest) version (\d+\.\d+\.\d+)(?:\s|$)' -and
            [version]$Matches[1] -ge [version]'4.5.2')
}

function Select-VisualCppAction([object[]]$Instances, [string[]]$WithCpp, [bool]$SdkReady=$true) {
    $build = 'Microsoft.VisualStudio.Product.BuildTools'
    $ide = @('Microsoft.VisualStudio.Product.Community', 'Microsoft.VisualStudio.Product.Professional',
             'Microsoft.VisualStudio.Product.Enterprise')
    $supported = @($Instances | Where-Object { $_.productId -eq $build -or $_.productId -in $ide })
    $current = @($supported | Where-Object { $_.installationVersion -match '^\d+\.' -and
        [version]$_.installationVersion -ge [version]'18.0' })
    $complete = @($current | Where-Object { $_.isComplete -eq $true -and -not $_.isRebootRequired })
    $working = @($complete | Where-Object { $_.instanceId -in $WithCpp })
    if ($working.Count -and $SdkReady) {
        $ok = $working[0]
        $kind = if ($ok.productId -eq $build) { 'VCTools' } else { 'NativeDesktop' }
        return @{ Action='Ready'; Path=$ok.installationPath.TrimEnd('\'); InstanceId=$ok.instanceId
                  Workload="Microsoft.VisualStudio.Workload.$kind"; NeedsSdk=$false }
    }
    if (@($current | Where-Object { $_.isRebootRequired }).Count) {
        return @{ Action='Restart'; Reason='Visual Studio reports a pending restart. Save your work and restart Windows.' }
    }
    if (-not $current.Count -and -not @($supported | Where-Object { $_.productId -eq $build }).Count) {
        return @{ Action='Install'; Workload='Microsoft.VisualStudio.Workload.VCTools'; NeedsSdk=(-not $SdkReady)
                  Reason='Install Microsoft Build Tools with x64 C++ and Windows SDK from the signed stable bootstrapper.' }
    }
    $action = 'Modify'
    $candidates = @($complete | Where-Object { -not $_.isPrerelease })
    $partial = @($current | Where-Object { $_.isComplete -eq $false -and $_.productId -eq $build })
    if ($partial.Count) {
        if ($current.Count -ne 1 -or $partial[0].isPrerelease -ne $false -or
            $partial[0].isRebootRequired -ne $false -or $partial[0].installationVersion -notmatch '^18\.') {
            return @{ Action='Review'; Reason='No unique stable Build Tools 18 target. No automatic recovery.' }
        }
        $action = 'Recover'
        $candidates = $partial
    }
    $tools = @($candidates | Where-Object { $_.productId -eq $build })
    if ($tools.Count) { $candidates = $tools }
    if ($candidates.Count -ne 1) {
        return @{ Action='Review'; Reason='No single supported Visual Studio 18+ target. Check vswhere -all -products *.' }
    }
    $chosen = $candidates[0]
    $workload = if ($chosen.productId -eq $build) { 'VCTools' } else { 'NativeDesktop' }
    $folder = ([string]$chosen.installationPath).TrimEnd('\')
    if ($folder -notmatch '^[a-zA-Z]:\\[^"\r\n]+$') {
        return @{ Action='Review'; Reason='Unexpected Visual Studio path. No changes.' }
    }
    if (-not $chosen.instanceId) { return @{ Action='Review'; Reason='Missing Visual Studio instance ID.' } }
    $reason = "Add C++ x64 with recommended components and Windows SDK to $folder."
    if ($action -eq 'Recover') {
        $reason = "Incomplete Build Tools $($chosen.instanceId). Retry in $folder using the signed Microsoft stable installer, then modify if needed. Add C++ x64 and Windows SDK. Repair requires separate consent."
    }
    return @{ Action=$action; Path=$folder; Workload="Microsoft.VisualStudio.Workload.$workload"
              InstanceId=$chosen.instanceId; NeedsSdk=(-not $SdkReady); Reason=$reason }
}

function Get-VisualCppPlan {
    $base = [Environment]::GetFolderPath('ProgramFilesX86')
    if (-not $base) { return (Select-VisualCppAction @() @() (Test-WindowsSdk)) }
    $installer = Join-Path $base 'Microsoft Visual Studio\Installer'
    $vswhere = Join-Path $installer 'vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere -PathType Leaf)) {
        if (Test-Path -LiteralPath $installer) {
            return @{ Action='Review'; Reason='vswhere.exe missing. Repair Visual Studio Installer first.' }
        }
        return (Select-VisualCppAction @() @() (Test-WindowsSdk))
    }
    try {
        $raw = @(& $vswhere -all -prerelease -products '*' -format json 2>$null)
        if ($LASTEXITCODE -ne 0 -or -not $raw.Count) { throw 'No inventory' }
        $json = ($raw -join [Environment]::NewLine).Trim()
        if (-not $json.StartsWith('[')) { throw 'Unexpected inventory' }
        $items = @($json | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object { $_ })
        if (@($items | Where-Object { -not $_.productId -or -not $_.installationVersion -or -not $_.instanceId }).Count) {
            throw 'Incomplete inventory'
        }
        $ids = @(& $vswhere -products '*' -prerelease -requires 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64' -property instanceId 2>$null)
        if ($LASTEXITCODE -ne 0) { throw 'Cannot query VC tools' }
        return (Select-VisualCppAction $items $ids (Test-WindowsSdk))
    } catch { return @{ Action='Review'; Reason='Cannot query vswhere. No changes to Visual Studio.' } }
}

function Test-WindowsSdk {
    $roots = @()
    foreach ($key in @('HKLM:\SOFTWARE\Microsoft\Windows Kits\Installed Roots',
                       'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows Kits\Installed Roots')) {
        $path = (Get-ItemProperty -LiteralPath $key -Name KitsRoot10 -ErrorAction SilentlyContinue).KitsRoot10
        if ($path) { $roots += $path }
    }
    $base = [Environment]::GetFolderPath('ProgramFilesX86')
    if ($base) { $roots += Join-Path $base 'Windows Kits\10' }
    foreach ($dir in ($roots | Select-Object -Unique)) {
        $includes = Join-Path $dir 'Include'
        foreach ($version in (Get-ChildItem -LiteralPath $includes -Directory -Filter '10.0.*' -ErrorAction SilentlyContinue)) {
            $lib = Join-Path $dir "Lib\$($version.Name)"
            if ((Test-Path -LiteralPath "$($version.FullName)\um\Windows.h" -PathType Leaf) -and
                (Test-Path -LiteralPath "$($version.FullName)\ucrt\stdio.h" -PathType Leaf) -and
                (Test-Path -LiteralPath "$lib\um\x64\kernel32.lib" -PathType Leaf) -and
                (Test-Path -LiteralPath "$lib\ucrt\x64\ucrt.lib" -PathType Leaf)) { return $true }
        }
    }
    return $false
}

function Get-VisualCppArguments($Plan, [string]$Operation='Modify') {
    $options = '--quiet --norestart'
    if ($Plan.Action -eq 'Install' -and $Operation -eq 'Bootstrap') {
        $options = "--wait $options"
    } else {
        if ($Plan.Action -notin @('Recover','Modify') -or -not $Plan.InstanceId -or
            $Plan.Path -notmatch '^[a-zA-Z]:\\[^"\r\n]+$' -or $Plan.Path.EndsWith('\')) {
            throw 'Invalid Visual Studio target.'
        }
        $options = '--installPath "{0}" {1}' -f $Plan.Path, $options
        if ($Operation -eq 'Repair' -and $Plan.Action -eq 'Recover') { return "repair $options" }
        if ($Operation -eq 'Modify') { $options = "modify $options" }
        elseif ($Operation -eq 'Bootstrap' -and $Plan.Action -eq 'Recover') { $options = "--wait $options" }
        else { throw 'Unexpected Visual Studio operation.' }
    }
    if ($Plan.Workload -ne 'Microsoft.VisualStudio.Workload.VCTools' -and
        -not ($Plan.Action -eq 'Modify' -and $Plan.Workload -eq 'Microsoft.VisualStudio.Workload.NativeDesktop')) {
        throw 'Invalid Visual Studio workload.'
    }
    $options += ' --add "{0};includeRecommended" --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64' -f $Plan.Workload
    if ($Plan.NeedsSdk) { $options += ' --add Microsoft.VisualStudio.Component.Windows11SDK.26100' }
    return $options
}

function Assert-MicrosoftInstaller([string]$File) {
    $item = Get-Item -LiteralPath $File -ErrorAction Stop
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Expected a regular installer file.'
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $File
    if ($signature.Status -ne 'Valid' -or
        $signature.SignerCertificate.Subject -notmatch '(?:^|,\s*)O="?Microsoft Corporation"?(?:,|$)') {
        throw 'Microsoft Authenticode signature not verified. Nothing launched.'
    }
}

function Invoke-VisualCppProcess($Plan, [string]$Operation) {
    $line = Get-VisualCppArguments $Plan $Operation
    $tempDir = $null
    try {
        if ($Operation -eq 'Bootstrap') {
            $url = 'https://aka.ms/vs/stable/vs_buildtools.exe'
            $tempDir = Join-Path ([IO.Path]::GetTempPath()) ('tifore-vs-' + [guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $tempDir -ErrorAction Stop | Out-Null
            $exe = Join-Path $tempDir 'vs_buildtools.exe'
            Write-Host "[C++] Downloading Microsoft Build Tools from $url"
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $exe -ErrorAction Stop
        } else {
            $exe = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\setup.exe'
        }
        Assert-MicrosoftInstaller $exe
        Write-Host "+ $exe $line"
        Write-Host '[C++] Waiting for the installer. This can take several minutes.'
        # Elevate the verified installer alone. Only the bootstrapper supports --wait.
        $proc = Start-Process -FilePath $exe -ArgumentList $line -Verb RunAs -Wait -PassThru -WorkingDirectory ([Environment]::SystemDirectory)
        if ($null -eq $proc.ExitCode) { throw 'Missing Visual Studio exit code.' }
        Write-Host "[C++] $Operation exit $($proc.ExitCode)"
        return $proc.ExitCode
    } finally {
        if ($tempDir) {
            Remove-Item -LiteralPath (Join-Path $tempDir 'vs_buildtools.exe') -Force -ErrorAction SilentlyContinue
            try { [IO.Directory]::Delete($tempDir) } catch { Write-Host "[NOTE] Temporary folder left at $tempDir" }
        }
    }
}

function Assert-VisualCppTarget($Plan, $Current) {
    if ($Plan.InstanceId -cne $Current.InstanceId -or $Plan.Path -ine $Current.Path -or
        $Plan.Workload -ne $Current.Workload -or ($Current.NeedsSdk -and -not $Plan.NeedsSdk)) {
        throw 'Visual Studio target changed after approval. Stopping.'
    }
}

function Invoke-VisualCppStep($Plan, [string]$Operation) {
    $code = Invoke-VisualCppProcess $Plan $Operation
    if ($code -in @(3010,1641)) { return @{ Action='Restart' } }
    if ($code -in @(1001,1003,1618,8006)) { throw "Installer or Visual Studio is busy ($code). Retry after it exits." }
    if ($code -in @(1602,1223,5004,-1073741510)) { throw "Installation cancelled ($code)." }
    # A registered, nonempty directory can reject a fresh install (8004).
    # In that case only modify the same instance after checking its ID again.
    $retry = ($Plan.Action -eq 'Recover' -and ($code -in @(-1,1,1603) -or
              ($code -eq 8004 -and $Operation -eq 'Bootstrap')))
    if ($code -ne 0 -and -not $retry) {
        throw "Visual Studio $Operation exit $code. Check the setup log."
    }
    $after = Get-VisualCppPlan
    if ($after.Action -eq 'Restart') { return $after }
    if ($Plan.Action -ne 'Install') { Assert-VisualCppTarget $Plan $after }
    if ($after.Action -notin @('Ready','Modify','Recover')) { throw "Unexpected state after $Operation. $($after.Reason)" }
    if ($code -ne 0 -and ($after.Action -eq 'Ready' -or $Operation -eq 'Repair')) {
        throw "Visual Studio $Operation failed ($code). Check the setup log."
    }
    return $after
}

function Invoke-VisualCppPlan($Plan, $Current) {
    if ($Current.Action -eq 'Ready') { return }
    if ($Current.Action -eq 'Restart') { return 'Restart' }
    if ($Current.Action -ne $Plan.Action) { throw 'The Visual Studio action changed after approval.' }
    Assert-VisualCppTarget $Plan $Current
    if ($Plan.Action -notin @('Install','Modify','Recover')) { throw $Plan.Reason }
    $op = if ($Plan.Action -eq 'Modify') { 'Modify' } else { 'Bootstrap' }
    $state = Invoke-VisualCppStep $Plan $op
    if ($Plan.Action -eq 'Recover') {
        # The installed setup engine can complete a registered instance even when
        # the bootstrapper could not install over the existing directory.
        if ($state.Action -in @('Modify','Recover')) { $state = Invoke-VisualCppStep $Plan 'Modify' }
        if ($state.Action -eq 'Recover') {
            Show-VisualCppLog
            Write-Host "Build Tools is still incomplete at $($Plan.Path). Repair can reset local settings."
            if ((Read-Host 'Type REPAIR to repair this instance and retry C++, or Enter to stop') -cne 'REPAIR') {
                throw 'Repair declined. No uninstall or cleanup performed.'
            }
            $state = Get-VisualCppPlan
            if ($state.Action -ne 'Restart') { Assert-VisualCppTarget $Plan $state }
            if ($state.Action -eq 'Recover') { $state = Invoke-VisualCppStep $Plan 'Repair' }
            if ($state.Action -eq 'Modify') { $state = Invoke-VisualCppStep $Plan 'Modify' }
        }
    }
    if ($state.Action -eq 'Restart') { return 'Restart' }
    if ($state.Action -ne 'Ready') { throw "C++ x64 or Windows SDK is still unavailable. $($state.Reason)" }
    Write-Host '[OK] Visual Studio inventory and x64 Windows SDK verified.'
}

function Show-VisualCppLog {
    if (-not $env:TEMP) { return }
    $latest = Get-ChildItem -LiteralPath $env:TEMP -File -Filter 'dd_*.log' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^dd_(setup|bootstrapper|client)' } |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) { Write-Host "[LOG] $($latest.FullName)" }
}

function Get-ManagedFlowPath {
    if (-not $env:LOCALAPPDATA) { return '' }
    return Join-Path $env:LOCALAPPDATA "Programs\TiforeDevTools\GitFlowNext\$FlowVersion\git-flow.exe"
}

function Test-ManagedFlow([string]$File) {
    if (-not $File -or -not (Test-Path -LiteralPath $File -PathType Leaf)) { return $false }
    # Hash the extracted executable before running it, including on restored machines.
    $digest = (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
    $pins = @('AMD64','ARM64','X86') | ForEach-Object { (Get-FlowAsset $_).BinarySha }
    if ($digest -notin $pins) { return $false }
    return Test-FlowVersion (Get-ToolVersion $File @('version'))
}

function Test-GitFlowAliasAbsent([string]$GitPath) {
    try {
        $null = & $GitPath config --get-all alias.flow 2>$null
        # Git returns 1 for a missing key. Only that result permits the probe.
        return ($LASTEXITCODE -eq 1)
    } catch { return $false }
}

function Get-FlowPlan($Git) {
    $managed = Get-ManagedFlowPath
    $present = $managed -and (Test-Path -LiteralPath $managed)
    if ($present -and -not (Test-ManagedFlow $managed)) {
        return @{ Action='Review'; Name='Git Flow Next'; Reason="Cannot verify or run $managed. Existing file preserved." }
    }
    $detail = 'Git is missing.'
    if ($Git) {
        if (Test-GitFlowAliasAbsent $Git.Source) {
            $version = Get-ToolVersion $Git.Source @('flow', 'version')
            if (Test-FlowVersion $version) { return @{ Action='Ready'; Name="git flow version = $version" } }
            $detail = if ($version) { "git flow version returned $version" } else { 'git flow version unavailable' }
        } else { $detail = 'Skipped git flow because alias.flow exists or Git configuration could not be checked' }
    }
    if ($present) {
        $quoted = $managed.Replace("'", "''")
        return @{ Action='Direct'; Name="Git Flow Next $FlowVersion via verified git-flow.exe"
                  Reason="$detail. Direct command: & '$quoted' version" }
    }
    return @{ Action='Install'; Name="Git Flow Next $FlowVersion+"; Reason=$detail }
}

function Get-SetupPlan {
    $tools = Get-CoreTools
    $flow = $null
    $vs = $null
    $needs = [ordered]@{
        'Python.Python.3.14' = @('Python 3.11+', [bool]$tools.Python)
        'Git.Git' = @('Git', [bool]$tools.Git)
    }
    if ($Full) {
        $needs['GitHub.cli'] = @('GitHub CLI', [bool]$tools.GitHub)
        $flow = Get-FlowPlan $tools.Git
        $needs['GitFlowNext'] = @($flow.Name, ($flow.Action -in @('Ready','Direct')))
        if (-not $SkipNative) {
            $cm = if ($env:TIFORE_CMAKE) { $env:TIFORE_CMAKE } else { 'cmake.exe' }
            $cmake = Find-Application $cm
            $pair = $false
            if ($cmake) {
                $exe = $cmake.Source
                $ct = Join-Path (Split-Path -Parent $exe) 'ctest.exe'
                $pair = (Test-CMakeVersion (Get-ToolVersion $exe)) -and (Test-CMakeVersion (Get-ToolVersion $ct))
            }
            $needs['Kitware.CMake'] = @('CMake + CTest 4.5.2+', $pair)
            $needs['Ninja-build.Ninja'] = @('Ninja', [bool](Get-ToolVersion 'ninja.exe'))
            $needs['LLVM.LLVM'] = @('clang-format (LLVM)', [bool](Get-ToolVersion 'clang-format.exe'))
            $vs = Get-VisualCppPlan
            $needs['Microsoft.VisualStudio.BuildTools'] = @('Visual Studio 18+ C++ x64 tools', ($vs.Action -eq 'Ready'))
        }
    }
    $missing = @()
    foreach ($id in $needs.Keys) {
        $name, $ok = $needs[$id]
        if ($ok) { Write-Host "[OK] $name" }
        else {
            $tag = 'MISSING/OLD'
            if ($id -eq 'Microsoft.VisualStudio.BuildTools') { $tag = $vs.Action.ToUpperInvariant() }
            if ($id -eq 'GitFlowNext') { $tag = $flow.Action.ToUpperInvariant() }
            Write-Host "[$tag] $name ($id)"
            $missing += $id
        }
    }
    if ($flow -and $flow.Reason) { Write-Host "[FLOW] $($flow.Reason)" }
    if ($vs -and $vs.Reason) { Write-Host "[C++] $($vs.Reason)" }
    return @{ Tools = $tools; Missing = $missing; VS = $vs; Flow = $flow }
}

function Update-TiforeSessionPath {
    # Installers change the registry. Keep terminal-specific entries and import additions.
    foreach ($scope in @('Machine', 'User')) {
        $value = [Environment]::GetEnvironmentVariable('Path', $scope)
        foreach ($item in ($value -split ';')) {
            if ($item -and ($env:Path -split ';') -notcontains $item) {
                $env:Path = "$env:Path;$item"
            }
        }
    }
}

function Add-TiforeUserPath([string]$Directory) {
    if ($Directory.Contains(';')) { throw 'Cannot put a directory containing a semicolon on PATH.' }
    # Preserve unexpanded %VARIABLES%, the value type and the rest of the user's PATH.
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    try {
        $raw = $key.GetValue('Path', $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        if ($null -ne $raw) { $kind = $key.GetValueKind('Path') }
        $entries = @($raw -split ';' | Where-Object { $_ -and $_.TrimEnd('\') -ine $Directory.TrimEnd('\') })
        $updated = (@($Directory) + $entries) -join ';'
        if ($updated -cne $raw) {
            if ($raw -match '%' -or $kind -eq [Microsoft.Win32.RegistryValueKind]::ExpandString) { $key.SetValue('Path', $updated, $kind) }
            else { [Environment]::SetEnvironmentVariable('Path', $updated, 'User') }
        }
    } finally { $key.Dispose() }
    if (($env:Path -split ';')[0] -ine $Directory) { $env:Path = "$Directory;$env:Path" }
}

function Add-DefaultToolPaths {
    # Some installers leave these tools outside PATH. Only add an existing missing tool.
    $bins = [ordered]@{ 'gh.exe' = 'GitHub CLI'; 'git.exe' = 'Git\cmd' }
    if ($Full -and -not $SkipNative) {
        $bins['clang-format.exe'] = 'LLVM\bin'
        if (-not $env:TIFORE_CMAKE) { $bins['cmake.exe'] = 'CMake\bin' }
    }
    foreach ($file in $bins.Keys) {
        if ($file -eq 'gh.exe' -and -not $Full) { continue }
        $dir = Join-Path $env:ProgramFiles $bins[$file]
        if (-not (Find-Application $file) -and (Test-Path -LiteralPath (Join-Path $dir $file) -PathType Leaf)) {
            Add-TiforeUserPath $dir
        }
    }
}

function Install-TiforePackage([string]$Id) {
    $winget = Find-Application 'winget.exe'
    if (-not $winget) { throw 'WinGet missing. Install or update App Installer, or install this package manually.' }
    $line = "install --id $Id --exact --source winget"
    Write-Host "+ winget $line"
    # Direct console output avoids decoding WinGet UTF-8 as the Windows OEM code page.
    $process = Start-Process -FilePath $winget.Source -ArgumentList $line -Wait -PassThru -NoNewWindow
    if ($process.ExitCode -ne 0) { throw "WinGet exit $($process.ExitCode). See its output above." }
}

function Install-Flow {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $asset = Get-FlowAsset $architecture
    $directory = Join-Path $env:LOCALAPPDATA "Programs\TiforeDevTools\GitFlowNext\$FlowVersion"
    $target = Join-Path $directory 'git-flow.exe'
    $filename = "git-flow-next-v$FlowVersion-windows-$($asset.Arch).zip"
    $url = "https://github.com/gittower/git-flow-next/releases/download/v$FlowVersion/$filename"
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
        if ((Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash -ine $asset.BinarySha) {
            throw 'Unexpected Git Flow Next executable digest.'
        }
        New-Item -ItemType Directory -Force -Path $directory | Out-Null
        if (Test-Path -LiteralPath $target) {
            if ((Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $binary).Hash) {
                throw "Existing $target differs from the verified release. It was preserved."
            }
        } else { [IO.File]::Copy($binary, $target, $false) }
        Write-Host '[OK] Git Flow Next executable verified and copied. Checking command resolution next.'
    } finally {
        foreach ($file in @($zip, $binary)) { if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file -Force } }
    }
    Add-TiforeUserPath $directory
}

function Invoke-Helper($Python, [string[]]$Arguments) {
    & $Python.Path -B (Join-Path $Root 'tools/tifore.py') @Arguments | Out-Host
    return $LASTEXITCODE
}

function Invoke-Bootstrap {
    if (-not (Test-Path -LiteralPath (Join-Path $Root 'tools/tifore.py') -PathType Leaf)) { throw 'Run this script from a trusted Tifore checkout.' }
    if ($SkipNative -and -not $Full) { throw 'Use -SkipNative with -Full.' }
    $aliasArgs = @('setup')
    if ($Repair -or $Full) { $aliasArgs += '--repair' }
    if (-not $Check) { Update-TiforeSessionPath }
    $plan = Get-SetupPlan
    if ($Check) {
        if ($plan.Missing.Count) { return 1 }
        return 0
    }

    $probe = 3
    if ($plan.Tools.Git -and $plan.Tools.Python) {
        $probe = Invoke-Helper $plan.Tools.Python ($aliasArgs + '--check')
        if ($probe -eq 0 -and -not $plan.Missing.Count) {
            return Invoke-Helper $plan.Tools.Python @('doctor')
        }
        if ($probe -notin @(0,3)) { return 1 }
    } else { Write-Host 'After setup, register the local git tifore alias in this checkout.' }
    if ($plan.Missing.Count) {
        Write-Host "Items to resolve: $($plan.Missing -join ', ')."
        Write-Host 'Refresh this session. Add missing tool folders to user PATH when needed.'
        if ($plan.Missing -contains 'GitFlowNext' -and $plan.Flow.Action -eq 'Install') {
            Write-Host "Git Flow Next $FlowVersion from gittower/git-flow-next to LocalAppData (SHA-256 verified)."
        }
        if ($plan.Missing -contains 'Microsoft.VisualStudio.BuildTools') {
            if ($plan.VS.Action -in @('Install', 'Modify', 'Recover')) { Write-Host 'C++ tools may require a large download and elevation.' }
            Write-Host 'Use -Full -SkipNative to omit the native toolchain.'
        }
        if ($plan.Missing -contains 'Kitware.CMake' -and $env:TIFORE_CMAKE) {
            Write-Warning 'TIFORE_CMAKE overrides PATH. Check the selected CMake and its sibling CTest.'
        }
    }
    # Do not ask to install anything when only a manual review or reboot remains.
    $pending = @($plan.Missing | Where-Object {
        ($_ -ne 'Microsoft.VisualStudio.BuildTools' -or $plan.VS.Action -in @('Modify','Install','Recover')) -and
        ($_ -ne 'GitFlowNext' -or $plan.Flow.Action -eq 'Install')
    })
    if ($probe -eq 3) { Write-Host 'This plan includes the repository-local alias.' }
    if (($pending.Count -or $probe -eq 3) -and -not (Confirm-Action 'Apply this plan?')) { Write-Host 'Cancelled. No installation or Git configuration changes.'; return 2 }

    $errorsByTool = @{}
    $restart = $false
    if ($pending.Count) {
        Add-DefaultToolPaths
        foreach ($id in $pending) {
            try {
                # A previous installer may also have supplied this component.
                $current = Get-SetupPlan 6>$null
                if ($current.Missing -notcontains $id) { continue }
                if ($id -eq 'GitFlowNext') {
                    if ($plan.Flow.Action -ne 'Install' -or $current.Flow.Action -ne 'Install') { throw $current.Flow.Reason }
                    Install-Flow
                } elseif ($id -eq 'Microsoft.VisualStudio.BuildTools') {
                    if ($current.VS.Action -eq 'Restart') { $restart = $true; continue }
                    $restart = (Invoke-VisualCppPlan $plan.VS $current.VS) -eq 'Restart'
                } else { Install-TiforePackage $id }
            } catch {
                $errorsByTool[$id] = $_.Exception.Message
                Write-Host "[NOTE] $id - $($errorsByTool[$id])"
            } finally {
                Update-TiforeSessionPath
                Add-DefaultToolPaths
            }
        }
        Write-Host 'Checking the resulting environment...'
        $plan = Get-SetupPlan
    }
    if ($plan.VS -and $plan.VS.Action -eq 'Restart') { $restart = $true }
    $failed = $false
    if ($errorsByTool.ContainsKey('Microsoft.VisualStudio.BuildTools') -and $plan.Missing -notcontains 'Microsoft.VisualStudio.BuildTools') {
        Write-Host "[BLOCKED] $($errorsByTool['Microsoft.VisualStudio.BuildTools'])"
        Show-VisualCppLog
        $failed = $true
    }
    foreach ($id in $plan.Missing) {
        if ($restart -and $id -eq 'Microsoft.VisualStudio.BuildTools') { continue }
        $failed = $true
        $detail = $errorsByTool[$id]
        if (-not $detail -and $id -eq 'Microsoft.VisualStudio.BuildTools') { $detail = $plan.VS.Reason }
        if (-not $detail -and $id -eq 'GitFlowNext') { $detail = $plan.Flow.Reason }
        if (-not $detail) { $detail = 'Still unavailable. Check the version and PATH priority.' }
        Write-Host "[BLOCKED] $id - $detail"
        if ($id -eq 'Microsoft.VisualStudio.BuildTools') {
            Write-Host 'Recheck from PowerShell with .\setup.ps1 -Full -Check.'
            Show-VisualCppLog
        }
    }
    if ($plan.Tools.Git -and $plan.Tools.Python) {
        if ($probe -eq 3 -and (Invoke-Helper $plan.Tools.Python ($aliasArgs + '--yes')) -ne 0) { return 1 }
        if ((Invoke-Helper $plan.Tools.Python @('doctor')) -ne 0) { return 1 }
    } else { Write-Host '[BLOCKED] The alias needs Python and Git.'; return 1 }
    if ($restart) { Write-Host '[RESTART] Save your work and restart Windows before building. No automatic reboot.' }
    if ($failed) { Write-Host 'Partial setup. Working components were kept.'; return 1 }
    if ($restart) { return 3010 }
    Write-Host '[OK] Selected tools and local alias ready.'
    return 0
}

if ($MyInvocation.InvocationName -ne '.') {
    Push-Location -LiteralPath $Root
    try { $code = Invoke-Bootstrap } catch { Write-Host "[BLOCKED] $($_.Exception.Message)"; $code = 1 }
    finally { Pop-Location }
    exit $code
}
