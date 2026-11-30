//go:build windows

package main

import (
	"bufio"
	"context"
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
	"jesse-ai/desktop/internal/plugins"
	"jesse-ai/desktop/internal/updates"
)

const appName = "Jesse AI"

var errDataInUse = errors.New("Jesse data directory is already in use")
var appVersion = "0.0.0"

var (
	user32              = windows.NewLazySystemDLL("user32.dll")
	messageBox          = user32.NewProc("MessageBoxW")
	findWindow          = user32.NewProc("FindWindowW")
	showWindow          = user32.NewProc("ShowWindow")
	showWindowAsync     = user32.NewProc("ShowWindowAsync")
	setForegroundWindow = user32.NewProc("SetForegroundWindow")
)

func message(text string) {
	body := windows.StringToUTF16Ptr(text)
	title := windows.StringToUTF16Ptr(appName)
	messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x10)
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--desktop-pointer" {
		runDesktopPointer(os.Stdin)
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "--restart-after" {
		if err := restartAfter(os.Args[2]); err != nil {
			message("Jesse AI kon niet opnieuw openen. " + err.Error())
		}
		return
	}
	if len(os.Args) == 4 && os.Args[1] == "--browse" {
		if os.Args[3] == "fill-account" {
			openAccountForm(os.Args[2])
		} else if _, err := browserURL(os.Args[2]); err != nil {
			message("Gebruik een geldig HTTP- of HTTPS-adres.")
		} else {
			self, err := os.Executable()
			if err == nil {
				python := filepath.Join(filepath.Dir(self), "runtime", "python.exe")
				command := exec.Command(python, "-m", "jesse.chrome", os.Args[2])
				command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
				err = command.Run()
			}
			if err != nil {
				message("Jesse kon Google Chrome niet openen. Controleer of Chrome is geïnstalleerd.")
			}
		}
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "--run-plugin" {
		if err := plugins.Command(os.Args[2]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
	runtime.LockOSThread()
	mutex, err := acquireDesktop()
	if err != nil {
		message("Jesse AI kon de werkruimte niet openen. " + err.Error())
		return
	}
	if mutex == 0 {
		return
	}
	defer windows.CloseHandle(mutex)
	defer windows.ReleaseMutex(mutex)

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
	log.Printf("%s %s", appName, appVersion)

	executable, err := os.Executable()
	if err != nil {
		message("De installatiemap van Jesse AI kon niet worden gevonden.")
		return
	}
	url, stop, err := startBackend(filepath.Dir(executable), file)
	if err != nil {
		log.Print(err)
		if errors.Is(err, errDataInUse) {
			message("Een andere Jesse-sessie gebruikt je gegevens. Sluit die sessie of start Windows opnieuw op. Open daarna Jesse AI.")
		} else {
			message("Jesse AI kon de lokale werkruimte niet starten.\n\n" + err.Error() + "\n\nLogboek: " + file.Name())
		}
		return
	}
	ctx, cancel := context.WithCancel(context.Background())
	ready := make(chan updates.Installer, 1)
	checker := updates.New(appVersion, filepath.Join(root, "updates"))
	go checker.Watch(ctx, ready, func(err error) { log.Print("Updatecontrole: ", err) })
	var restartRequested bool
	var restartUpdate *updates.Installer
	for {
		view := webview.NewWithOptions(webview.WebViewOptions{
			DataPath: filepath.Join(root, "webview"), AutoFocus: true,
			WindowOptions: webview.WindowOptions{Title: appName, Width: 1220, Height: 800, Center: true, IconId: 1},
		})
		if view == nil {
			message("Jesse AI kon het venster niet openen. Installeer Microsoft Edge WebView2 Runtime via de website van Microsoft.")
			break
		}
		view.SetSize(680, 480, webview.HintMin)
		windowCtx, closeWindow := context.WithCancel(ctx)
		configureWindowChrome(view, url, restartAction(windowCtx, view, checker, func(update *updates.Installer) {
			restartRequested, restartUpdate = true, update
		}))
		view.Navigate(url)
		view.Run()
		closeWindow()
		view.Destroy()
		if restartRequested || !keepBackground(url) || !waitInTray() {
			break
		}
	}
	cancel()
	stop()
	if restartRequested {
		var err error
		if restartUpdate != nil {
			err = installUpdate(*restartUpdate, true)
		} else {
			err = launchDetached(executable, "--restart-after", strconv.Itoa(os.Getpid()))
		}
		if err != nil {
			log.Print("Herstarten: ", err)
			message("Jesse AI kon niet opnieuw starten. " + err.Error())
		}
		return
	}
	select {
	case update := <-ready:
		if err := installUpdate(update, false); err != nil {
			log.Print("Update-installatie: ", err)
		}
	default:
	}
}

func installUpdate(update updates.Installer, reopen bool) error {
	if err := update.Verify(); err != nil {
		return err
	}
	args := []string{"/S", "/JESSEUPDATE=" + strconv.Itoa(os.Getpid())}
	if reopen {
		args = append(args, "/JESSERESTART=1")
	}
	return launchDetached(update.Path, args...)
}

func launchDetached(path string, args ...string) error {
	cmd := exec.Command(path, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

func startBackend(folder string, logFile *os.File) (string, func(), error) {
	job, err := createBackendJob()
	if err != nil {
		fmt.Fprintln(logFile, "Windows-procesgroep niet beschikbaar:", err)
	}
	closeJob := func() {
		if job != 0 {
			windows.CloseHandle(job)
			job = 0
		}
	}
	cmd := exec.Command(filepath.Join(folder, "runtime", "python.exe"),
		"-m", "jesse", "--no-open", "--port", "8766", "--desktop", "--parent-stdin",
		"--local-runtime", filepath.Join(folder, "llama", "llama-server.exe"))
	cmd.Dir, cmd.Stderr = folder, logFile
	cmd.Env = append(os.Environ(), "JESSE_DESKTOP_EXECUTABLE="+filepath.Join(folder, "JesseAI.exe"))
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	stdin, err := cmd.StdinPipe()
	if err != nil {
		closeJob()
		return "", nil, err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		stdin.Close()
		closeJob()
		return "", nil, fmt.Errorf("Kan het Python-opstartkanaal niet openen: %w", err)
	}
	if err := cmd.Start(); err != nil {
		stdin.Close()
		closeJob()
		return "", nil, fmt.Errorf("Kan de meegeleverde Python-runtime niet starten: %w", err)
	}

	stop := func() {
		stdin.Close()
		done := make(chan struct{})
		go func() {
			_ = cmd.Wait()
			close(done)
		}()
		select {
		case <-done:
		case <-time.After(4 * time.Second):
			_ = cmd.Process.Kill()
			<-done
		}
		closeJob()
	}
	if job != 0 {
		if err := assignBackendJob(job, cmd.Process.Pid); err != nil {
			fmt.Fprintln(logFile, "Python kon niet aan de Windows-procesgroep worden toegevoegd:", err)
			closeJob()
		}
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
			if number, err := strconv.Atoi(port); err == nil && number > 0 && number <= 65535 {
				return line, stop, nil
			}
		}
		if line == "" {
			stdin.Close()
			err := cmd.Wait()
			closeJob()
			var exit *exec.ExitError
			if errors.As(err, &exit) && exit.ExitCode() == 73 {
				return "", nil, errDataInUse
			}
			if err != nil {
				return "", nil, fmt.Errorf("Python stopte tijdens het opstarten: %w", err)
			}
			return "", nil, errors.New("Python stopte voordat Jesse klaar was")
		}
		stop()
		return "", nil, errors.New("Python gaf een ongeldig lokaal adres terug")
	case <-time.After(30 * time.Second):
		stop()
		return "", nil, errors.New("De lokale backend reageerde niet binnen 30 seconden")
	}
}

func createBackendJob() (windows.Handle, error) {
	job, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return 0, err
	}
	jobLimits := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	jobLimits.BasicLimitInformation.LimitFlags = (windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | windows.JOB_OBJECT_LIMIT_BREAKAWAY_OK)
	if _, err := windows.SetInformationJobObject(job, windows.JobObjectExtendedLimitInformation,
		uintptr(unsafe.Pointer(&jobLimits)), uint32(unsafe.Sizeof(jobLimits))); err != nil {
		windows.CloseHandle(job)
		return 0, err
	}
	return job, nil
}

func assignBackendJob(job windows.Handle, pid int) error {
	process, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE,
		false, uint32(pid))
	if err != nil {
		return err
	}
	defer windows.CloseHandle(process)
	return windows.AssignProcessToJobObject(job, process)
}
