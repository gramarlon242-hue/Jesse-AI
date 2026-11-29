$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName WindowsBase
$inputData = $env:JESSE_UIA_REQUEST | ConvertFrom-Json
if ($inputData.cursor) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class JessePointer {
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
}
'@
    try { $null = [JessePointer]::SetThreadDpiAwarenessContext([IntPtr](-4)) } catch {}
}
$controlView = [Windows.Automation.TreeWalker]::ControlViewWalker
$root = [Windows.Automation.AutomationElement]::RootElement

function Write-Result($result) {
    ConvertTo-Json -Compress -Depth 5 -InputObject $result
}

function Move-JessePointer($window, $target) {
    $null = [JessePointer]::SetForegroundWindow($window)
    $point = [Windows.Point]::new()
    if (!$target.TryGetClickablePoint([ref]$point)) {
        throw 'Maak het gekozen element volledig zichtbaar en probeer opnieuw.'
    }
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $x = [int]$point.X
    $y = [int]$point.Y
    if (![Windows.Forms.SystemInformation]::VirtualScreen.Contains($x, $y)) {
        throw 'Het gekozen element valt buiten het scherm.'
    }
    $start = [Windows.Forms.Cursor]::Position
    for ($i = 1; $i -le 18; $i++) {
        if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
        $portion = $i / 18.0
        if (![JessePointer]::SetCursorPos(
            [int]($start.X + ($x - $start.X) * $portion), [int]($start.Y + ($y - $start.Y) * $portion))) {
            throw 'Windows geeft Jesse geen toegang tot de muisaanwijzer.'
        }
        Start-Sleep -Milliseconds 25
    }
    $current = [Windows.Forms.Cursor]::Position
    $confirmedPoint = [Windows.Point]::new()
    if ([Math]::Abs($current.X - $x) -gt 3 -or [Math]::Abs($current.Y - $y) -gt 3 -or
        !$target.TryGetClickablePoint([ref]$confirmedPoint) -or
        [Math]::Abs($confirmedPoint.X - $x) -gt 3 -or [Math]::Abs($confirmedPoint.Y - $y) -gt 3) {
        throw 'De aanwijzer of het element is verplaatst. Probeer opnieuw.'
    }
    if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
}

try {
    $windows = @()
    $element = $controlView.GetFirstChild($root)
    while ($null -ne $element -and $windows.Count -lt 100) {
        try {
            $info = $element.Current
            if ($info.Name -and $info.NativeWindowHandle -and $info.Name -ne 'Jesse AI') {
                $windows += @{ id = $info.NativeWindowHandle; title = $info.Name }
            }
        } catch {}
        $element = $controlView.GetNextSibling($element)
    }
    if ($inputData.action -eq 'windows') {
        Write-Result @{ windows = @($windows) }
        exit
    }
    $chosenWindow = @($windows | Where-Object { $_.id -eq [int]$inputData.window })
    if ($chosenWindow.Count -ne 1) { throw 'Dit gebruikersvenster is niet meer beschikbaar.' }
    $window = [Windows.Automation.AutomationElement]::FromHandle([IntPtr][int]$inputData.window)
    $condition = [Windows.Automation.Condition]::TrueCondition
    $elements = $window.FindAll([Windows.Automation.TreeScope]::Descendants, $condition)
    $actions = @()
    $index = 0
    foreach ($element in $elements) {
        $index += 1
        if ($index -gt 600 -or $actions.Count -ge 100) { break }
        try { $info = $element.Current } catch { continue }
        if ($info.IsPassword -or !$info.IsEnabled -or $info.IsOffscreen) { continue }
        $invoke = $null
        $value = $null
        $canClick = $element.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)
        $isEdit = $info.ControlType -eq [Windows.Automation.ControlType]::Edit
        $canWrite = $isEdit -and ($info.Name -notmatch 'wachtwoord|password|security code|credit card| pincode') -and $element.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$value)
        $canWrite = $canWrite -and !$value.Current.IsReadOnly
        if (!$info.Name -or (!$canClick -and !$canWrite)) { continue }
        $id = $element.GetRuntimeId() -join ','
        if ($inputData.action -eq 'inspect') {
            $actions += @{ id = $id; label = $info.Name; click = $canClick; write = $canWrite }
            continue
        }
        if ($id -ne $inputData.element -or $info.Name -ne $inputData.label) { continue }
        if ($inputData.action -eq 'click' -and !$canClick) { throw 'Dit element ondersteunt geen klikactie.' }
        if ($inputData.action -eq 'write' -and !$canWrite) { throw 'Dit element is geen bewerkbaar tekstveld.' }
        if ($inputData.highlight -and !$info.BoundingRectangle.IsEmpty) {
            Add-Type -AssemblyName System.Windows.Forms
            Add-Type -AssemblyName System.Drawing
            $rect = $info.BoundingRectangle
            $overlay = [Windows.Forms.Form]::new()
            try {
                $overlay.FormBorderStyle = 'None'
                $overlay.StartPosition = 'Manual'
                $overlay.Bounds = [Drawing.Rectangle]::new([int]$rect.X, [int]$rect.Y, [int]$rect.Width, [int]$rect.Height)
                $overlay.BackColor = [Drawing.Color]::MediumAquamarine
                $overlay.Opacity = 0.38
                $overlay.TopMost = $true
                $overlay.ShowInTaskbar = $false
                $overlay.Enabled = $false
                $overlay.Show()
                [Windows.Forms.Application]::DoEvents()
                Start-Sleep -Milliseconds 450
            } finally { $overlay.Dispose() }
        }
        if ($inputData.cursor) {
            Move-JessePointer ([IntPtr][int]$inputData.window) $element
            $current = $element.Current
            if (!$current.IsEnabled -or $current.IsPassword -or $current.IsOffscreen -or
                $current.Name -ne $info.Name) {
                throw 'Dit bedieningselement is gewijzigd. Inspecteer het venster opnieuw.'
            }
        }
        if ($inputData.action -eq 'click') { $invoke.Invoke() }
        if ($inputData.action -eq 'write') { $value.SetValue([string]$inputData.text) }
        Write-Result @{ done = $true; label = $info.Name }
        exit
    }
    if ($inputData.action -eq 'inspect') {
        Write-Result @{ controls = @($actions); title = $chosenWindow[0].title }
        exit
    }
    throw 'Dit bedieningselement is gewijzigd. Inspecteer het venster opnieuw.'
} catch {
    Write-Result @{ error = $_.Exception.Message }
}
