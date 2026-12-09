# Gera um executável único (HelpTI.exe) pronto para distribuir no Windows 10 e 11
$ErrorActionPreference = "Stop"

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Ambiente virtual .venv não encontrado. Crie o .venv primeiro."
}

Write-Host "Verificando PyInstaller..."
& $py -m pip install --upgrade pyinstaller

Write-Host "Gerando HelpTI.exe com a logo oficial..."
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --icon (Join-Path $PSScriptRoot "assistente_pc\assets\logo.ico") `
    --add-data "assistente_pc\assets;assistente_pc\assets" `
    --collect-all customtkinter `
    --name "HelpTI" `
    (Join-Path $PSScriptRoot "main.py")

Write-Host ""
Write-Host "Pronto! Executável criado em: dist\HelpTI.exe"
