$ErrorActionPreference = 'Stop'
$registration = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\JesseAI' -ErrorAction SilentlyContinue
if ($registration.InstallLocation) {
    $desktopApp = Join-Path $registration.InstallLocation 'JesseAI.exe'
    if (Test-Path -LiteralPath $desktopApp -PathType Leaf) {
        Start-Process -FilePath $desktopApp -WorkingDirectory $registration.InstallLocation
        return
    }
}

$url = 'http://127.0.0.1:8765/'
try {
    $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2
} catch {
    $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    $ollamaCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($ollamaCommand) { $ollama = $ollamaCommand.Source }
    if (Test-Path -LiteralPath $ollama) {
        $env:OLLAMA_HOST = '127.0.0.1:11434'
        $env:OLLAMA_NO_CLOUD = '1'
        Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
    }
}
$running = $false
try {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2
    $running = $response.Content -match 'name="jesse-token"'
} catch {}
$config = Join-Path $PSScriptRoot 'python-path.txt'
$python = if (Test-Path $config) { [string](Get-Content -LiteralPath $config -TotalCount 1) } else { 'python.exe' }
if (-not $running) {
    Start-Process -FilePath $python -ArgumentList '-m jesse --no-open' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 1
            if ($response.Content -match 'name="jesse-token"') {
                $running = $true
                break
            }
        } catch {}
        Start-Sleep -Milliseconds 400
    }
}
if (-not $running) { throw 'De lokale Jesse-server kon niet starten op poort 8765.' }

Push-Location -LiteralPath $PSScriptRoot
try {
    & $python -m jesse.chrome $url
    if ($LASTEXITCODE -ne 0) { throw 'Jesse kon Google Chrome niet openen. Controleer of Chrome is geïnstalleerd.' }
} finally {
    Pop-Location
}
