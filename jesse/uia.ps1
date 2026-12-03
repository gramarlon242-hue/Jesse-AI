$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName WindowsBase
$inputData = $env:JESSE_UIA_REQUEST | ConvertFrom-Json
if ($true) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class JessePointer {
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr window, uint command);
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint from, uint to, bool attach);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window, int command);
    public static bool FocusWindow(IntPtr window) {
        uint pid;
        uint own = GetCurrentThreadId();
        uint foreground = GetWindowThreadProcessId(GetForegroundWindow(), out pid);
        bool attached = foreground != 0 && foreground != own && AttachThreadInput(own, foreground, true);
        try {
            if (IsIconic(window)) ShowWindow(window, 9);
            SetForegroundWindow(window);
            return GetForegroundWindow() == window;
        } finally { if (attached) AttachThreadInput(own, foreground, false); }
    }
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
    [DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
    [StructLayout(LayoutKind.Sequential)] public struct MouseInput {
        public int x, y; public uint data, flags, time; public UIntPtr extra;
    }
    [StructLayout(LayoutKind.Sequential)] public struct KeyInput {
        public ushort key, scan; public uint flags, time; public UIntPtr extra;
    }
    [StructLayout(LayoutKind.Explicit)] public struct InputUnion {
        [FieldOffset(0)] public MouseInput mouse;
        [FieldOffset(0)] public KeyInput key;
    }
    [StructLayout(LayoutKind.Sequential)] public struct Input { public uint type; public InputUnion data; }
    [DllImport("user32.dll")] public static extern uint SendInput(uint count, Input[] inputs, int size);
    public static void TypeCharacter(char c) {
        var down = new Input { type = 1, data = new InputUnion { key = new KeyInput { scan = c, flags = 4 } } };
        var up = down; up.data.key.flags = 6;
        if (SendInput(2, new[] { down, up }, Marshal.SizeOf(typeof(Input))) != 2)
            throw new InvalidOperationException("Windows blokkeert het typen.");
    }
}
'@
    try { $null = [JessePointer]::SetThreadDpiAwarenessContext([IntPtr](-4)) } catch {}
}
$controlView = [Windows.Automation.TreeWalker]::ControlViewWalker
$root = [Windows.Automation.AutomationElement]::RootElement

function Write-Result($result) {
    ConvertTo-Json -Compress -Depth 5 -InputObject $result
}

function Move-JessePointerTo($window, [int]$x, [int]$y) {
    # Glide the real pointer visibly to a screen point inside the active target window.
    $null = [JessePointer]::FocusWindow($window)
    Start-Sleep -Milliseconds 120
    if ([JessePointer]::GetForegroundWindow() -ne $window) { throw 'Het doelvenster is niet actief.' }
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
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
}

function Center-Of($element) {
    $box = $element.Current.BoundingRectangle
    if ($box.IsEmpty -or $box.Width -lt 2 -or $box.Height -lt 2) { return $null }
    return @([int]($box.X + $box.Width / 2), [int]($box.Y + $box.Height / 2))
}

function Invoke-JesseScroll($windowHandle, $window, [int]$amount) {
    # Prefer the app's own scroll support; fall back to the wheel over the middle of the window.
    $condition = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::IsScrollPatternAvailableProperty, $true)
    $candidates = @($window.FindAll([Windows.Automation.TreeScope]::Subtree, $condition))
    $best = $null; $bestArea = 0
    foreach ($candidate in $candidates) {
        $pattern = $null
        if (!$candidate.TryGetCurrentPattern([Windows.Automation.ScrollPattern]::Pattern, [ref]$pattern)) { continue }
        if (!$pattern.Current.VerticallyScrollable) { continue }
        $box = $candidate.Current.BoundingRectangle
        if ($box.IsEmpty) { continue }
        $area = $box.Width * $box.Height
        if ($area -gt $bestArea) { $best = @($candidate, $pattern); $bestArea = $area }
    }
    $target = if ($best) { $best[0] } else { $window }
    $center = Center-Of $target
    if ($null -eq $center) { throw 'Er is geen zichtbaar gebied om te scrollen.' }
    Move-JessePointerTo $windowHandle $center[0] $center[1]
    if ($best) {
        $pattern = $best[1]
        $before = $pattern.Current.VerticalScrollPercent
        $step = if ($amount -gt 0) { [Windows.Automation.ScrollAmount]::SmallIncrement } else { [Windows.Automation.ScrollAmount]::SmallDecrement }
        for ($i = 0; $i -lt [Math]::Abs($amount) * 3; $i++) {
            if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
            try { $pattern.ScrollVertical($step) } catch { break }
        }
        if ($pattern.Current.VerticalScrollPercent -ne $before) { return }
    }
    $wheel = $amount * -120
    [JessePointer]::mouse_event(0x0800, 0, 0, [uint32]([int64]$wheel -band 0xffffffffL), [UIntPtr]::Zero)
}

