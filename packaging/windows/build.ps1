param(
    [string]$Python = "uv"
)
$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $Root
& $Python run pyinstaller --clean --noconfirm packaging/fm-ai-assistent.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Windows executable: dist\fm-ai-assistent.exe"
