# Offline tests: never install packages, download archives or change Git config.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../../setup.ps1')

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

Assert-True (Test-FlowVersion '2.1.0 (git-flow-next)') 'Minimum version rejected'
Assert-True (Test-FlowVersion '2.2.0 (git-flow-next)') 'Newer version rejected'
Assert-True (-not (Test-FlowVersion '2.0.0 (git-flow-next)')) 'Old version accepted'
Assert-True (-not (Test-FlowVersion '9.0.0 (AVH Edition)')) 'Legacy flow accepted'
Assert-True (-not (Test-FlowVersion '')) 'Empty version accepted'

foreach ($pair in @(@('AMD64','amd64'), @('ARM64','arm64'), @('X86','386'))) {
    $asset = Get-FlowAsset $pair[0]
    Assert-True ($asset.Arch -eq $pair[1]) 'Wrong architecture'
    Assert-True ($asset.BinarySha -cmatch '^[0-9a-f]{64}$') 'Invalid binary digest'
    Assert-True ($asset.Sha -cmatch '^[0-9a-f]{64}$') 'Invalid digest'
}
$rejected = $false
try { $null = Get-FlowAsset 'unsupported' } catch { $rejected = $true }
Assert-True $rejected 'Unknown architecture accepted'

# Selection is pure. No Visual Studio installer runs here.
$instance = @{ productId='Microsoft.VisualStudio.Product.BuildTools'; instanceId='bt'
               installationPath='C:\Program Files\VS\18\BuildTools'; installationVersion='18.13.2'
               isComplete=$true; isPrerelease=$false; isRebootRequired=$false }
$ide = $instance.Clone()
$ide.productId = 'Microsoft.VisualStudio.Product.Community'
$ide.instanceId = 'ide'
$ide.installationPath = 'C:\VS\Community'
Assert-True ((Select-VisualCppAction @() @()).Action -eq 'Install') 'Clean machine has no existing target'
Assert-True ((Select-VisualCppAction @($instance) @('bt')).Action -eq 'Ready') 'Existing tools missed'
Assert-True ((Select-VisualCppAction @($instance,$ide) @('ide')).Action -eq 'Ready') 'Working IDE must take priority'
$modify = Select-VisualCppAction @($ide,$instance) @()
Assert-True ($modify.Action -eq 'Modify' -and $modify.Path -eq $instance.installationPath) 'Must target existing Build Tools'
$line = Get-VisualCppArguments $modify
Assert-True ($line -match '^modify --installPath "C:\\Program Files' -and $line -notmatch '--wait' -and
             $line -match 'Workload.VCTools;includeRecommended' -and $line -match '--norestart') 'Invalid modify arguments'
Assert-True ((Select-VisualCppAction @($ide) @()).Workload -like '*.NativeDesktop') 'IDE needs NativeDesktop'
Assert-True ((Select-VisualCppAction @($instance,$instance) @()).Action -eq 'Review') 'Ambiguous target'
$broken = $instance.Clone()
$broken.isComplete = $false
Assert-True ((Select-VisualCppAction @($broken) @()).Action -eq 'Recover') 'Recover partial Build Tools'
$broken.isRebootRequired = $true
Assert-True ((Select-VisualCppAction @($broken) @()).Action -eq 'Restart') 'Pending reboot ignored'
$broken = $instance.Clone()
$broken.installationVersion = '17.14.1'
Assert-True ((Select-VisualCppAction @($broken) @()).Action -eq 'Review') 'Do not upgrade an older instance blindly'
$broken = $instance.Clone()
$broken.installationPath = 'C:\VS" --remove "anything'
Assert-True ((Select-VisualCppAction @($broken) @()).Action -eq 'Review') 'Invalid target path'
$changed = $false
try { Invoke-VisualCppPlan $modify @{ Action='Install' } } catch { $changed = $true }
Assert-True $changed 'Changed action must not run'
Assert-True (-not (Test-ManagedFlow $PSCommandPath)) 'Untrusted executable accepted'
# Keep the host Git configuration and its expected exit code 1 out of the
# test process. GitHub Actions propagates the last native exit code.
function Test-GitFlowAliasAbsent { return $false }
& {
    function Get-ManagedFlowPath { return $PSCommandPath }
    function Test-ManagedFlow { return $true }
    function Test-GitFlowAliasAbsent { return $true }
    function Get-ToolVersion { return '1.12.3 (AVH Edition)' }
    $fakeGit = @{ Source='mock-git' }
    $state = Get-FlowPlan $fakeGit
    Assert-True ($state.Action -eq 'Direct' -and $state.Reason -match 'AVH Edition') 'Verified copy ignored when Git resolves AVH'
    function Test-GitFlowAliasAbsent { return $false }
    function Get-ToolVersion { throw 'Unexpected git flow invocation with a possible alias' }
    Assert-True ((Get-FlowPlan $fakeGit).Action -eq 'Direct') 'Unsafe probe must fall back to the verified copy'
    function Test-ManagedFlow { return $false }
    Assert-True ((Get-FlowPlan $fakeGit).Action -eq 'Review') 'Modified executable must be preserved and blocked'
}

