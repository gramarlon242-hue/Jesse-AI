//go:build windows

package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"os"
	"strconv"

	webview "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
	"jesse-ai/desktop/internal/updates"
)

func restartAction(ctx context.Context, view webview.WebView, checker *updates.Checker, start func(*updates.Installer) error) func(bool) {
	// All state changes are made on the window thread.
	var cancelCheck context.CancelFunc
	committed := false
	return func(localOnly bool) {
		if committed {
			return
		}
		if localOnly {
			if cancelCheck != nil {
				cancelCheck()
			}
			return
		}
		if cancelCheck != nil {
			return
		}
		checkCtx, cancel := context.WithCancel(ctx)
		cancelCheck = cancel
		go func() {
			update, err := checker.ForRestart(checkCtx, func(version string) {
				view.Dispatch(func() {
					if checkCtx.Err() == nil {
						label, _ := json.Marshal("Update " + version + " voorbereiden…")
						view.Eval("window.jesseRestartStatus?.(" + string(label) + ")")
					}
				})
			})
			if ctx.Err() != nil {
				cancel()
				return
			}
			if err != nil && checkCtx.Err() == nil {
				log.Printf("Herstart met geïnstalleerde versie na updatefout: %v", err)
			}
			view.Dispatch(func() {
				defer cancel()
				if ctx.Err() != nil {
					return
				}
				if checkCtx.Err() != nil {
					update = nil
				}
				cancelCheck = nil
				if err := start(update); err != nil {
					log.Print("Herstart voorbereiden: ", err)
					message, _ := json.Marshal("Windows kon Jesse niet opnieuw starten. Je werkruimte blijft open.")
					view.Eval("window.jesseRestartError?.(" + string(message) + ")")
					return
				}
				committed = true
				view.Destroy()
			})
		}()
	}
}

func restartAfter(value string) error {
	pid, err := strconv.ParseUint(value, 10, 32)
	if err != nil || pid == 0 || uint64(os.Getpid()) == pid {
		return errors.New("ongeldig procesnummer")
	}
	handle, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	switch {
	case err == nil:
		result, waitErr := windows.WaitForSingleObject(handle, 20000)
		windows.CloseHandle(handle)
		if waitErr != nil {
			return waitErr
		}
		if result != windows.WAIT_OBJECT_0 {
			return errors.New("het vorige venster is nog niet afgesloten")
		}
	case !errors.Is(err, windows.ERROR_INVALID_PARAMETER):
		return err
	}
	path, err := os.Executable()
	if err != nil {
		return err
	}
	return launchDetached(path)
}
