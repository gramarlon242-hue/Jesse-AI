//go:build windows

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"unsafe"

	"github.com/jchv/go-webview2/pkg/edge"
	"golang.org/x/sys/windows"
)

// A separate Edge profile and process isolate web pages from Jesse's privileged UI.
func openBrowser(address, account string) {
	initial, err := browserURL(address)
	if err != nil {
		message("Gebruik een geldig HTTP- of HTTPS-adres.")
		return
	}
	runtime.LockOSThread()
	local, err := os.UserCacheDir()
	if err != nil {
		return
	}
	host := edge.NewChromium()
	isAccount := account == "account" || account == "fill-account"
	host.DataPath = filepath.Join(local, "JesseAI", "browser-profile")
	if isAccount {
		origin := sha256.Sum256([]byte(strings.ToLower(initial.Host)))
		host.DataPath = filepath.Join(local, "JesseAI", "account-browser", hex.EncodeToString(origin[:12]))
	}
	host.SetGlobalPermission(edge.CoreWebView2PermissionStateDeny)
	kernel := windows.NewLazySystemDLL("kernel32.dll")
	instance, _, _ := kernel.NewProc("GetModuleHandleW").Call(0)
	name := windows.StringToUTF16Ptr("JesseAI.Browser")
	title := windows.StringToUTF16Ptr("Jesse AI · Browser · " + initial.Host)
	ready := false
	window := uintptr(0)
	procedure := windows.NewCallback(func(hwnd, msg, wparam, lparam uintptr) uintptr {
		switch msg {
		case 0x0005: // WM_SIZE
			if ready {
				host.Resize()
			}
			return 0
		case 0x0002: // WM_DESTROY
			user32.NewProc("PostQuitMessage").Call(0)
			return 0
		}
		value, _, _ := user32.NewProc("DefWindowProcW").Call(hwnd, msg, wparam, lparam)
		return value
	})
	reg := windowClass{procedure: procedure, instance: instance, name: uintptr(unsafe.Pointer(name))}
	reg.size = uint32(unsafe.Sizeof(reg))
	user32.NewProc("RegisterClassExW").Call(uintptr(unsafe.Pointer(&reg)))
	defer user32.NewProc("UnregisterClassW").Call(uintptr(unsafe.Pointer(name)), instance)
	window, _, _ = user32.NewProc("CreateWindowExW").Call(0, uintptr(unsafe.Pointer(name)),
		uintptr(unsafe.Pointer(title)), 0x00CF0000, 150, 120, 1100, 760, 0, 0, instance, 0)
	if window == 0 || !host.Embed(window) {
		message("De interactieve Jesse-browser vereist WebView2.")
		return
	}
	defer user32.NewProc("DestroyWindow").Call(window)
	ready = true
	host.Resize()
	reject := func(args *edge.ICoreWebView2WebResourceRequestedEventArgs) {
		response, err := host.Environment().CreateWebResourceResponse(
			[]byte("Dit adres valt buiten de Jesse-browsersessie."), 403, "Forbidden", "Content-Type: text/plain; charset=utf-8")
		if err == nil {
			_ = args.PutResponse(response)
		}
	}
	host.WebResourceRequestedCallback = func(request *edge.ICoreWebView2WebResourceRequest, args *edge.ICoreWebView2WebResourceRequestedEventArgs) {
		raw, err := request.GetUri()
		if strings.HasPrefix(raw, "blob:") || strings.HasPrefix(raw, "data:") {
			return
		}
		uri, parseErr := browserURL(raw)
		if err != nil || parseErr != nil {
			reject(args)
			return
		}
		if isAccount && (uri.Scheme != "https" || !strings.EqualFold(uri.Host, initial.Host)) {
			reject(args)
		}
	}
	if account == "fill-account" && initial.Scheme == "https" {
		host.NavigationCompletedCallback = accountFill(host, initial.Scheme+"://"+initial.Host)
	}
	host.AddWebResourceRequestedFilter("*", edge.COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL)
	host.Navigate(initial.String())
	showWindow.Call(window, 5)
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
}

func accountFill(host *edge.Chromium, origin string) func(*edge.ICoreWebView2, *edge.ICoreWebView2NavigationCompletedEventArgs) {
	var credentials struct{ Username, Password string }
	raw, err := io.ReadAll(io.LimitReader(os.Stdin, 12001))
	if err != nil || len(raw) > 12000 || json.Unmarshal(raw, &credentials) != nil || credentials.Password == "" {
		return nil
	}
	clear(raw)
	data, _ := json.Marshal([]string{origin, credentials.Username, credentials.Password})
	return func(_ *edge.ICoreWebView2, _ *edge.ICoreWebView2NavigationCompletedEventArgs) {
		host.NavigationCompletedCallback = nil
		host.Eval(`((args) => {
		  if (location.origin.toLowerCase() !== new URL(args[0]).origin.toLowerCase()) return;
		  const visible = e => !!(e.offsetWidth || e.offsetHeight) && !e.disabled && !e.readOnly;
		  const password = [...document.querySelectorAll('input[type="password"]')].find(visible);
		  if (!password) return;
		  const parent = password.form || document;
		  const user = [...parent.querySelectorAll('input[autocomplete="username"],input[type="email"],input[name="username"],input[name="login"]')].find(visible);
		  const set = (element, value) => {
		    if (!element) return;
		    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(element, value);
		    element.dispatchEvent(new Event('input', {bubbles: true}));
		    element.dispatchEvent(new Event('change', {bubbles: true}));
		  };
		  set(user, args[1]);
		  set(password, args[2]);
		})(` + string(data) + `);`)
		clear(data)
	}
}

func browserURL(value string) (*url.URL, error) {
	u, err := url.ParseRequestURI(value)
	if err == nil {
		host := strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
		port := u.Port()
		ip := net.ParseIP(host)
		blocked := host == "" || host == "localhost" || strings.HasSuffix(host, ".localhost") ||
			strings.HasSuffix(host, ".local") || (!strings.Contains(host, ".") && ip == nil) ||
			(ip != nil && (!ip.IsGlobalUnicast() || ip.IsPrivate()))
		if !blocked && len(value) <= 4096 && (u.Scheme == "http" || u.Scheme == "https") &&
			u.User == nil && (port == "" || port == "443" || port == "80") {
			return u, nil
		}
	}
	return nil, &url.Error{Op: "navigate", URL: "restricted", Err: os.ErrPermission}
}
