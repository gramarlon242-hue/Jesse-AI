//go:build windows

package main

import (
	"bufio"
	"errors"
	"fmt"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"

	webview "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
)

const appName = "Jesse AI"

var (
	user32              = windows.NewLazySystemDLL("user32.dll")
	messageBox          = user32.NewProc("MessageBoxW")
	findWindow          = user32.NewProc("FindWindowW")
	showWindow          = user32.NewProc("ShowWindow")
	setForegroundWindow = user32.NewProc("SetForegroundWindow")
)

func message(text string) {
	body := windows.StringToUTF16Ptr(text)
	title := windows.StringToUTF16Ptr(appName)
	messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x10)
}

func main() {
	runtime.LockOSThread()
	mutexName := windows.StringToUTF16Ptr("Local\\JesseAI.Desktop")
	mutex, err := windows.CreateMutex(nil, false, mutexName)
	if mutex != 0 {
		defer windows.CloseHandle(mutex)
	}
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		title := windows.StringToUTF16Ptr(appName)
		window, _, _ := findWindow.Call(0, uintptr(unsafe.Pointer(title)))
		if window != 0 {
			showWindow.Call(window, 9)
			setForegroundWindow.Call(window)
		} else {
			message("Jesse AI is al aan het opstarten.")
		}
		return
	}
	if err != nil {
		message("Jesse AI kon niet starten.")
		return
	}

	local, err := os.UserCacheDir()
	if err != nil {
		message("Windows gaf geen toegang tot de lokale gegevensmap.")
		return
	}
	root := filepath.Join(local, "JesseAI")
	if err := os.MkdirAll(root, 0700); err != nil {
		message("De lokale Jesse AI-map kon niet worden gemaakt.")
		return
	}
	file, err := os.OpenFile(filepath.Join(root, "desktop.log"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		message("Het lokale Jesse AI-logboek kon niet worden geopend.")
		return
	}
	defer file.Close()
	log.SetOutput(file)

	icon := webview.WindowOptions{Title: appName, Width: 1220, Height: 800, Center: true}
	view := webview.NewWithOptions(webview.WebViewOptions{
		DataPath: filepath.Join(root, "webview"), AutoFocus: true, WindowOptions: icon,
	})
	if view == nil {
		message("Jesse AI kon het venster niet openen. Installeer Microsoft Edge WebView2 Runtime via de website van Microsoft.")
		return
	}
	defer view.Destroy()
	view.SetSize(680, 480, webview.HintMin)

	executable, err := os.Executable()
	if err != nil {
		message("De installatiemap van Jesse AI kon niet worden gevonden.")
		return
	}
	url, stop, err := startBackend(filepath.Dir(executable), file)
	if err != nil {
		log.Print(err)
		message("Jesse AI kon de lokale werkruimte niet starten. Zie %LOCALAPPDATA%\\JesseAI\\desktop.log.")
		return
	}
	defer stop()
	view.Navigate(url)
	view.Run()
}

func startBackend(folder string, logFile *os.File) (string, func(), error) {
	job, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return "", nil, fmt.Errorf("create job: %w", err)
	}
	jobLimits := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	jobLimits.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if _, err := windows.SetInformationJobObject(job, windows.JobObjectExtendedLimitInformation,
		uintptr(unsafe.Pointer(&jobLimits)), uint32(unsafe.Sizeof(jobLimits))); err != nil {
		windows.CloseHandle(job)
		return "", nil, fmt.Errorf("configure job: %w", err)
	}

	cmd := exec.Command(filepath.Join(folder, "runtime", "python.exe"),
		"-m", "jesse", "--no-open", "--port", "8766", "--desktop")
	cmd.Dir, cmd.Stderr = folder, logFile
	cmd.Stdin = strings.NewReader("")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		windows.CloseHandle(job)
		return "", nil, err
	}
	if err := cmd.Start(); err != nil {
		windows.CloseHandle(job)
		return "", nil, err
	}

	stop := func() {
		windows.CloseHandle(job)
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
	}
	process, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE,
		false, uint32(cmd.Process.Pid))
	if err == nil {
		err = windows.AssignProcessToJobObject(job, process)
		windows.CloseHandle(process)
	}
	if err != nil {
		stop()
		return "", nil, fmt.Errorf("assign backend to job: %w", err)
	}

	lines := make(chan string, 1)
	go func() {
		line, _ := bufio.NewReaderSize(stdout, 256).ReadString('\n')
		lines <- strings.TrimSpace(line)
	}()
	select {
	case line := <-lines:
		address := strings.TrimPrefix(line, "http://")
		host, port, err := net.SplitHostPort(address)
		if err == nil && host == "127.0.0.1" && strings.HasPrefix(line, "http://") {
			if number, err := strconv.Atoi(port); err == nil && number == 8766 {
				return line, stop, nil
			}
		}
	case <-time.After(25 * time.Second):
	}
	stop()
	return "", nil, errors.New("backend did not report a loopback address")
}
