$ErrorActionPreference = 'Stop'
$old = $env:PYTHONPATH
Push-Location (Join-Path $PSScriptRoot 'uti_flasher')
try {
    $deps = Join-Path (Split-Path $PSScriptRoot) '.agent\uti-deps-129'
    $env:PYTHONPATH = "$deps;$old"
    if (Test-Path 'release\UTIFlasher') { throw 'Move the previous release to a backup first.' }
    python -B main.py --check-beta
    if ($LASTEXITCODE) { throw 'Source check failed' }
    python -B -m PyInstaller --log-level ERROR --distpath release --workpath ..\pack-release UTIFlasher.spec -- --release
    if ($LASTEXITCODE) { throw 'PyInstaller failed' }
    $exe = (Resolve-Path 'release\UTIFlasher\UTIFlasher.exe').Path
    foreach ($arg in '--check-release','--cleanup-selftest') {
        python -B -c "import subprocess,sys;sys.exit(subprocess.run(sys.argv[1:],timeout=90).returncode)" $exe $arg
        if ($LASTEXITCODE) { throw "Failed: $arg" }
    }
    Write-Output $exe
} finally {
    $env:PYTHONPATH = $old
    Pop-Location
}
