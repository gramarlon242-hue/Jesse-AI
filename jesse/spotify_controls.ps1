# This runs inside the existing UI Automation transport, with the same foreground and physical pointer checks.
function Get-SpotifySurface($window, $processName) {
    if ($processName -eq 'Spotify') { return $window }
    if ($processName -ne 'chrome') { return }
    # Only Chrome's own address field is authoritative. A page may name itself or a field "Spotify".
    $edits = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Edit)
    foreach ($edit in $window.FindAll([Windows.Automation.TreeScope]::Descendants, $edits)) {
        if ($edit.Current.AutomationId -ne 'addressEditBox' -and
            $edit.Current.Name -notin @('Address and search bar','Adres- en zoekbalk')) { continue }
        $node = $controlView.GetParent($edit)
        $inToolbar = $false
        while ($null -ne $node -and !$node.Equals($window)) {
            if ($node.Current.ControlType -eq [Windows.Automation.ControlType]::Document) { $inToolbar = $false; break }
            if ($node.Current.ControlType -eq [Windows.Automation.ControlType]::ToolBar) { $inToolbar = $true }
            $node = $controlView.GetParent($node)
        }
        $value = $null
        if (!$inToolbar -or !$edit.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$value)) { continue }
        if ($value.Current.Value -notmatch '^(?:https://)?open\.spotify\.com(?:/[^\s]*)?$') { return }
        $documents = New-Object Windows.Automation.PropertyCondition(
            [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Document)
        foreach ($doc in $window.FindAll([Windows.Automation.TreeScope]::Descendants, $documents)) {
            if (!$doc.Current.IsOffscreen -and !$doc.Current.BoundingRectangle.IsEmpty) { return $doc }
        }
        return
    }
}

function Get-TransportButtons($surface, $direction) {
    $labels = @{
        next = '^(?:Next(?: track| song)?|Skip to next(?: track| song)?|Volgend(?:e)?(?: nummer| liedje)?)(?:\s*\([^)]{1,32}\))?$'
        previous = '^(?:Previous(?: track| song)?|Skip to previous(?: track| song)?|Vorig(?:e)?(?: nummer| liedje)?)(?:\s*\([^)]{1,32}\))?$'
        pause = '^(?:Pause|Pause playback|Pauzeren|Pauze)(?:\s*\([^)]{1,32}\))?$'
        resume = '^(?:Play|Resume|Afspelen|Hervatten)(?:\s*\([^)]{1,32}\))?$'
    }
    $buttons = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Button)
    foreach ($button in $surface.FindAll([Windows.Automation.TreeScope]::Descendants, $buttons)) {
        $info = $button.Current
        if ($info.IsOffscreen -or !$info.IsEnabled -or $info.BoundingRectangle.IsEmpty -or $info.Name -notmatch $labels[$direction]) { continue }
        # The main play button lives beside the previous/next transport, unlike a playlist card or carousel.
        $parent = $controlView.GetParent($button)
        for ($depth = 0; $depth -lt 3 -and $null -ne $parent -and !$parent.Equals($surface); $depth++) {
            $neighbors = @($parent.FindAll([Windows.Automation.TreeScope]::Descendants, $buttons) |
                Where-Object { !$_.Current.IsOffscreen } | ForEach-Object { $_.Current.Name })
            if ($neighbors.Count -le 15 -and ($neighbors -match $labels['resume'] -or $neighbors -match $labels['pause']) -and
                ($neighbors -match $labels['next'] -or $neighbors -match $labels['previous'])) {
                $button
                break
            }
            $parent = $controlView.GetParent($parent)
        }
    }
}

function Invoke-SpotifyTransport($windows, $direction) {
    $players = @()
    foreach ($item in $windows) {
        $process = Get-Process -Id $item.pid -ErrorAction SilentlyContinue
        if ($process.ProcessName -notin @('chrome','Spotify')) { continue }
        $hwnd = [IntPtr][long]$item.id
        $win = [Windows.Automation.AutomationElement]::FromHandle($hwnd)
        $surface = Get-SpotifySurface $win $process.ProcessName
        if ($null -ne $surface) {
            $players += @{ hwnd = $hwnd; window = $win; process = $process.ProcessName; active = $item.active }
        }
    }
    if ($players.Count -eq 0) { return @{ state = 'absent' } }
    if ($players.Count -gt 1) { $players = @($players | Where-Object { $_.active }) }
    if ($players.Count -ne 1) { return @{ state = 'ambiguous' } }
    $player = $players[0]
    if (![JessePointer]::FocusWindow($player.hwnd)) { return @{ state = 'switched' } }
    $surface = Get-SpotifySurface $player.window $player.process
    if ($null -eq $surface) { return @{ state = 'switched' } }
    $candidates = @(Get-TransportButtons $surface $direction)
    if ($candidates.Count -gt 1) { return @{ state = 'ambiguous' } }
    $opposite = @{ pause = 'resume'; resume = 'pause' }[$direction]
    if ($candidates.Count -eq 0) {
        if ($opposite -and @(Get-TransportButtons $surface $opposite).Count -eq 1) { return @{ state = 'already' } }
        $login = New-Object Windows.Automation.OrCondition(
            (New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::NameProperty, 'Inloggen')),
            (New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::NameProperty, 'Log in')))
        if ($null -ne $surface.FindFirst([Windows.Automation.TreeScope]::Descendants, $login)) { return @{ state = 'login' } }
        return @{ state = 'unavailable' }
    }
    $button = $candidates[0]
    $label = $button.Current.Name
    $title = $player.window.Current.Name
    Move-JessePointer $player.hwnd $button
    $surface = Get-SpotifySurface $player.window $player.process
    if ($null -eq $surface -or [JessePointer]::GetForegroundWindow() -ne $player.hwnd -or
        $button.Current.Name -ne $label -or !$button.Current.IsEnabled) { return @{ state = 'switched' } }
    $pos = [Windows.Forms.Cursor]::Position
    $hit = [Windows.Automation.AutomationElement]::FromPoint([Windows.Point]::new($pos.X,$pos.Y))
    while ($null -ne $hit -and !$hit.Equals($button) -and !$hit.Equals($player.window)) { $hit = $controlView.GetParent($hit) }
    if ($null -eq $hit -or !$hit.Equals($button) -or ([JessePointer]::GetAsyncKeyState(27) -band 0x8000)) { return @{ state = 'switched' } }
    [JessePointer]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [JessePointer]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
    for ($i = 0; $i -lt 5; $i++) {
        Start-Sleep -Milliseconds 180
        $surface = Get-SpotifySurface $player.window $player.process
        if ($null -eq $surface) { break }
        if ($opposite -and @(Get-TransportButtons $surface $opposite).Count -eq 1) { return @{ state = 'confirmed' } }
        $now = $player.window.Current.Name
        if (!$opposite -and $now -and $now -ne $title) { return @{ state = 'changed'; title = ($now -replace ' - Google Chrome$','') } }
    }
    return @{ state = 'clicked'; label = $label }
}
