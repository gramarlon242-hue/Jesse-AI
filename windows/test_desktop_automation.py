"""Exercise the real UIA transport and mouse on a disposable Windows Forms window."""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jesse.computer import automate, capture_primary_screen

FIXTURE = r'''
Add-Type -AssemblyName System.Windows.Forms
[System.AppContext]::SetSwitch('Switch.UseLegacyAccessibilityFeatures', $false)
[System.AppContext]::SetSwitch('Switch.UseLegacyAccessibilityFeatures.2', $false)
[System.AppContext]::SetSwitch('Switch.UseLegacyAccessibilityFeatures.3', $false)
[Windows.Forms.Application]::EnableVisualStyles()
[Windows.Forms.Application]::SetCompatibleTextRenderingDefault($false)
$f = New-Object Windows.Forms.Form
$f.Text = 'Jesse Bedieningstest'
$f.Width = 700; $f.Height = 500; $f.StartPosition = 'CenterScreen'; $f.KeyPreview = $true
$p = New-Object Windows.Forms.Panel
$p.Dock = 'Fill'; $p.AutoScroll = $true
$f.Controls.Add($p)
$edit = New-Object Windows.Forms.TextBox
$edit.AccessibleName = 'Editor'; $edit.Multiline = $true; $edit.SetBounds(20,20,550,120)
$p.Controls.Add($edit)
$status = New-Object Windows.Forms.Label
$status.Text = 'Gereed'; $status.SetBounds(20,260,400,30)
$p.Controls.Add($status)
$b = New-Object Windows.Forms.Button
$b.Text = 'Klaar'; $b.SetBounds(20,180,120,40)
$b.Add_Click({ $status.Text = 'Geklikt' })
$p.Controls.Add($b)
$f.Add_KeyDown({ if ($_.Control -and $_.KeyCode -eq 'T') { $status.Text = 'Ctrl+T gezien'; $_.Handled = $true } })
for ($i=0; $i -lt 12; $i++) {
 $extra = New-Object Windows.Forms.Button
 $extra.Text = "Extra $i"; $extra.SetBounds(20,(350 + $i*90),150,50); $p.Controls.Add($extra)
}
$f.Add_Shown({ $edit.Focus() })
[Windows.Forms.Application]::Run($f)
'''


DUMP = r'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$window = [Windows.Automation.AutomationElement]::FromHandle([IntPtr][long]$env:JESSE_DUMP_WINDOW)
foreach ($view in @('Raw', 'Control')) {
  "== $view view"
  $walker = if ($view -eq 'Raw') { [Windows.Automation.TreeWalker]::RawViewWalker } else { [Windows.Automation.TreeWalker]::ControlViewWalker }
  $stack = New-Object System.Collections.Stack
  $stack.Push(@($window, 0))
  $count = 0
  while ($stack.Count -gt 0 -and $count -lt 80) {
    $pair = $stack.Pop(); $node = $pair[0]; $depth = $pair[1]; $count += 1
    $i = $node.Current
    $patterns = ($node.GetSupportedPatterns() | ForEach-Object { $_.ProgrammaticName -replace 'PatternIdentifiers.Pattern','' }) -join ','
    ('  ' * $depth) + "$($i.ControlType.ProgrammaticName) name='$($i.Name)' class='$($i.ClassName)' aid='$($i.AutomationId)' fw='$($i.FrameworkId)' offscreen=$($i.IsOffscreen) enabled=$($i.IsEnabled) focusable=$($i.IsKeyboardFocusable) focus=$($i.HasKeyboardFocus) [$patterns]"
    $children = @(); $child = $walker.GetFirstChild($node)
    while ($null -ne $child) { $children += $child; $child = $walker.GetNextSibling($child) }
    [Array]::Reverse($children)
    foreach ($c in $children) { $stack.Push(@($c, ($depth + 1))) }
  }
}
'''


def dump(hwnd):
    """Print what Windows UI Automation really exposes, to diagnose a failing check on a runner."""
    import os
    result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-Command', DUMP], capture_output=True,
                            text=True, env={**os.environ, 'JESSE_DUMP_WINDOW': str(hwnd)}, timeout=60)
    print(result.stdout[-12000:], result.stderr[-2000:], flush=True)


def run():
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        fixture = folder / 'fixture.ps1'
        fixture.write_text(FIXTURE, encoding='utf-8-sig')
        process = subprocess.Popen(['powershell.exe', '-NoLogo', '-NoProfile', '-File', str(fixture)])
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                rows = automate({'action': 'windows'})['windows']
                chosen = next((row for row in rows if row['title'] == 'Jesse Bedieningstest'), None)
                if chosen:
                    break
                time.sleep(.2)
            else:
                raise AssertionError('The fixture window did not appear')
            hwnd = chosen['id']
            def inspect():
                return automate({'action': 'inspect', 'window': hwnd})['controls']
            def act(kind, **fields):
                result = automate({'action': kind, 'window': hwnd, 'cursor': True, **fields})
                assert result.get('done'), result
                time.sleep(.15)
            act('focus')
            controls = inspect()
            editors = [row for row in controls if row.get('write')]
            if len(editors) != 1:
                dump(hwnd)
            assert len(editors) == 1, controls
            editor = editors[0]
            act('write', element=editor['id'], label=editor['label'], text='Start')
            act('keys', keys=['CTRL','A'])
            act('type', text='Brood {kaas}%+ en café')
            editor = next(row for row in inspect() if row['id'] == editor['id'])
            assert editor['value'] == 'Brood {kaas}%+ en café', editor
            ctypes.windll.user32.SetCursorPos(4,4)
            button = next(row for row in inspect() if row['label'] == 'Klaar')
            act('click', element=button['id'], label=button['label'])
            point = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
            assert point.x > 20 and point.y > 20, 'The physical cursor did not move'
            assert any(row['label'] == 'Geklikt' for row in inspect())
            act('keys', keys=['CTRL','T'])
            assert any(row['label'] == 'Ctrl+T gezien' for row in inspect())
            before = {row['id'] for row in inspect()}
            act('scroll', amount=8)
            after = {row['id'] for row in inspect()}
            assert before != after, 'The scroll action did not change visible controls'
            image = folder / 'screen.png'
            capture_primary_screen(image)
            assert image.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
            print('Real Windows focus, field write, Unicode typing, shortcut, mouse movement, click, scroll and screenshot passed', flush=True)
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == '__main__':
    run()
