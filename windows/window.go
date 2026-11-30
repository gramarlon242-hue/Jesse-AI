//go:build windows

package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"unsafe"

	webview "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
)

var (
	getWindowLong  = user32.NewProc("GetWindowLongW")
	setWindowLong  = user32.NewProc("SetWindowLongW")
	setWindowPos   = user32.NewProc("SetWindowPos")
	postMessage    = user32.NewProc("PostMessageW")
	releaseCapture = user32.NewProc("ReleaseCapture")
	getCursorPos   = user32.NewProc("GetCursorPos")
	isZoomed       = user32.NewProc("IsZoomed")
)

var (
	controlsDLL = windows.NewLazySystemDLL("comctl32.dll")
	setSubclass = controlsDLL.NewProc("SetWindowSubclass")
	defSubclass = controlsDLL.NewProc("DefSubclassProc")
	frameProc   = windows.NewCallback(frameMessage)
)

// Keep the native resize frame on the sides. Give WebView the top strip
// that a restored WS_THICKFRAME window otherwise paints above its client.
func frameMessage(hwnd, msg, wparam, lparam, id, data uintptr) uintptr {
	if msg == 0x0083 && lparam != 0 { // WM_NCCALCSIZE, RECT is first for both forms
		rect := (*windows.Rect)(unsafe.Pointer(lparam))
		top := rect.Top
		result, _, _ := defSubclass.Call(hwnd, msg, wparam, lparam)
		zoomed, _, _ := isZoomed.Call(hwnd)
		if zoomed == 0 {
			rect.Top = top
		}
		return result
	}
	result, _, _ := defSubclass.Call(hwnd, msg, wparam, lparam)
	return result
}

func removeNativeCaption(hwnd uintptr) bool {
	// Keep the resize frame and system menu, while letting Jesse draw the title bar.
	const styleIndex = ^uintptr(15) // GWL_STYLE = -16
	const caption = 0x00C00000
	style, _, _ := getWindowLong.Call(hwnd, styleIndex)
	if style == 0 {
		return false
	}
	previous, _, _ := setWindowLong.Call(hwnd, styleIndex, style&^caption)
	if previous == 0 {
		return false
	}
	setSubclass.Call(hwnd, frameProc, 1, 0)
	const frameChanged = 0x0027 // SWP_FRAMECHANGED | NOSIZE | NOMOVE | NOZORDER
	setWindowPos.Call(hwnd, 0, 0, 0, 0, 0, frameChanged)
	// Windows 11 can also suppress the system's one-pixel border. Older systems ignore it.
	border := uint32(0xFFFFFFFE)
	dwm := windows.NewLazySystemDLL("dwmapi.dll").NewProc("DwmSetWindowAttribute")
	if dwm.Find() == nil {
		dwm.Call(hwnd, 34, uintptr(unsafe.Pointer(&border)), unsafe.Sizeof(border))
	}
	return true
}

func windowAction(hwnd uintptr, action string) (bool, error) {
	switch action {
	case "minimize":
		showWindow.Call(hwnd, 6) // SW_MINIMIZE
	case "toggle-maximize":
		zoomed, _, _ := isZoomed.Call(hwnd)
		if zoomed == 0 {
			showWindow.Call(hwnd, 3) // SW_MAXIMIZE
		} else {
			showWindow.Call(hwnd, 9) // SW_RESTORE
		}
	case "close":
		postMessage.Call(hwnd, 0x0010, 0, 0) // WM_CLOSE
	case "drag", "resize-top":
		var cursor point
		ok, _, _ := getCursorPos.Call(uintptr(unsafe.Pointer(&cursor)))
		if ok == 0 {
			return false, errors.New("Windows geeft geen aanwijzerpositie terug")
		}
		releaseCapture.Call()
		position := uintptr(uint16(cursor.X)) | uintptr(uint16(cursor.Y))<<16
		hit := uintptr(2) // HTCAPTION
		if action == "resize-top" {
			hit = 12 // HTTOP
		}
		postMessage.Call(hwnd, 0x00A1, hit, position)
	case "state":
	default:
		return false, errors.New("onbekende vensteractie")
	}
	zoomed, _, _ := isZoomed.Call(hwnd)
	return zoomed != 0, nil
}

func configureWindowChrome(view webview.WebView, origin string, restart func(bool), ready func()) {
	hwnd := uintptr(view.Window())
	var secret [16]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return
	}
	key := hex.EncodeToString(secret[:])
	if err := view.Bind("jesseNativeAction", func(action, supplied string) (bool, error) {
		if supplied != key {
			return false, errors.New("ongeldige vensteractie")
		}
		if action == "ready" {
			ready()
			return false, nil
		}
		if action == "restart" || action == "restart-local" {
			restart(action == "restart-local")
			return false, nil
		}
		return windowAction(hwnd, action)
	}); err != nil || !removeNativeCaption(hwnd) {
		return
	}
	address, _ := json.Marshal(origin)
	view.Init(`(() => {
		if (location.origin !== ` + string(address) + `) return;
		window.jesseWindowControl = action => window.jesseNativeAction(action, "` + key + `");
	})();`)
}
