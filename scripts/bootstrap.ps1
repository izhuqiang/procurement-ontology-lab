$ErrorActionPreference = 'Stop'
$projectDir = Split-Path $PSScriptRoot -Parent
Push-Location $projectDir
try {
    uv sync --project backend --frozen
    if ($LASTEXITCODE) { throw '后端依赖安装失败' }
    npm.cmd --prefix web ci --no-audit --no-fund
    if ($LASTEXITCODE) { throw '前端依赖安装失败' }
    uv run --project backend fulfillment migrate
    if ($LASTEXITCODE) { throw '迁移失败' }
    uv run --project backend fulfillment init-demo
    if ($LASTEXITCODE) { throw '初始化失败' }
} finally { Pop-Location }
