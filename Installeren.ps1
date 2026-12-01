param([switch]$ZonderModel, [switch]$LichtModel)

$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'JesseAI'
$app = Join-Path $root 'app'

function Find-Python {
    $command = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($command) {
        $result = & $command.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $result) { return $result }
    }
    $known = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    if (Test-Path $known) { return $known }
}

function Install-Package([string]$Id) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw 'Windows Package Manager ontbreekt. Installeer App Installer uit de Microsoft Store en probeer opnieuw.'
    }
    & winget.exe install --id $Id --exact --source winget --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "Installatie van $Id is mislukt met code $LASTEXITCODE." }
}

function Find-Ollama {
    $command = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $known = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path $known) { return $known }
}

try {
    Write-Host 'Jesse AI installeren voor de huidige gebruiker'
    $python = Find-Python
    if (-not $python) {
        Install-Package 'Python.Python.3.12'
        $python = Find-Python
        if (-not $python) { throw 'Python 3.12 is nog niet bereikbaar. Open de installer opnieuw.' }
    }

    if (-not $ZonderModel) {
        $ram = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
        $light = $LichtModel -or $ram -lt 15
        $model = if ($light) { 'qwen3.5:0.8b' } else { 'qwen3.5:4b' }
        $minimum = if ($light) { 3GB } else { 7GB }
        $estimate = if ($light) { 'circa 1,3 GB' } else { 'circa 4 GB' }
        $modelDirectory = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE '.ollama\models' }
        $absoluteModelDirectory = [IO.Path]::GetFullPath($modelDirectory)
        $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($absoluteModelDirectory))
        if ($drive.AvailableFreeSpace -lt $minimum) {
            throw 'Onvoldoende vrije opslag voor het aanbevolen model. Maak ruimte vrij of gebruik -ZonderModel.'
        }
        Write-Host "Aanbevolen lokaal model $model ($estimate download)."
        $ollama = Find-Ollama
        if (-not $ollama) {
            Install-Package 'Ollama.Ollama'
            $ollama = Find-Ollama
            if (-not $ollama) { throw 'Ollama is nog niet bereikbaar. Open de installer opnieuw.' }
        }
        $ready = $false
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            try {
                $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2
                $ready = $true
                break
            } catch {
                if ($attempt -eq 0) {
                    $env:OLLAMA_HOST = '127.0.0.1:11434'
                    $env:OLLAMA_NO_CLOUD = '1'
                    Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
                }
                Start-Sleep -Seconds 1
            }
        }
        if (-not $ready) { throw 'Ollama antwoordt niet op de lokale poort 11434.' }
        & $ollama pull $model
        if ($LASTEXITCODE -ne 0 -and -not $light) {
            $model = 'qwen3.5:0.8b'
            Write-Host "De eerste modeldownload is mislukt. Jesse probeert $model (circa 1,3 GB)."
            & $ollama pull $model
        }
        if ($LASTEXITCODE -ne 0) { throw "Ollama kon $model niet downloaden." }
    }

    & $python -m pip install --user --require-hashes -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'De lokale PDF-lezer kon niet worden geïnstalleerd.' }
    New-Item -ItemType Directory -Path $app -Force | Out-Null
    Copy-Item -Path (Join-Path $PSScriptRoot 'jesse') -Destination $app -Recurse -Force
    Copy-Item -Path (Join-Path $PSScriptRoot 'Start-Jesse.ps1') -Destination $app -Force
    Set-Content -LiteralPath (Join-Path $app 'python-path.txt') -Value $python -Encoding UTF8

    $shell = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $shortcut = $shell.CreateShortcut((Join-Path $desktop 'Jesse AI.lnk'))
    $shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $shortcut.Arguments = "-NoLogo -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $app 'Start-Jesse.ps1')`""
    $shortcut.WorkingDirectory = $app
    $shortcut.Description = 'Open je lokale Jesse AI-werkruimte'
    $shortcut.Save()
    Write-Host 'Jesse AI is geïnstalleerd. De snelkoppeling staat op het bureaublad.'
    & (Join-Path $app 'Start-Jesse.ps1')
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
