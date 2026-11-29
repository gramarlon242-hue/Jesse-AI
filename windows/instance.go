//go:build windows

package main

import (
	"errors"
	"fmt"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

const desktopMutex = "Local\\JesseAI.Desktop"
const desktopWindowClass = "webview"
const trayWindowClass = "JesseAI.SchedulerTray"

// acquireDesktop runs on the desktop OS thread, which owns the mutex until
// the backend has stopped. A zero handle means the existing window was notified.
func acquireDesktop() (windows.Handle, error) {
	name := windows.StringToUTF16Ptr(desktopMutex)
	mutex, err := windows.CreateMutexEx(nil, name, windows.CREATE_MUTEX_INITIAL_OWNER,
		windows.SYNCHRONIZE|windows.MUTEX_MODIFY_STATE)
	if mutex == 0 {
		return 0, fmt.Errorf("Windows kon de sessievergrendeling niet openen: %w", err)
	}
	if !errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		return mutex, nil
	}

	deadline := time.Now().Add(45 * time.Second)
	for {
		result, err := windows.WaitForSingleObject(mutex, 100)
		if err != nil {
			windows.CloseHandle(mutex)
			return 0, err
		}
		switch result {
		case windows.WAIT_OBJECT_0, windows.WAIT_ABANDONED:
			return mutex, nil
		case uint32(windows.WAIT_TIMEOUT):
			if reopenDesktop() {
				windows.CloseHandle(mutex)
				return 0, nil
			}
		}
		if time.Now().After(deadline) {
			windows.CloseHandle(mutex)
			return 0, errors.New("de vorige Jesse-sessie of installatie reageert nog niet")
		}
	}
}

func reopenDesktop() bool {
	title := windows.StringToUTF16Ptr(appName)
	if window := findDesktopWindow(desktopWindowClass, title); window != 0 {
		shown, _, _ := showWindowAsync.Call(window, 9) // SW_RESTORE
		if shown != 0 {
			setForegroundWindow.Call(window)
			return true
		}
	}
	if window := findDesktopWindow(trayWindowClass, nil); window != 0 {
		sent, _, _ := postMessage.Call(window, trayShow, 0, 0)
		return sent != 0
	}
	return false
}

func findDesktopWindow(class string, title *uint16) uintptr {
	className := windows.StringToUTF16Ptr(class)
	window, _, _ := findWindow.Call(uintptr(unsafe.Pointer(className)), uintptr(unsafe.Pointer(title)))
	return window
}
