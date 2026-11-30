//go:build windows

package main

import (
	"context"
	"log"
	"time"
	"unsafe"

	webview "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
)

// Keep a native loading message above WebView until the chat has acknowledged
// successful initialization. It also works when the HTML or scripts fail to load.
func watchStartup(ctx context.Context, view webview.WebView, url string) func() {
	hwnd := uintptr(view.Window())
	label, _, _ := user32.NewProc("CreateWindowExW").Call(0,
		uintptr(unsafe.Pointer(windows.StringToUTF16Ptr("STATIC"))),
		uintptr(unsafe.Pointer(windows.StringToUTF16Ptr("Jesse wordt geopend…"))),
		0x50000201, 0, 0, 1220, 800, hwnd, 0, 0, 0) // CHILD | VISIBLE | CENTER | CENTERIMAGE
	done := false
	finished := make(chan struct{})
	recovering := false
	started := time.Now()
	attempts := 0
	go func() {
		ticker := time.NewTicker(250 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-finished:
				return
			case <-ticker.C:
				view.Dispatch(func() {
					if ctx.Err() != nil || done || recovering {
						return
					}
					var rect windows.Rect
					user32.NewProc("GetClientRect").Call(hwnd, uintptr(unsafe.Pointer(&rect)))
					setWindowPos.Call(label, 0, 0, 0, uintptr(rect.Right), uintptr(rect.Bottom), 0x40)
					// Evaluating after navigation also avoids depending on ordering of WebView's
					// asynchronous document-created scripts and the first Navigate call.
					view.Eval(`if (window.jesseUIReady && window.jesseWindowControl) window.jesseWindowControl("ready").catch(() => {});`)
					if time.Since(started) < 8*time.Second {
						return
					}
					attempts++
					started = time.Now()
					if attempts <= 2 {
						log.Printf("Chat niet geladen, navigatie opnieuw proberen (%d)", attempts)
						view.Navigate(url)
						return
					}
					// A native dialog stays usable even when the renderer cannot draw at all.
					recovering = true
					answer, _, _ := messageBox.Call(hwnd,
						uintptr(unsafe.Pointer(windows.StringToUTF16Ptr("Het chatvenster kon niet laden. Wil je het opnieuw proberen? Je gesprekken zijn opgeslagen.\n\nMeer informatie staat in %LOCALAPPDATA%\\JesseAI\\desktop.log."))),
						uintptr(unsafe.Pointer(windows.StringToUTF16Ptr(appName))), 0x15) // RETRYCANCEL | ICONERROR
					if answer == 4 {
						attempts = 0
						started = time.Now()
						view.Navigate(url)
					} else {
						view.Destroy()
					}
					recovering = false
				})
			}
		}
	}()
	return func() {
		if !done {
			done = true
			close(finished)
			user32.NewProc("DestroyWindow").Call(label)
			log.Print("Chatvenster geladen")
		}
	}
}
