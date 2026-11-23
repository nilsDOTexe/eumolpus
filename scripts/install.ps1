# SlideSync installer for Windows.
# Sets up a private Python, the Kokoro voice engine and the voice model, and adds shortcuts.
# Safe to run again: it repairs or updates an existing installation and continues where it stopped.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$SpacyUrl = "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Run([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Exe $($Arguments -join ' ')" }
}

try {
    Step "1/6  Checking for uv (installs and manages Python for SlideSync)"
    $uv = Get-Command uv -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1
    if (-not $uv) {
        $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
        if (-not (Test-Path $uv)) {
            Write-Host "Downloading uv from astral.sh ..."
            Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        }
    }
    if (-not (Test-Path $uv)) { throw "uv could not be installed. See README, section Troubleshooting." }
    Write-Host "uv: $uv"

    $py = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $py)) {
        Step "2/6  Creating a private Python 3.12 for SlideSync (other Python installs are not touched)"
        Run $uv @("venv", ".venv", "--python", "3.12", "--seed")
    } else {
        Step "2/6  Private Python already there"
    }

    Step "3/6  Installing PyTorch (the engine Kokoro runs on)"
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        Write-Host "NVIDIA graphics card found: installing the GPU build."
        $index = "https://download.pytorch.org/whl/cu126"
    } else {
        Write-Host "No NVIDIA graphics card: installing the CPU build (works fine, about 2x faster than real time)."
        $index = "https://download.pytorch.org/whl/cpu"
    }
    Run $uv @("pip", "install", "--python", $py, "torch", "--index-url", $index)

    Step "4/6  Installing SlideSync and the Kokoro voice engine"
    Run $uv @("pip", "install", "--python", $py, "-e", $Root)
    Run $uv @("pip", "install", "--python", $py, $SpacyUrl)

    Step "5/6  Downloading the Kokoro voice model and English voices (about 340 MB, one time)"
    Run $py @("-m", "slidesync.environment", "--download")

    Step "6/6  Creating shortcuts (Desktop and Start menu)"
    $pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
    $shell = New-Object -ComObject WScript.Shell
    foreach ($dir in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
        $lnk = $shell.CreateShortcut((Join-Path $dir "SlideSync.lnk"))
        $lnk.TargetPath = $pyw
        $lnk.Arguments = "-m slidesync.gui"
        $lnk.WorkingDirectory = $Root
        $lnk.IconLocation = (Join-Path $Root "assets\slidesync.ico")
        $lnk.Description = "Narrated training videos from PowerPoint"
        $lnk.Save()
    }

    Write-Host ""
    & $py -m slidesync.environment
    Write-Host ""
    Write-Host "SlideSync is installed. Start it with the 'SlideSync' shortcut on your desktop." -ForegroundColor Green
}
catch {
    Write-Host ""
    Write-Host "Setup failed: $_" -ForegroundColor Red
    Write-Host "Run 'Install SlideSync.bat' again; it continues where it stopped. See README, section Troubleshooting."
    exit 1
}
