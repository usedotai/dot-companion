# Public Windows bootstrap. Run in PowerShell; no Python, Git or npm needed.
param(
    [string]$Root = "$env:LOCALAPPDATA\DotCompanion",
    [string]$Source = '',
    [switch]$NoOpen
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Release = 'v0.1.0-alpha.8'
$Version = '0.1.0a8'
$SourceSha = '6bf5d0d1e508337ace50f53d0dcdfabdffb16ed5fe0e430a6d236e424293dda5'
$UvVersion = '0.13.13'
$UvSha = 'b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a'
$TempDir = $null
$SavedEnv = @{}
foreach ($Name in @('UV_PYTHON_INSTALL_DIR', 'UV_CACHE_DIR', 'UV_PYTHON_BIN_DIR')) {
    $SavedEnv[$Name] = [Environment]::GetEnvironmentVariable($Name, 'Process')
}
function Download([string]$Url, [string]$Destination) {
    for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
        try { Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Destination; return }
        catch { if ($Attempt -eq 3) { throw }; Start-Sleep -Seconds 2 }
    }
}
function Verify([string]$Path, [string]$Expected) {
    if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) {
        throw 'Download checksum did not match. Nothing from this download was executed. Please retry.'
    }
}
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $Arch = $env:PROCESSOR_ARCHITEW6432
    if (-not $Arch) { $Arch = $env:PROCESSOR_ARCHITECTURE }
    if ($Arch -ne 'AMD64') { throw 'This Windows installer currently supports x64 PCs. Windows ARM64 has not been validated yet.' }
    if (-not [IO.Path]::IsPathRooted($Root)) { throw 'Choose an absolute installation path.' }
    $Root = [IO.Path]::GetFullPath($Root)
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    $TempDir = Join-Path ([IO.Path]::GetTempPath()) ('dot-companion-setup-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $TempDir | Out-Null
    Write-Host "`n  Dot Companion" -ForegroundColor Cyan
    Write-Host "  A little setup. A companion of your own.`n"
    Write-Host '  [1/4] Preparing a private Python runtime...'
    $Archive = Join-Path $TempDir 'uv.zip'
    Download "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip" $Archive
    Verify $Archive $UvSha
    Expand-Archive -LiteralPath $Archive -DestinationPath (Join-Path $TempDir 'uv')
    $Uv = (Get-ChildItem (Join-Path $TempDir 'uv') -Filter 'uv.exe' -Recurse | Select-Object -First 1).FullName
    if (-not $Uv) { throw 'The verified runtime archive did not contain uv.exe.' }
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'python'
    $env:UV_CACHE_DIR = Join-Path $TempDir 'uv-cache'
    $env:UV_PYTHON_BIN_DIR = Join-Path $TempDir 'python-bin'
    $PythonLog = Join-Path $Root 'python-install.log'
    # Native stderr is progress, not a PowerShell exception. Check the exit code.
    $ErrorActionPreference = 'Continue'
    & $Uv python install 3.13 --no-progress *> $PythonLog
    $Code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($Code -ne 0) { throw "Python setup needs attention. See $PythonLog" }
    $Python = (& $Uv python find --managed-python 3.13 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Python)) { throw 'Managed Python could not be located.' }
    Write-Host '  [2/4] Downloading and verifying Companion...'
    $ReleaseId = ''
    if ($Source) {
        $Source = [IO.Path]::GetFullPath($Source)
        Write-Host '        Using your explicitly selected local source.'
    } else {
        $Archive = Join-Path $TempDir 'companion.tar.gz'
        Download "https://github.com/usedotai/dot-companion/releases/download/$Release/dot_companion-$Version.tar.gz" $Archive
        Verify $Archive $SourceSha
        $Extract = Join-Path $TempDir 'source'
        & $Python -c 'import sys,tarfile; a=tarfile.open(sys.argv[1]); entries=a.getmembers(); assert all(x.isfile() or x.isdir() for x in entries); a.extractall(sys.argv[2], filter=''data'')' $Archive $Extract
        if ($LASTEXITCODE -ne 0) { throw 'The verified source archive could not be extracted.' }
        $Source = Join-Path $Extract "dot_companion-$Version"
        $ReleaseId = $SourceSha
    }
    Write-Host "  [3/4] Installing your companion...`n        First setup can take a few minutes."
    $InstallArgs = @((Join-Path $Source 'scripts\install.py'), '--source', $Source, '--root', $Root)
    if ($ReleaseId) { $InstallArgs += @('--release-id', $ReleaseId) }
    & $Python @InstallArgs
    if ($LASTEXITCODE -ne 0) { throw 'Companion installation paused. Review the message above and retry.' }
    Write-Host "`n  [4/4] Ready to meet your companion.`n" -ForegroundColor Green
    Write-Host '  Next: choose a name and character, then connect a model.'
    Write-Host '  Native computer control is currently available on macOS only.'
    $Launcher = Join-Path $Root 'dot-companion.cmd'
    Write-Host "  Reopen anytime: & `"$Launcher`" --open`n"
    if (-not $NoOpen) {
        Write-Host "  Opening onboarding. Keep this window open while Companion runs.`n"
        & $Launcher --open
        if ($LASTEXITCODE -ne 0) { throw 'Companion could not start. Check whether another instance is already running.' }
    }
} catch {
    Write-Host "`n  Setup paused: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host '  Please retry the same command after resolving the error. Existing conversations are preserved.'
    throw
} finally {
    foreach ($Name in $SavedEnv.Keys) { [Environment]::SetEnvironmentVariable($Name, $SavedEnv[$Name], 'Process') }
    if ($TempDir -and (Test-Path -LiteralPath $TempDir)) { Remove-Item -LiteralPath $TempDir -Recurse -Force }
}