$pc = $instance.Clone()
$pc.installationVersion = '18.7.11925.98'
$pc.installationPath = 'C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools'
$pc.isComplete = $false
$pc.isLaunchable = $false
$recover = Select-VisualCppAction @($pc) @() $false
Assert-True ($recover.Action -eq 'Recover' -and $recover.NeedsSdk) 'Registered incomplete Build Tools'
Assert-True ((Select-VisualCppAction @($pc,$ide) @()).Action -eq 'Review') 'Ambiguous recovery'
$pc.isPrerelease = $true
Assert-True ((Select-VisualCppAction @($pc) @()).Action -eq 'Review') 'Do not recover previews'
$pc.isPrerelease = $false
$pc.isComplete = $true
$pc.isLaunchable = $true
$needsSdk = Select-VisualCppAction @($pc) @('bt') $false
$ready = Select-VisualCppAction @($pc) @('bt') $true
Assert-True ($needsSdk.Action -eq 'Modify' -and $needsSdk.NeedsSdk) 'Windows SDK was ignored'
$line = Get-VisualCppArguments $recover 'Bootstrap'
Assert-True ($line.Contains('--installPath "' + $pc.installationPath + '"') -and
             $line -match '--quiet' -and $line -match '--wait' -and $line -match '--norestart' -and
             $line -match 'Windows11SDK.26100' -and $line -match 'VC.Tools.x86.x64') 'Bootstrap command'
$line = Get-VisualCppArguments $recover 'Repair'
Assert-True ($line -match '^repair ' -and $line -notmatch '--(add|wait|passive|force)' -and
             $line -match '--quiet --norestart') 'Repair command'
$line = Get-VisualCppArguments (Select-VisualCppAction @() @() $false) 'Bootstrap'
Assert-True ($line -match '--wait' -and $line -notmatch '--installPath') 'Clean install arguments'

& {
    function Get-AuthenticodeSignature {
        return @{ Status=$status; SignerCertificate=@{ Subject=$subject } }
    }
    $status = 'Valid'
    $subject = 'CN=Mock, O=Microsoft Corporation, C=US'
    Assert-MicrosoftInstaller $PSCommandPath
    foreach ($case in @('NotSigned','WrongPublisher')) {
        if ($case -eq 'WrongPublisher') { $status='Valid'; $subject='CN=Microsoft Corporation, O=Other' }
        else { $status='NotSigned' }
        $failed = $false
        try { Assert-MicrosoftInstaller $PSCommandPath } catch { $failed = $true }
        Assert-True $failed 'Invalid installer accepted'
    }
}

