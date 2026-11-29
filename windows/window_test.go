//go:build windows

package main

import (
	"runtime"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

func TestNativeWindowControls(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	class := windows.StringToUTF16Ptr("STATIC")
	title := windows.StringToUTF16Ptr("Jesse window controls test")
	hwnd, _, err := user32.NewProc("CreateWindowExW").Call(0, uintptr(unsafe.Pointer(class)),
		uintptr(unsafe.Pointer(title)), 0x00CF0000, 50, 50, 750, 500, 0, 0, 0, 0)
	if hwnd == 0 {
		t.Fatalf("create test window: %v", err)
	}
	defer user32.NewProc("DestroyWindow").Call(hwnd)
	if !removeNativeCaption(hwnd) {
		t.Fatal("could not remove Windows caption")
	}
	style, _, _ := getWindowLong.Call(hwnd, ^uintptr(15))
	if style&0x00C00000 != 0 || style&0x00040000 == 0 {
		t.Fatalf("unexpected title and resize styles: 0x%X", style)
	}
	var outer windows.Rect
	var origin point
	user32.NewProc("GetWindowRect").Call(hwnd, uintptr(unsafe.Pointer(&outer)))
	user32.NewProc("ClientToScreen").Call(hwnd, uintptr(unsafe.Pointer(&origin)))
	if origin.Y != outer.Top {
		t.Fatalf("unused top frame: %d px", origin.Y-outer.Top)
	}
	showWindow.Call(hwnd, 5)
	if maximized, err := windowAction(hwnd, "toggle-maximize"); err != nil || !maximized {
		t.Fatalf("maximize: %t, %v", maximized, err)
	}
	if maximized, err := windowAction(hwnd, "toggle-maximize"); err != nil || maximized {
		t.Fatalf("restore: %t, %v", maximized, err)
	}
	if _, err := windowAction(hwnd, "minimize"); err != nil {
		t.Fatal(err)
	}
	if iconic, _, _ := user32.NewProc("IsIconic").Call(hwnd); iconic == 0 {
		t.Fatal("window was not minimized")
	}
	if _, err := windowAction(hwnd, "close"); err != nil {
		t.Fatal(err)
	}
}
