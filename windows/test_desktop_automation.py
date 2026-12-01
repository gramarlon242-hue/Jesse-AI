"""Exercise the real UIA transport and mouse on a disposable Windows Forms window."""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # page titles can hold any character
from jesse.computer import automate, capture_primary_screen
from jesse.desktop_agent import run_agent

# WPF exposes real UI Automation providers (Edit with Value, Button with Invoke), like ordinary apps.
# A WinForms window hosted by PowerShell exposes only bare panes on the runner, which tests nothing.
FIXTURE = r'''
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase
$window = New-Object Windows.Window
$window.Title = 'Jesse Bedieningstest'
$window.Width = 700; $window.Height = 500; $window.WindowStartupLocation = 'CenterScreen'
$scroll = New-Object Windows.Controls.ScrollViewer
$scroll.VerticalScrollBarVisibility = 'Auto'
$panel = New-Object Windows.Controls.StackPanel
$scroll.Content = $panel
$window.Content = $scroll
$edit = New-Object Windows.Controls.TextBox
$edit.AcceptsReturn = $true; $edit.Height = 120; $edit.Margin = '20'
[Windows.Automation.AutomationProperties]::SetName($edit, 'Editor')
$panel.Children.Add($edit) | Out-Null
$button = New-Object Windows.Controls.Button
$button.Content = 'Klaar'; $button.Width = 120; $button.Height = 40; $button.HorizontalAlignment = 'Left'; $button.Margin = '20,0,0,0'
$panel.Children.Add($button) | Out-Null
$status = New-Object Windows.Controls.TextBlock
$status.Text = 'Gereed'; $status.Margin = '20'
$panel.Children.Add($status) | Out-Null
$button.Add_Click({ $status.Text = 'Geklikt' })
$window.Add_KeyDown({
  if (([Windows.Input.Keyboard]::Modifiers -band [Windows.Input.ModifierKeys]::Control) -and $_.Key -eq 'T') {
    $status.Text = 'Ctrl+T gezien'; $_.Handled = $true
  }
})
for ($i = 0; $i -lt 12; $i++) {
  $extra = New-Object Windows.Controls.Button
  $extra.Content = "Extra $i"; $extra.Width = 150; $extra.Height = 50; $extra.HorizontalAlignment = 'Left'; $extra.Margin = '20,20,0,20'
  $panel.Children.Add($extra) | Out-Null
}
$window.Add_ContentRendered({ $edit.Focus() | Out-Null })
$window.ShowDialog() | Out-Null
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
    $sp = $null; $scrollInfo = ''
    if ($node.TryGetCurrentPattern([Windows.Automation.ScrollPattern]::Pattern, [ref]$sp)) { $scrollInfo = " vscroll=$($sp.Current.VerticalScrollPercent) view=$($sp.Current.VerticalViewSize)" }
    ('  ' * $depth) + "$($i.ControlType.ProgrammaticName) name='$($i.Name)' class='$($i.ClassName)' aid='$($i.AutomationId)' fw='$($i.FrameworkId)' offscreen=$($i.IsOffscreen) enabled=$($i.IsEnabled) focusable=$($i.IsKeyboardFocusable) focus=$($i.HasKeyboardFocus) box=$($i.BoundingRectangle) [$patterns]$scrollInfo"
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
        process = subprocess.Popen(['powershell.exe', '-NoLogo', '-NoProfile', '-STA', '-File', str(fixture)])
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
            def no_model(*args):
                raise AssertionError('Literal input must not call a language model')
            act('keys', keys=['CTRL','A'])
            run_agent('typ "Snel en café"', no_model, no_model, lambda: None, lambda *args: None)
            editor = next(row for row in inspect() if row['id'] == editor['id'])
            assert editor['value'] == 'Snel en café', editor
            run_agent('druk op Ctrl+T', no_model, no_model, lambda: None, lambda *args: None)
            assert any(row['label'] == 'Ctrl+T gezien' for row in inspect())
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
            if before == after:
                print('before', sorted(before), 'after', sorted(after), flush=True)
                dump(hwnd)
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
