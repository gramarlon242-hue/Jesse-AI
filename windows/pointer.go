//go:build windows

package main

import (
	"bufio"
	"io"
	"path/filepath"
	"runtime"
	"strings"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

const pointerClass = "JesseAI.DesktopPointer"
const pointerCommand = 0x8003
const (
	pointerHide uintptr = iota
	pointerFollow
	pointerLaunch
	pointerChrome
	pointerIdle
)

func linger(mode uintptr) time.Duration {
	if mode == pointerChrome || mode == pointerLaunch {
		return 3 * time.Second
	}
	return 1500 * time.Millisecond
}

var pointerGDI = windows.NewLazySystemDLL("gdi32.dll")
var foregroundWindow = user32.NewProc("GetForegroundWindow")
var windowRect = user32.NewProc("GetWindowRect")

type monitorInfo struct {
	size          uint32
	monitor, work windows.Rect
	flags         uint32
}

func pointerMonitor(p point) windows.Rect {
	packed := uintptr(uint32(p.X)) | uintptr(uint32(p.Y))<<32
	monitor, _, _ := user32.NewProc("MonitorFromPoint").Call(packed, 2)
	var info monitorInfo
	info.size = uint32(unsafe.Sizeof(info))
	user32.NewProc("GetMonitorInfoW").Call(monitor, uintptr(unsafe.Pointer(&info)))
	return info.monitor
}

// Chromium-based browsers share a window class. Check the owner before pointing at Chrome.
type chromeWindowOwner struct {
	pid    uint32
	chrome bool
}

func (owner *chromeWindowOwner) matches(hwnd uintptr) bool {
	var pid uint32
	if _, err := windows.GetWindowThreadProcessId(windows.HWND(hwnd), &pid); err != nil || pid == 0 {
		return false
	}
	if pid != owner.pid {
		owner.pid, owner.chrome = 0, false
		process, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
		if err != nil {
			return false
		}
		defer windows.CloseHandle(process)
		var image [1024]uint16
		size := uint32(len(image))
		if windows.QueryFullProcessImageName(process, 0, &image[0], &size) != nil {
			return false
		}
		owner.pid = pid
		owner.chrome = strings.EqualFold(filepath.Base(windows.UTF16ToString(image[:size])), "chrome.exe")
	}
	return owner.chrome
}

func launchPoint(mode, foreground uintptr, owner *chromeWindowOwner) (point, bool) {
	if foreground == 0 {
		return point{}, false
	}
	var name [256]uint16
	user32.NewProc("GetClassNameW").Call(foreground, uintptr(unsafe.Pointer(&name[0])), uintptr(len(name)))
	class := windows.UTF16ToString(name[:])
	if mode == pointerChrome && (class != "Chrome_WidgetWin_1" || !owner.matches(foreground)) {
		return point{}, false
	}
	if class == pointerClass || class == "Shell_TrayWnd" || class == "Progman" || class == "WorkerW" ||
		foreground == findDesktopWindow(desktopWindowClass, windows.StringToUTF16Ptr(appName)) {
		return point{}, false
	}
	var r windows.Rect
	if ok, _, _ := windowRect.Call(foreground, uintptr(unsafe.Pointer(&r))); ok == 0 || r.Right-r.Left < 48 || r.Bottom-r.Top < 40 {
		return point{}, false
	}
	if mode == pointerChrome {
		// Point into the browser toolbar, including in a restored or second-monitor window.
		return point{r.Left + (r.Right-r.Left)/3, r.Top + min((r.Bottom-r.Top)/4, 64)}, true
	}
	return point{r.Left + min((r.Right-r.Left)/3, 120), r.Top + min((r.Bottom-r.Top)/4, 64)}, true
}

// Paint a mint arrow and a dark label on a color-keyed background.
func paintPointer(hwnd uintptr, width, height int32) {
	var paint [10]uintptr // PAINTSTRUCT, with room for the reserved bytes.
	dc, _, _ := user32.NewProc("BeginPaint").Call(hwnd, uintptr(unsafe.Pointer(&paint[0])))
	defer user32.NewProc("EndPaint").Call(hwnd, uintptr(unsafe.Pointer(&paint[0])))
	g := pointerGDI
	g.NewProc("SetMapMode").Call(dc, 8) // MM_ANISOTROPIC
	g.NewProc("SetWindowExtEx").Call(dc, 76, 36, 0)
	g.NewProc("SetViewportExtEx").Call(dc, uintptr(width), uintptr(height), 0)
	brush, _, _ := g.NewProc("GetStockObject").Call(18) // DC_BRUSH
	pen, _, _ := g.NewProc("GetStockObject").Call(19)   // DC_PEN
	g.NewProc("SelectObject").Call(dc, brush)
	g.NewProc("SelectObject").Call(dc, pen)
	setColor := g.NewProc("SetDCBrushColor")
	setPen := g.NewProc("SetDCPenColor")
	setColor.Call(dc, 0xff00ff)
	bounds := windows.Rect{Right: 76, Bottom: 36}
	user32.NewProc("FillRect").Call(dc, uintptr(unsafe.Pointer(&bounds)), brush)
	setColor.Call(dc, 0x493b0a)
	setPen.Call(dc, 0xb9efd8)
	g.NewProc("RoundRect").Call(dc, 16, 12, 75, 35, 14, 14)
	setColor.Call(dc, 0xadee90)
	setPen.Call(dc, 0x332a0d)
	arrow := [...]point{{1, 1}, {5, 24}, {10, 18}, {16, 26}, {20, 23}, {14, 15}, {22, 14}}
	g.NewProc("Polygon").Call(dc, uintptr(unsafe.Pointer(&arrow[0])), uintptr(len(arrow)))
	font, _, _ := g.NewProc("GetStockObject").Call(17)
	g.NewProc("SelectObject").Call(dc, font)
	g.NewProc("SetBkMode").Call(dc, 1)
	g.NewProc("SetTextColor").Call(dc, 0xffffff)
	label := windows.StringToUTF16Ptr("Jesse")
	rect := windows.Rect{Left: 20, Top: 12, Right: 73, Bottom: 34}
	user32.NewProc("DrawTextW").Call(dc, uintptr(unsafe.Pointer(label)), 5, uintptr(unsafe.Pointer(&rect)), 0x25)
}

func runDesktopPointer(input io.Reader) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	dpi := user32.NewProc("SetThreadDpiAwarenessContext")
	if dpi.Find() == nil {
		dpi.Call(^uintptr(3))
	} // PER_MONITOR_AWARE_V2
	class := windows.StringToUTF16Ptr(pointerClass)
	instance, _, _ := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW").Call(0)
	var mode uintptr
	var until time.Time
	var position point
	var visible, targeted bool
	const baseWidth, baseHeight = 95, 45
	var width, height int32 = baseWidth, baseHeight
	var owner chromeWindowOwner
	hide := func(hwnd uintptr) {
		user32.NewProc("KillTimer").Call(hwnd, 1)
		showWindow.Call(hwnd, 0)
		visible, targeted, mode = false, false, pointerHide
	}
	update := func(hwnd uintptr) {
		now := time.Now()
		if !until.IsZero() && !now.Before(until) {
			hide(hwnd)
			return
		}
		var mouse point
		if ok, _, _ := getCursorPos.Call(uintptr(unsafe.Pointer(&mouse))); ok == 0 {
			return
		}
		dest := point{mouse.X + 10, mouse.Y + 12}
		if mode == pointerLaunch || mode == pointerChrome {
			foreground, _, _ := foregroundWindow.Call()
			if p, ok := launchPoint(mode, foreground, &owner); ok {
				dest = p
				if !targeted && !until.IsZero() {
					until = now.Add(linger(mode))
				}
				targeted = true
			}
		}
		if !visible {
			position = mouse
		}
		if mode == pointerFollow {
			position = dest
		} else {
			position.X += int32(float64(dest.X-position.X) * 0.25)
			position.Y += int32(float64(dest.Y-position.Y) * 0.25)
		}
		r := pointerMonitor(dest)
		if r.Right > r.Left {
			position.X = max(r.Left, min(position.X, r.Right-width))
			position.Y = max(r.Top, min(position.Y, r.Bottom-height))
		}
		setWindowPos.Call(hwnd, ^uintptr(0), uintptr(position.X), uintptr(position.Y), uintptr(width), uintptr(height), 0x0050) // TOPMOST, NOACTIVATE | SHOWWINDOW
		visible = true
	}
	handler := windows.NewCallback(func(hwnd, msg, w, l uintptr) uintptr {
		switch msg {
		case 0x0014:
			return 1 // WM_ERASEBKGND
		case 0x000f:
			paintPointer(hwnd, width, height)
			return 0
		case 0x0084:
			return ^uintptr(0) // HTTRANSPARENT
		case 0x0021:
			return 3 // MA_NOACTIVATE
		case 0x02e0: // WM_DPICHANGED
			n := int32(w & 0xffff)
			width, height = (baseWidth*n+48)/96, (baseHeight*n+48)/96
			user32.NewProc("InvalidateRect").Call(hwnd, 0, 0)
			return 0
		case pointerCommand:
			switch w {
			case pointerHide:
				hide(hwnd)
			case pointerIdle:
				if mode != pointerHide {
					duration := linger(mode)
					if mode != pointerFollow && !targeted {
						duration = 15 * time.Second
					}
					until = time.Now().Add(duration)
				}
			default:
				mode, until, targeted, visible = w, time.Time{}, false, false
				owner = chromeWindowOwner{}
				update(hwnd)
				user32.NewProc("SetTimer").Call(hwnd, 1, 20, 0)
			}
			return 0
		case 0x0113:
			if mode != pointerHide {
				update(hwnd)
			}
			return 0 // WM_TIMER
		case 0x0002:
			user32.NewProc("PostQuitMessage").Call(0)
			return 0
		}
		result, _, _ := user32.NewProc("DefWindowProcW").Call(hwnd, msg, w, l)
		return result
	})
	reg := windowClass{instance: instance, name: uintptr(unsafe.Pointer(class)), procedure: handler}
	reg.size = uint32(unsafe.Sizeof(reg))
	if ok, _, _ := user32.NewProc("RegisterClassExW").Call(uintptr(unsafe.Pointer(&reg))); ok == 0 {
		return
	}
	defer user32.NewProc("UnregisterClassW").Call(uintptr(unsafe.Pointer(class)), instance)
	const styles = 0x08000000 | 0x00080000 | 0x80 | 0x20 | 0x8 // NOACTIVATE, LAYERED, TOOLWINDOW, TRANSPARENT, TOPMOST
	hwnd, _, _ := user32.NewProc("CreateWindowExW").Call(styles, uintptr(unsafe.Pointer(class)), 0, 0x80000000, 0, 0, baseWidth, baseHeight, 0, 0, instance, 0)
	if hwnd == 0 {
		return
	}
	user32.NewProc("SetLayeredWindowAttributes").Call(hwnd, 0xff00ff, 255, 1)
	go func() {
		commands := map[string]uintptr{"follow": pointerFollow, "launch": pointerLaunch, "chrome": pointerChrome, "idle": pointerIdle, "hide": pointerHide}
		scanner := bufio.NewScanner(input)
		for scanner.Scan() {
			if cmd, ok := commands[scanner.Text()]; ok {
				postMessage.Call(hwnd, pointerCommand, cmd, 0)
			}
		}
		postMessage.Call(hwnd, 0x0010, 0, 0) // EOF also closes the window after backend exit.
	}()
	get := user32.NewProc("GetMessageW")
	dispatch := user32.NewProc("DispatchMessageW")
	for {
		var m messageRecord
		addr := uintptr(unsafe.Pointer(&m))
		ret, _, _ := get.Call(addr, 0, 0, 0)
		if int32(ret) <= 0 {
			break
		}
		dispatch.Call(addr)
	}
}