function Move-JessePointer($window, $target) {
    $point = [Windows.Point]::new(0, 0)
    if (!$target.TryGetClickablePoint([ref]$point)) {
        $center = Center-Of $target
        if ($null -eq $center) { throw 'Maak het gekozen element volledig zichtbaar en probeer opnieuw.' }
        $point = [Windows.Point]::new($center[0], $center[1])
        Move-JessePointerTo $window ([int]$point.X) ([int]$point.Y)
        return
    }
    $x = [int]$point.X
    $y = [int]$point.Y
    Move-JessePointerTo $window $x $y
    $current = [Windows.Forms.Cursor]::Position
    $confirmedPoint = [Windows.Point]::new(0, 0)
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
            if ($info.Name -and $info.NativeWindowHandle -and $info.Name -ne 'Jesse AI' -and $info.ClassName -notin @('Shell_TrayWnd','Progman','WorkerW')) {
                $windows += @{ id = [long]($info.NativeWindowHandle -band 0xffffffffL); title = $info.Name; pid = $info.ProcessId; owner = [JessePointer]::GetWindow([IntPtr][long]($info.NativeWindowHandle -band 0xffffffffL), 4).ToInt64(); active = ([long]($info.NativeWindowHandle -band 0xffffffffL) -eq [JessePointer]::GetForegroundWindow().ToInt64()) }
            }
        } catch {}
        $element = $controlView.GetNextSibling($element)
    }
    if ($inputData.action -eq 'spotify') {
        . ([ScriptBlock]::Create([IO.File]::ReadAllText((Join-Path $env:JESSE_UIA_DIR 'spotify_controls.ps1'))))
        Write-Result (Invoke-SpotifyTransport $windows $inputData.transport)
        exit
    }
    if ($inputData.action -eq 'windows') {
        Write-Result @{ windows = @($windows); folders = @{
            desktop = [Environment]::GetFolderPath('DesktopDirectory'); documents = [Environment]::GetFolderPath('MyDocuments') } }
        exit
    }
    $chosenWindow = @($windows | Where-Object { $_.id -eq [long]$inputData.window })
    if ($chosenWindow.Count -ne 1) { throw 'Dit gebruikersvenster is niet meer beschikbaar.' }
    $window = [Windows.Automation.AutomationElement]::FromHandle([IntPtr][long]$inputData.window)
    if ($null -ne $inputData.expected_title -and $window.Current.Name -ne $inputData.expected_title) {
        throw 'Dit venster is veranderd sinds de laatste waarneming. Bekijk het opnieuw.'
    }
    if ($inputData.action -eq 'read') {
        # The text of the main document (an opened e-mail, article or file), else the visible text labels.
        $windowArea = $window.Current.BoundingRectangle
        $documentType = New-Object Windows.Automation.PropertyCondition(
            [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Document)
        $best = $null; $bestArea = 0
        foreach ($document in @($window.FindAll([Windows.Automation.TreeScope]::Subtree, $documentType))) {
            $box = $document.Current.BoundingRectangle
            if ($box.IsEmpty -or (!$windowArea.IsEmpty -and !$windowArea.IntersectsWith($box))) { continue }
            if ($box.Width * $box.Height -gt $bestArea) { $best = $document; $bestArea = $box.Width * $box.Height }
        }
        $text = ''
        $textPattern = $null
        if ($null -ne $best -and $best.TryGetCurrentPattern([Windows.Automation.TextPattern]::Pattern, [ref]$textPattern)) {
            try { $text = [string]$textPattern.DocumentRange.GetText(20000) } catch { $text = '' }
        }
        if (!$text.Trim()) {
            $parts = New-Object System.Collections.Generic.List[string]
            $total = 0
            foreach ($node in @($window.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition))) {
                try { $info = $node.Current } catch { continue }
                if ($info.IsPassword -or $info.IsOffscreen -or !$info.Name) { continue }
                if ($info.ControlType -notin @([Windows.Automation.ControlType]::Text, [Windows.Automation.ControlType]::Hyperlink,
                        [Windows.Automation.ControlType]::ListItem, [Windows.Automation.ControlType]::DataItem,
                        [Windows.Automation.ControlType]::Header, [Windows.Automation.ControlType]::Edit)) { continue }
                $box = $info.BoundingRectangle
                if ($box.IsEmpty -or (!$windowArea.IsEmpty -and !$windowArea.IntersectsWith($box))) { continue }
                $parts.Add($info.Name); $total += $info.Name.Length
                if ($total -gt 20000) { break }
            }
            $text = $parts -join "`n"
        }
        Write-Result @{ text = $text.Substring(0, [Math]::Min(20000, $text.Length)); title = $window.Current.Name }
        exit
    }
    if ($inputData.action -in @('focus', 'type', 'scroll', 'keys')) {
        $null = [JessePointer]::FocusWindow([IntPtr][long]$inputData.window)
        Start-Sleep -Milliseconds 120
        if ([JessePointer]::GetForegroundWindow() -ne [IntPtr][long]$inputData.window) {
            throw 'Windows kon dit venster niet op de voorgrond zetten.'
        }
        if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
        if ($inputData.action -eq 'focus') {
            $center = Center-Of $window
            if ($null -ne $center) { Move-JessePointerTo ([IntPtr][long]$inputData.window) $center[0] $center[1] }
        }
        if ($inputData.action -in @('type','keys') -and $inputData.focused_element) {
            $focusedNow = [Windows.Automation.AutomationElement]::FocusedElement
            if ($null -eq $focusedNow -or ($focusedNow.GetRuntimeId() -join ',') -ne $inputData.focused_element) {
                throw 'Het actieve veld is veranderd sinds de laatste waarneming.'
            }
        }
        if ($inputData.action -eq 'type') {
            $focused = [Windows.Automation.AutomationElement]::FocusedElement
            if ($null -eq $focused -or !$focused.Current.IsKeyboardFocusable -or
                $focused.Current.ControlType -notin @([Windows.Automation.ControlType]::Edit, [Windows.Automation.ControlType]::Document, [Windows.Automation.ControlType]::ComboBox)) {
                throw 'Geen actief tekstveld gevonden.'
            }
            $focusedValue = $null
            if ($focused.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$focusedValue) -and $focusedValue.Current.IsReadOnly) {
                throw 'Dit tekstveld is alleen-lezen.'
            }
            Move-JessePointer ([IntPtr][long]$inputData.window) $focused
            if ($focused.Current.IsPassword -and !$inputData.allow_sensitive) { throw 'Bevestiging nodig voor een wachtwoordveld.' }
            foreach ($character in ([string]$inputData.text).ToCharArray()) {
                if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
                [JessePointer]::TypeCharacter($character)
            }
        }
        if ($inputData.action -eq 'scroll') {
            Invoke-JesseScroll ([IntPtr][long]$inputData.window) $window ([int]$inputData.amount)
        }
        if ($inputData.action -eq 'keys') {
            Add-Type -AssemblyName System.Windows.Forms
            $names = @{ CTRL = 'ControlKey'; ALT = 'Menu'; SHIFT = 'ShiftKey'; WIN = 'LWin'; ENTER = 'Return';
                        ESC = 'Escape'; PAGEUP = 'Prior'; PAGEDOWN = 'Next'; BACKSPACE = 'Back' }
            $pressed = @()
            try {
                foreach ($name in $inputData.keys) {
                    $mapped = if ($names.ContainsKey($name)) { $names[$name] } elseif ($name -match '^\d$') { 'D' + $name } else { $name }
                    $key = [byte][Windows.Forms.Keys]::$mapped
                    [JessePointer]::keybd_event($key, 0, 0, [UIntPtr]::Zero)
                    $pressed += $key
                }
            } finally {
                [Array]::Reverse($pressed)
                foreach ($key in $pressed) { [JessePointer]::keybd_event($key, 0, 2, [UIntPtr]::Zero) }
            }
        }
        Write-Result @{ done = $true; title = $chosenWindow[0].title }
        exit
    }
    $condition = [Windows.Automation.Condition]::TrueCondition
    $elements = $window.FindAll([Windows.Automation.TreeScope]::Descendants, $condition)
    # Apps such as WPF report scrolled-away controls as on screen; only what overlaps the window is visible.
    $windowBox = $window.Current.BoundingRectangle
    $actions = @()
    $index = 0
    foreach ($element in $elements) {
        $index += 1
        if ($index -gt 2000 -or $actions.Count -ge 250) { break }
        try { $info = $element.Current } catch { continue }
        if (!$info.IsEnabled -or $info.IsOffscreen) { continue }
        $box = $info.BoundingRectangle
        if (!$info.HasKeyboardFocus -and ($box.IsEmpty -or (!$windowBox.IsEmpty -and !$windowBox.IntersectsWith($box)))) { continue }
        $invoke = $null
        $value = $null
        $canClick = $element.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)
        $isEdit = $info.ControlType -eq [Windows.Automation.ControlType]::Edit
        $hasValue = $isEdit -and $element.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$value)
        $readOnly = $hasValue -and $value.Current.IsReadOnly
        $textPattern = $null
        if (!$isEdit -and $info.ControlType -eq [Windows.Automation.ControlType]::Document -and $info.IsKeyboardFocusable) {
            if ($element.TryGetCurrentPattern([Windows.Automation.TextPattern]::Pattern, [ref]$textPattern)) {
                try { $isEdit = $textPattern.DocumentRange.GetAttributeValue([Windows.Automation.TextPattern]::IsReadOnlyAttribute) -eq $false } catch {}
            }
        }
        $isEdit = $isEdit -and !$readOnly
        $canWrite = $hasValue -and !$readOnly -and !$info.IsPassword -and ($info.Name -notmatch 'wachtwoord|password|security code|credit card| pincode')
        $label = if ($info.Name) { $info.Name } elseif ($info.AutomationId) { $info.AutomationId } else { $info.ControlType.ProgrammaticName }
        if (!$canClick -and !$canWrite -and !$info.IsKeyboardFocusable -and !$info.Name) { continue }
        $label = $label.Substring(0, [Math]::Min(200, $label.Length))
        $id = $element.GetRuntimeId() -join ','
        if ($inputData.action -eq 'inspect') {
            $text = $null
            if (!$info.IsPassword -and $canWrite) { $text = ([string]$value.Current.Value).Substring(0, [Math]::Min(4000, ([string]$value.Current.Value).Length)) }
            elseif (!$info.IsPassword -and $isEdit -and $null -ne $textPattern) { $text = $textPattern.DocumentRange.GetText(4000) }
            $actions += @{ id = $id; label = $label; click = ($canClick -or !$info.BoundingRectangle.IsEmpty);
                           write = $isEdit; value = $text; password = $info.IsPassword; focused = $info.HasKeyboardFocus; type = $info.ControlType.ProgrammaticName }
            continue
        }
        if ($id -ne $inputData.element -or $label -ne $inputData.label) { continue }
        if ($inputData.action -eq 'click' -and $info.BoundingRectangle.IsEmpty) { throw 'Dit element heeft geen zichtbare klikpositie.' }
        if ($inputData.action -eq 'write' -and !$isEdit) { throw 'Dit element is geen bewerkbaar tekstveld.' }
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
        if ($info.IsPassword -and !$inputData.allow_sensitive) { throw 'Bevestiging nodig voor een wachtwoordveld.' }
        if ($inputData.cursor -or $inputData.action -eq 'click') {
            Move-JessePointer ([IntPtr][long]$inputData.window) $element
            $current = $element.Current
            if (!$current.IsEnabled -or ($current.IsPassword -and !$inputData.allow_sensitive) -or $current.IsOffscreen -or
                $current.Name -ne $info.Name) {
                throw 'Dit bedieningselement is gewijzigd. Inspecteer het venster opnieuw.'
            }
        }
        if ($null -ne $inputData.expected_title -and $window.Current.Name -ne $inputData.expected_title) {
            throw 'Het venster is veranderd tijdens het voorbereiden van deze actie.'
        }
        if ($inputData.action -eq 'click') {
            [JessePointer]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
            [JessePointer]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
        }
        if ($inputData.action -eq 'write') {
            $element.SetFocus()
            if ($canWrite) { $value.SetValue([string]$inputData.text) } else {
                [JessePointer]::keybd_event(17, 0, 0, [UIntPtr]::Zero)
                try {
                    [JessePointer]::keybd_event(65, 0, 0, [UIntPtr]::Zero)
                    [JessePointer]::keybd_event(65, 0, 2, [UIntPtr]::Zero)
                } finally { [JessePointer]::keybd_event(17, 0, 2, [UIntPtr]::Zero) }
                foreach ($character in ([string]$inputData.text).ToCharArray()) {
                    if ([JessePointer]::GetAsyncKeyState(27) -band 0x8000) { throw 'Windows-actie geannuleerd.' }
                    [JessePointer]::TypeCharacter($character)
                }
            }
        }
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