# Drive the complete recovery logic. No real process, network or interactive prompt.
& {
    function Invoke-VisualCppProcess($Plan,$Operation) {
        $runs.Add($Operation)
        return $codes.Dequeue()
    }
    function Get-VisualCppPlan { return $states.Dequeue() }
    function Show-VisualCppLog {}
    function Read-Host { $runs.Add('Consent'); return $answer }
    function Test-Recovery($Expected, $ExitCodes, $Snapshots, $Answer='', $Outcome='ok') {
        $runs = [Collections.Generic.List[string]]::new()
        $codes = [Collections.Queue]::new()
        $states = [Collections.Queue]::new()
        foreach ($code in $ExitCodes) { $codes.Enqueue($code) }
        foreach ($s in $Snapshots) { $states.Enqueue($s) }
        $actual = 'ok'
        try {
            $result = Invoke-VisualCppPlan $recover $recover 6>$null
            if ($result) { $actual = $result }
        } catch { $actual = $_.Exception.Message }
        Assert-True (($runs -join ',') -ceq $Expected -and $actual -like $Outcome -and
                     $codes.Count -eq 0 -and $states.Count -eq 0) "Expected $Expected ($Outcome), got $runs ($actual)"
    }
    Test-Recovery 'Bootstrap' @(0) @($ready)
    Test-Recovery 'Bootstrap,Modify' @(0,0) @($needsSdk,$ready)
    Test-Recovery 'Bootstrap,Modify' @(1,0) @($recover,$ready)
    Test-Recovery 'Bootstrap,Modify' @(8004,0) @($recover,$ready)
    Test-Recovery 'Bootstrap,Modify' @(8004,8004) @($recover) '' '*8004*'
    Test-Recovery 'Bootstrap,Modify,Consent' @(1,1603) @($recover,$recover) '' 'Repair declined*'
    Test-Recovery 'Bootstrap,Modify,Consent,Repair,Modify' @(1,1,0,0) @($recover,$recover,$recover,$needsSdk,$ready) 'REPAIR'
    Test-Recovery 'Bootstrap,Modify,Consent,Repair' @(1,1,3010) @($recover,$recover,$recover) 'REPAIR' 'Restart'
    Test-Recovery 'Bootstrap' @(3010) @() '' 'Restart'
    Test-Recovery 'Bootstrap' @(1602) @() '' '*cancelled*'
    Test-Recovery 'Bootstrap' @(1618) @() '' '*busy*'
    Test-Recovery 'Bootstrap' @(5003) @() '' '*5003*'
    Test-Recovery 'Bootstrap' @(1) @($ready) '' '*failed*'
    Test-Recovery 'Bootstrap,Modify' @(0,0) @($needsSdk,$needsSdk) '' '*still unavailable*'
    $other = $recover.Clone()
    $other.InstanceId = 'other'
    Test-Recovery 'Bootstrap' @(1) @($other) '' '*changed*'
    $other = $recover.Clone()
    $other.Path = 'C:\another'
    Test-Recovery 'Bootstrap,Modify,Consent' @(1,1) @($recover,$recover,$other) 'REPAIR' '*changed*'
}

# Mock the probes and make any accidental installation fail.
function Get-ManagedFlowPath { return '' }
function Get-CoreTools { return @{ Python = $null; Git = $null; GitHub = $null } }
function Install-TiforePackage { throw 'Unexpected installation during --check' }
function Install-Flow { throw 'Unexpected download during --check' }
$Check = $true
# The expected failure is simulated. Suppress only the mocked host output.
$probeResult = Invoke-Bootstrap 6>$null
Assert-True ($probeResult -eq 1) 'Missing tools should return 1'
function Get-CoreTools { return @{ Python = @{ Version='3.11' }; Git = @{ Source='missing-git-probe' }; GitHub = $null } }
$Full = $false
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0) 'Local use must only require Git and Python'
$Full = $true
$SkipNative = $true
Assert-True ((Invoke-Bootstrap 6>$null) -eq 1) 'Full toolset should report missing tools'

Assert-True (Test-CMakeVersion 'cmake version 4.5.2') 'Minimum CMake rejected'
Assert-True (Test-CMakeVersion 'ctest version 4.6.1') 'Newer CTest rejected'
Assert-True (-not (Test-CMakeVersion 'cmake version 4.5.1')) 'Outdated CMake accepted'
Assert-True (-not (Test-CMakeVersion 'cmake version 4.5.2-rc1')) 'Release candidate accepted'

# Entirely simulated Windows installation, including an installer failure half-way through.
function Get-VisualCppPlan {
    if ($script:pendingReboot) { return @{ Action='Restart'; Reason='Restart pending' } }
    if ($script:found -contains 'Microsoft.VisualStudio.BuildTools') { return @{ Action='Ready' } }
    if ($script:existing) { return $script:recover }
    return @{ Action='Install' }
}
function Get-FlowPlan($Git) {
    if ($Git -and $script:found -contains 'GitFlowNext') { return @{ Name='Flow'; Action='Ready' } }
    return @{ Name='Flow'; Action='Install' }
}
function Get-CoreTools {
    $core = @{ Python = $null; Git = $null; GitHub = $null }
    if ($script:found -contains 'Python.Python.3.14') { $core.Python = @{ Version='3.14' } }
    if ($script:found -contains 'Git.Git') { $core.Git = @{ Source='test-git' } }
    if ($script:found -contains 'GitHub.cli') { $core.GitHub = @{ Source='test-gh' } }
    return $core
}
function Find-Application([string]$Name) {
    if ($script:found -contains 'Kitware.CMake') { return @{ Source = (Join-Path $PSScriptRoot 'cmake.exe') } }
    return $null
}
function Get-ToolVersion([string]$File) {
    if ($File -like '*cmake.exe') { return 'cmake version 4.5.2' }
    if ($File -like '*ctest.exe' -and -not $script:noCTest) { return 'ctest version 4.5.2' }
    if ($File -eq 'ninja.exe' -and $script:found -contains 'Ninja-build.Ninja') { return '1.13' }
    if ($File -eq 'clang-format.exe' -and $script:found -contains 'LLVM.LLVM') { return 'clang-format version 22' }
    return ''
}
function Confirm-Action([string]$Message) { $script:asks++; return $script:agree }
function Update-TiforeSessionPath { $script:refreshes++ }
function Add-DefaultToolPaths { $script:pathChanges++ }
function Install-TiforePackage([string]$Id) {
    $script:installed += $Id
    if ($Id -eq $script:fail) { throw 'Simulated failure' }
    if ($Id -ne $script:invisible) { $script:found += $Id }
}
function Invoke-VisualCppProcess($Plan, $Operation) {
    if ($Plan.Action -ne 'Install' -or $Operation -ne 'Bootstrap') { throw 'Unexpected installer' }
    Install-TiforePackage 'Microsoft.VisualStudio.BuildTools'
    return 0
}
function Install-Flow { Install-TiforePackage 'GitFlowNext' }
function Invoke-Helper($Python, [string[]]$Arguments) {
    $script:helperCalls += ($Arguments -join ' ')
    return 0
}

