$ErrorActionPreference = 'Stop'
$deps = Join-Path (Split-Path $PSScriptRoot) '.agent\uti-deps-129'
$old = $env:PYTHONPATH
Push-Location (Join-Path $PSScriptRoot 'uti_flasher')
try {
    if (Test-Path $deps) { $env:PYTHONPATH = "$deps;$old" }
    $name = 'UTI-Station-Beta'
    $out = Join-Path $PSScriptRoot 'release'
    if (Test-Path (Join-Path $out $name)) {
        $out = Join-Path $out (Get-Date -Format 'yyyyMMdd-HHmmss')
    }
    python -B main.py --check-beta
    if ($LASTEXITCODE) { throw 'Source check failed' }
    python -B -m PyInstaller --log-level ERROR --distpath $out --workpath ..\pack-beta UTIFlasher.spec
    if ($LASTEXITCODE) { throw 'PyInstaller failed' }
    $exe = Join-Path $out "$name\$name.exe"
    python -B -c "import subprocess,sys; sys.exit(subprocess.run(sys.argv[1:],timeout=60).returncode)" $exe --check-beta
    if ($LASTEXITCODE) { throw 'Failed: --check-beta' }
    Write-Output 'OK: --check-beta'
    Write-Output $exe
} finally {
    $env:PYTHONPATH = $old
    Pop-Location
}
