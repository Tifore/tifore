$ErrorActionPreference = 'Stop'

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

if ($IsWindows) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    $vs = & $vswhere -latest -products '*' -version '[18.0,19.0)' `
        -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ($LASTEXITCODE -ne 0 -or -not $vs) { throw 'Visual Studio 2026 with MSVC not found' }
    & (Join-Path $vs 'Common7/Tools/Launch-VsDevShell.ps1') -Arch amd64 -HostArch amd64 -SkipAutomaticLocation
    $env:CXX = 'cl.exe'
    Get-Command cl.exe | Format-List Source
    $ctestName = 'ctest.exe'
} elseif ($IsLinux) {
    $env:CXX = 'g++-15'
    Invoke-Checked $env:CXX @('--version')
    $ctestName = 'ctest'
} else {
    $env:CXX = 'clang++'
    Invoke-Checked $env:CXX @('--version')
    $ctestName = 'ctest'
}

$cmake = $env:TIFORE_CMAKE
$ctest = Join-Path (Split-Path -Parent $cmake) $ctestName
Invoke-Checked $cmake @('--version')
Invoke-Checked 'ninja' @('--version')
$buildTypes = if ($env:BUILD_TYPE -eq 'Debug + Release') { @('Debug', 'Release') } else { @($env:BUILD_TYPE) }
$failedConfigurations = @()

foreach ($buildType in $buildTypes) {
    Write-Host "::group::$buildType - Configure, build and test"
    try {
        $build = "build/$buildType"
        $configuration = @('-S', '.', '-B', $build, '-G', 'Ninja',
            "-DCMAKE_BUILD_TYPE=$buildType", "-DCMAKE_TRY_COMPILE_CONFIGURATION=$buildType", '-DBUILD_TESTING=ON',
            '-DTIFORE_WARNINGS_AS_ERRORS=ON', '-DTIFORE_TEST_WARNINGS=ON', "-DTIFORE_PRERELEASE=$env:TIFORE_PRERELEASE")
        if ($IsWindows) {
            # Keep debug information in object files during CI compilation.
            # This avoids dependency on the shared MSVC PDB manager.
            $configuration += '-DCMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded'
        }
        Invoke-Checked $cmake $configuration
        Invoke-Checked $cmake @('--build', $build, '--parallel')
        Invoke-Checked $ctest @('--test-dir', $build, '--output-on-failure', '--no-tests=error')
        if ($buildType -eq 'Release') {
            $python = if ($IsWindows) { 'python' } else { 'python3' }
            $probe = 'import sys, pathlib; sys.path.insert(0,"tools"); import verify; verify.check_rejections(sys.argv[1], pathlib.Path(sys.argv[2]))'
            Invoke-Checked $python @('-B', '-c', $probe, $cmake, $build)
        }
    } catch {
        Write-Warning "$buildType failed: $_"
        $failedConfigurations += $buildType
    } finally {
        Write-Host '::endgroup::'
    }
}

if ($failedConfigurations.Count -gt 0) {
    throw "Failed configurations: $($failedConfigurations -join ', ')"
}
