//go:build windows

package main

import (
	"io"
	"os"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

func TestDesktopPointerInWindowsSession(t *testing.T) {
	if os.Getenv("JESSE_TEST_TRAY") == "" {
		t.Skip("Requires an interactive Windows test session.")
	}
	if findDesktopWindow(pointerClass, nil) != 0 {
		t.Skip("An existing Jesse pointer is active.")
	}
	input, commands := io.Pipe()
	ended := make(chan struct{})
	go func() { defer close(ended); defer input.Close(); runDesktopPointer(input) }()
	defer func() {
		commands.Close()
		select {
		case <-ended:
		case <-time.After(5 * time.Second):
			t.Error("pointer did not exit on EOF")
		}
	}()
	// Wait for the message window before writing into the unbuffered pipe.
	wait := func(condition func() bool) {
		t.Helper()
		deadline := time.Now().Add(5 * time.Second)
		for !condition() {
			if time.Now().After(deadline) {
				t.Fatal("pointer state timed out")
			}
			time.Sleep(20 * time.Millisecond)
		}
	}
	var hwnd uintptr
	wait(func() bool { hwnd = findDesktopWindow(pointerClass, nil); return hwnd != 0 })
	visible := func() bool { value, _, _ := user32.NewProc("IsWindowVisible").Call(hwnd); return value != 0 }
	foreground, _, _ := foregroundWindow.Call()
	var owner chromeWindowOwner
	if owner.matches(hwnd) {
		t.Fatal("Jesse's own window was identified as Google Chrome")
	}
	if _, activeChrome := launchPoint(pointerChrome, foreground, &owner); !activeChrome {
		io.WriteString(commands, "chrome\nidle\n")
		wait(visible)
		time.Sleep(4500 * time.Millisecond)
		if !visible() {
			t.Fatal("cursor disappeared before a slow browser could open")
		}
		io.WriteString(commands, "hide\n")
		wait(func() bool { return !visible() })
	}
	io.WriteString(commands, "follow\n")
	wait(visible)
	var rect windows.Rect
	windowRect.Call(hwnd, uintptr(unsafe.Pointer(&rect)))
	if rect.Right <= rect.Left || rect.Bottom <= rect.Top {
		t.Fatal("pointer has no drawable area")
	}
	style, _, _ := getWindowLong.Call(hwnd, ^uintptr(19)) // GWL_EXSTYLE
	const transparentTopmost = 0x08000000 | 0x80000 | 0x20 | 0x8
	if style&transparentTopmost != transparentTopmost {
		t.Fatalf("unexpected overlay style %x", style)
	}
	if current, _, _ := foregroundWindow.Call(); current != foreground {
		t.Fatal("pointer took foreground focus")
	}
	io.WriteString(commands, "idle\n")
	wait(func() bool { return !visible() })
}