$script:existing = $false
$script:pendingReboot = $false
$script:found = @()
$script:installed = @()
$script:helperCalls = @()
$script:asks = 0
$script:refreshes = 0
$script:pathChanges = 0
$script:agree = $false
$script:fail = ''
$script:invisible = ''
$script:noCTest = $false
$Check = $true
$Full = $true
$SkipNative = $false
Assert-True ((Invoke-Bootstrap 6>$null) -eq 1) 'Empty PC passed'
Assert-True (($asks + $refreshes + $pathChanges + $installed.Count + $helperCalls.Count) -eq 0) 'Check mutated state'
$Check = $false
Assert-True ((Invoke-Bootstrap 6>$null) -eq 2) 'Decline must be explicit'
Assert-True (($asks -eq 1) -and ($pathChanges + $installed.Count + $helperCalls.Count -eq 0)) 'Decline changed state'
$script:asks = 0
$script:agree = $true
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0) 'New PC should complete in one call'
Assert-True (($asks -eq 1) -and ($installed.Count -eq 8) -and ($refreshes -ge 9)) 'Expected one plan and eight tools'
Assert-True (($helperCalls -join ',') -eq 'setup --repair --yes,doctor') 'Helper was not set up after installation'
$script:installed = @()
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0 -and $installed.Count -eq 0 -and $asks -eq 1) 'Second call reinstalled tools or prompted again'
$script:noCTest = $true
Assert-True ((Get-SetupPlan 6>$null).Missing -contains 'Kitware.CMake') 'CTest missing from pair was ignored'
$script:noCTest = $false
$script:found = @('Python.Python.3.14','Git.Git')
$script:fail = 'GitHub.cli'
Assert-True ((Invoke-Bootstrap 6>$null 3>$null) -eq 1) 'Failed installer reported success'
Assert-True ($installed -contains 'GitFlowNext' -and $installed -contains 'Microsoft.VisualStudio.BuildTools') 'Installation stopped too early'
$script:installed = @()
$script:fail = ''
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0 -and ($installed -join ',') -eq 'GitHub.cli') 'Resume should only install missing tools'
$script:found = @('Python.Python.3.14','Git.Git','GitHub.cli')
$script:installed = @()
$script:invisible = 'GitFlowNext'
$SkipNative = $true
Assert-True ((Invoke-Bootstrap 6>$null) -eq 1) 'Undetected installation reported success'
Assert-True (($installed -join ',') -eq 'GitFlowNext') 'SkipNative attempted a native package'
$script:invisible = ''
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0) 'Flow should be installed in this session'
# Reproduce the reported PC. Only the existing Build Tools need a change.
$SkipNative = $false
$script:found += @('LLVM.LLVM','Ninja-build.Ninja','Kitware.CMake')
$script:installed = @()
$script:existing = $true
$script:modified = 0
function Invoke-VisualCppPlan($Plan, $Current) {
    Assert-True ($Plan.Action -eq 'Recover' -and $Current.Path -eq $pc.installationPath) 'Wrong install target'
    $script:modified++
    $script:found += 'Microsoft.VisualStudio.BuildTools'
}
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0 -and $modified -eq 1 -and $installed.Count -eq 0) 'Reinstalled existing packages'
$script:pendingReboot = $true
Assert-True ((Invoke-Bootstrap 6>$null) -eq 3010 -and $modified -eq 1) 'Pending reboot was lost'
Write-Host '[OK] PowerShell bootstrap tests passed.'
