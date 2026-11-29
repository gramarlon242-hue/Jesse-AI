param([string]$InputFile, [string]$OutputFile)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SetOutputToWaveFile($OutputFile)
    $voice.Speak([IO.File]::ReadAllText($InputFile))
} finally {
    $voice.Dispose()
}
