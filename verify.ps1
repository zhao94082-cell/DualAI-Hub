param([string]$Package, [switch]$UI, [switch]$Clients)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = if ($env:DUALAI_PYTHON) { $env:DUALAI_PYTHON } else { 'python.exe' }
$env:PYTHONUTF8 = '1'
& $python -B -c "import sys; print(sys.version); sys.exit(sys.version_info < (3,12) or sys.maxsize <= 2**32)"
if ($LASTEXITCODE) { throw 'Python 3.12+ x64 required. Check PATH or DUALAI_PYTHON.' }
foreach ($test in 'tests/test_hub.py','tests/test_release.py') {
    & $python -B $test
    if ($LASTEXITCODE) { throw "Failed $test" }
}
& node.exe --check app/ui.js
if ($LASTEXITCODE) { throw 'JavaScript syntax check failed.' }
& "$PSScriptRoot\build.ps1" -Package $Package
if ($UI) {
    $old = $env:TEMP
    $oldTmp = $env:TMP
    $dir = Join-Path $PSScriptRoot ('build\smoke-' + [guid]::NewGuid().ToString('N').Substring(0,8))
    [void][IO.Directory]::CreateDirectory($dir)
    try {
        $env:TEMP = $dir
        $env:TMP = $dir
        $proc = Start-Process -FilePath "$PSScriptRoot\dist\DualAI-Hub.exe" -ArgumentList '--ui-test' -WindowStyle Hidden -PassThru
        if (!$proc.WaitForExit(60000)) { throw 'UI test timed out.' }
        if ($proc.ExitCode) { throw "UI startup failed. Inspect $dir." }
        $run = Get-ChildItem -LiteralPath $dir -Directory -Filter 'DualAI-Hub-Test-*' | Select-Object -First 1
        if (!$run) { throw 'Missing isolated UI test directory.' }
        $snap = Join-Path $run.FullName 'work\desktop\v2\tests\ui_snaps'
        $check = Get-Content -Raw -Encoding UTF8 -LiteralPath "$snap\verify.json" | ConvertFrom-Json
        if ($check.Count -ne 2 -or $check[0].permMode -ne 'chat' -or $check[0].historyCount -ne 0 -or
            $check[0].permModesCount -ne 4 -or $check[0].permRowsCount -ne 18 -or !$check[0].setup -or
            $check[0].pageSize -ne 12 -or !$check[0].lastIndex -or
            !$check[0].draftOnly -or !$check[0].persistOptIn -or $check[1].clientStatus -ne 2 -or
            !$check[1].batchExited -or !$check[1].deleteDisabledInitially -or $check[1].timeoutOptions -ne 5) {
            throw "UI assertions failed. Inspect $snap."
        }
        foreach ($name in 'v2_home','v2_permissions','v2_models') {
            if ((Get-Item -LiteralPath "$snap\$name.png").Length -lt 1000) { throw "Incomplete UI capture: $name" }
        }
        Write-Output "UI passed. Local screenshots in $snap"
    } finally {
        $env:TEMP = $old
        $env:TMP = $oldTmp
    }
}
if ($Clients) {
    & $python -B tests/probe_clients.py
    if ($LASTEXITCODE) { throw 'Client checks failed.' }
}
& $python -B tools/package_source.py
if ($LASTEXITCODE) { throw 'Source packaging failed.' }
