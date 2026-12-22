$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$url = 'https://github.com/Kitware/CMake/releases/download/v4.5.2'
$directory = Join-Path $env:RUNNER_TEMP 'tifore-cmake'
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$manifest = Join-Path $directory 'cmake-4.5.2-SHA-256.txt'
$archive = Join-Path $directory $env:CMAKE_ARCHIVE

# Verify the official checksum manifest before trusting its contents.
Invoke-WebRequest "$url/cmake-4.5.2-SHA-256.txt" -OutFile $manifest
$manifestHash = 'f273c114d9c987100270e48943cda6de29bf97a182fb01bd2b6b140bcc39a9d1'
if ((Get-FileHash $manifest -Algorithm SHA256).Hash -ine $manifestHash) {
    throw 'CMake checksum manifest mismatch'
}
$pattern = '^([0-9a-fA-F]{64})\s+\*?' + [regex]::Escape($env:CMAKE_ARCHIVE) + '$'
$entry = @(Get-Content $manifest | Where-Object { $_ -match $pattern })
if ($entry.Count -ne 1) { throw 'CMake archive checksum not found' }
$expected = [regex]::Match($entry[0], $pattern).Groups[1].Value
Invoke-WebRequest "$url/$env:CMAKE_ARCHIVE" -OutFile $archive
if ((Get-FileHash $archive -Algorithm SHA256).Hash -ine $expected) {
    throw 'CMake archive checksum mismatch'
}

if ($IsWindows) {
    Expand-Archive -LiteralPath $archive -DestinationPath $directory
    $executableName = 'cmake.exe'
} else {
    tar -xzf $archive -C $directory
    if ($LASTEXITCODE -ne 0) { throw 'CMake archive extraction failed' }
    $executableName = 'cmake'
}
$cmake = @(Get-ChildItem -LiteralPath $directory -Recurse -File -Filter $executableName |
    Where-Object { $_.Directory.Name -eq 'bin' })
if ($cmake.Count -ne 1) { throw 'Expected exactly one CMake executable' }
# Preserve the selected binary even if Visual Studio changes PATH later.
"TIFORE_CMAKE=$($cmake[0].FullName)" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
