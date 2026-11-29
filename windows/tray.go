//go:build windows

package main

import (
	"io"
	"net/http"
	"strings"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

const trayNotify = 0x8001
const trayShow = 0x8002

type point struct{ X, Y int32 }

type messageRecord struct {
	window, message, wParam, lParam uintptr
	time                            uint32
	position                        point
	private                         uint32
}

type windowClass struct {
	size, style                  uint32
	procedure                    uintptr
	extra, windowExtra           int32
	instance, icon, cursor       uintptr
	background, menu, name, mini uintptr
}

type notifyIcon struct {
	size                uint32
	window              uintptr
	id, flags, callback uint32
	icon                uintptr
	tip                 [128]uint16
	state, stateMask    uint32
	info                [256]uint16
	version             uint32
	title               [64]uint16
	infoFlags           uint32
	guid                windows.GUID
	balloon             uintptr
}

func keepBackground(address string) bool {
	client := &http.Client{Timeout: 2 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}}
	response, err := client.Get(address)
	if err != nil {
		return false
	}
	defer response.Body.Close()
	body, err := io.ReadAll(io.LimitReader(response.Body, 65536))
	return err == nil && strings.Contains(string(body), `name="jesse-background" content="enabled"`)
}

func waitInTray(reopen windows.Handle) bool {
	shell := windows.NewLazySystemDLL("shell32.dll")
	kernel := windows.NewLazySystemDLL("kernel32.dll")
	notify := shell.NewProc("Shell_NotifyIconW")
	instance, _, _ := kernel.NewProc("GetModuleHandleW").Call(0)
	class := windows.StringToUTF16Ptr("JesseAI.SchedulerTray")
	reopenView := false
	var window uintptr
	destroy := user32.NewProc("DestroyWindow")
	finish := func(open bool) {
		reopenView = open
		destroy.Call(window)
	}
	handler := windows.NewCallback(func(hwnd, msg, wparam, lparam uintptr) uintptr {
		switch msg {
		case trayShow:
			finish(true)
			return 0
		case trayNotify:
			if lparam == 0x0203 {
				finish(true)
			}
			if lparam == 0x0205 {
				popup, _, _ := user32.NewProc("CreatePopupMenu").Call()
				if popup == 0 {
					return 0
				}
				defer user32.NewProc("DestroyMenu").Call(popup)
				appendMenu := user32.NewProc("AppendMenuW")
				open := windows.StringToUTF16Ptr("Jesse AI openen")
				exit := windows.StringToUTF16Ptr("Jesse AI afsluiten")
				appendMenu.Call(popup, 0, 1, uintptr(unsafe.Pointer(open)))
				appendMenu.Call(popup, 0, 2, uintptr(unsafe.Pointer(exit)))
				var position point
				user32.NewProc("GetCursorPos").Call(uintptr(unsafe.Pointer(&position)))
				setForegroundWindow.Call(window)
				command, _, _ := user32.NewProc("TrackPopupMenu").Call(popup, 0x0102,
					uintptr(position.X), uintptr(position.Y), 0, window, 0)
				if command == 1 || command == 2 {
					finish(command == 1)
				}
			}
			return 0
		case 0x0002:
			user32.NewProc("PostQuitMessage").Call(0)
			return 0
		}
		result, _, _ := user32.NewProc("DefWindowProcW").Call(hwnd, msg, wparam, lparam)
		return result
	})
	reg := windowClass{procedure: handler, instance: instance, name: uintptr(unsafe.Pointer(class))}
	reg.size = uint32(unsafe.Sizeof(reg))
	user32.NewProc("RegisterClassExW").Call(uintptr(unsafe.Pointer(&reg)))
	defer user32.NewProc("UnregisterClassW").Call(uintptr(unsafe.Pointer(class)), instance)
	window, _, _ = user32.NewProc("CreateWindowExW").Call(0, uintptr(unsafe.Pointer(class)),
		uintptr(unsafe.Pointer(class)), 0, 0, 0, 0, 0, 0, 0, instance, 0)
	if window == 0 {
		return false
	}
	icon, _, _ := user32.NewProc("LoadIconW").Call(instance, 1)
	if icon == 0 {
		icon, _, _ = user32.NewProc("LoadIconW").Call(0, 32512)
	}
	data := notifyIcon{window: window, id: 1, flags: 7, callback: trayNotify, icon: icon}
	data.size = uint32(unsafe.Sizeof(data))
	copy(data.tip[:], windows.StringToUTF16("Jesse AI · lokale taken"))
	ok, _, _ := notify.Call(0, uintptr(unsafe.Pointer(&data)))
	if ok == 0 {
		destroy.Call(window)
		drainQuit()
		return false
	}
	defer notify.Call(2, uintptr(unsafe.Pointer(&data)))

	done, err := windows.CreateEvent(nil, 1, 0, nil)
	if err != nil {
		destroy.Call(window)
		drainQuit()
		return false
	}
	signaled := make(chan struct{})
	go func() {
		defer close(signaled)
		wait, _ := windows.WaitForMultipleObjects([]windows.Handle{done, reopen}, false, windows.INFINITE)
		if wait == 1 {
			user32.NewProc("PostMessageW").Call(window, trayShow, 0, 0)
		}
	}()
	defer func() {
		windows.SetEvent(done)
		<-signaled
		windows.CloseHandle(done)
	}()
	get := user32.NewProc("GetMessageW")
	translate := user32.NewProc("TranslateMessage")
	dispatch := user32.NewProc("DispatchMessageW")
	for {
		var msg messageRecord
		address := uintptr(unsafe.Pointer(&msg))
		value, _, _ := get.Call(address, 0, 0, 0)
		if int32(value) <= 0 {
			break
		}
		translate.Call(address)
		dispatch.Call(address)
	}
	return reopenView
}

func drainQuit() {
	var msg messageRecord
	user32.NewProc("PeekMessageW").Call(uintptr(unsafe.Pointer(&msg)), 0, 0x0012, 0x0012, 1)
}
