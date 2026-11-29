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

func restartAction(ctx context.Context, view webview.WebView, checker *updates.Checker, selected func(*updates.Installer)) func() {
	busy := false
	return func() {
		if busy {
			return
		}
		busy = true
		go func() {
			installer, err := checker.CheckFresh(ctx)
			if ctx.Err() != nil {
				return
			}
			view.Dispatch(func() {
				if ctx.Err() != nil {
					return
				}
				if err != nil {
					log.Print("Handmatige updatecontrole: ", err)
					busy = false
					status, _ := json.Marshal("Updatecontrole mislukt. Probeer opnieuw zodra de verbinding beschikbaar is.")
					view.Eval("window.jesseRestartError?.(" + string(status) + ")")
					return
				}
				selected(installer)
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
