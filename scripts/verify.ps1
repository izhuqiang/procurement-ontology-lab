$ErrorActionPreference = 'Stop'
$projectDir = Split-Path $PSScriptRoot -Parent
$tempDir = Join-Path ([IO.Path]::GetTempPath()) ("fulfillment-verify-" + [guid]::NewGuid())
$previousDb = $env:FULFILLMENT_DB_PATH
Push-Location $projectDir
try {
    $env:FULFILLMENT_DB_PATH = Join-Path $tempDir 'verify.sqlite3'
    & ./scripts/bootstrap.ps1
    if (Test-Path .git) { git rev-parse HEAD } else { Write-Output 'Git revision unavailable (source directory)' }
    uv run --project backend fulfillment status
    if ($LASTEXITCODE) { throw '上下文校验失败' }
    uv run --project backend pytest backend/tests -q
    if ($LASTEXITCODE) { throw '后端测试失败' }
    npm.cmd --prefix web run build
    if ($LASTEXITCODE) { throw '类型检查或构建失败' }
    & ./web/node_modules/.bin/playwright.cmd install chromium
    if ($LASTEXITCODE) { throw 'Chromium 安装失败' }
    npm.cmd --prefix web run test:e2e
    if ($LASTEXITCODE) { throw '浏览器验收失败' }
    Write-Output "验收通过 $tempDir"
} finally {
    $env:FULFILLMENT_DB_PATH = $previousDb
    Pop-Location
}
