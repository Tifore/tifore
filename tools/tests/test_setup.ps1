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
    Assert-True ($asset.Sha -cmatch '^[0-9a-f]{64}$') 'Invalid digest'
}
$rejected = $false
try { $null = Get-FlowAsset 'unsupported' } catch { $rejected = $true }
Assert-True $rejected 'Unknown architecture accepted'

# Mock the probes and make any accidental installation fail.
function Get-CoreTools { return @{ Python = $null; Git = $null; GitHub = $null } }
function Install-Package { throw 'Unexpected installation during --check' }
function Install-Flow { throw 'Unexpected download during --check' }
$Check = $true
# The expected failure is simulated. Suppress only the mocked host output.
$probeResult = Invoke-Bootstrap 6>$null
Assert-True ($probeResult -eq 1) 'Missing tools should return 1'
function Get-CoreTools { return @{ Python = @{ Version='3.11' }; Git = @{ Source='missing-git-probe' }; GitHub = $null } }
$Full = $false
Assert-True ((Invoke-Bootstrap 6>$null) -eq 0) 'Local use must only require Git and Python'
$Full = $true
Assert-True ((Invoke-Bootstrap 6>$null) -eq 1) 'Full toolset should report missing tools'
Write-Host '[OK] PowerShell bootstrap tests passed.'
