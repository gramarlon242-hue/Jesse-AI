//go:build windows

package main

import (
	"encoding/json"
	"errors"
	"image/png"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/windows"
)

func TestPackagedBackend(t *testing.T) {
	app := os.Getenv("JESSE_TEST_WINDOWS_APP")
	if app == "" {
		t.Skip("Set JESSE_TEST_WINDOWS_APP to the installed program directory.")
	}
	t.Setenv("LOCALAPPDATA", t.TempDir())
	model := os.Getenv("JESSE_TEST_LOCAL_MODEL")
	if model != "" {
		cache := filepath.Join(os.Getenv("LOCALAPPDATA"), "JesseAI", "data", "models")
		if err := os.MkdirAll(cache, 0700); err != nil {
			t.Fatal(err)
		}
		input, err := os.Open(model)
		if err != nil {
			t.Fatal(err)
		}
		defer input.Close()
		output, err := os.Create(filepath.Join(cache, "qwen2.5-0.5b-instruct-q4_k_m.gguf"))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := io.Copy(output, input); err != nil {
			output.Close()
			t.Fatal(err)
		}
		if err := output.Close(); err != nil {
			t.Fatal(err)
		}
	}
	preferred, err := net.Listen("tcp4", "127.0.0.1:8766")
	if err != nil {
		t.Fatal(err)
	}
	defer preferred.Close()
	log, err := os.Create(filepath.Join(t.TempDir(), "backend.log"))
	if err != nil {
		t.Fatal(err)
	}
	defer log.Close()
	address, stop, err := startBackend(app, log)
	if err != nil {
		detail, _ := os.ReadFile(log.Name())
		t.Fatalf("start backend: %v\n%s", err, detail)
	}
	defer func() {
		if stop != nil {
			stop()
		}
	}()
	if address == "http://127.0.0.1:8766" {
		t.Fatal("Jesse did not fall back to a free loopback port")
	}
	if _, otherStop, err := startBackend(app, log); !errors.Is(err, errDataInUse) {
		if otherStop != nil {
			otherStop()
		}
		detail, _ := os.ReadFile(log.Name())
		t.Fatalf("Expected a specific data lock error, got %v\n%s", err, detail)
	}

	client := &http.Client{Timeout: 3 * time.Second}
	response, err := client.Get(address)
	if err != nil {
		t.Fatal(err)
	}
	page, err := io.ReadAll(response.Body)
	response.Body.Close()
	if err != nil || response.StatusCode != 200 || !strings.Contains(string(page), "setup-model") {
		t.Fatalf("Unexpected local app response: %v (%d)", err, response.StatusCode)
	}
	if version := os.Getenv("JESSE_TEST_APP_VERSION"); version != "" &&
		!strings.Contains(string(page), `id="app-version">Jesse AI v`+version+`</span>`) {
		t.Fatalf("Installed workspace footer does not show version %s", version)
	}
	if model != "" {
		checkLocalChat(t, client, address, page)
	}

	stop()
	stop = nil
	if response, err := client.Get(address); err == nil {
		response.Body.Close()
		t.Fatal("Jesse is still listening after the launcher stopped it")
	}
}

func checkLocalChat(t *testing.T, client *http.Client, address string, page []byte) {
	t.Helper()
	token := regexp.MustCompile(`name="jesse-token" content="([^"]+)"`).FindSubmatch(page)
	if len(token) != 2 {
		t.Fatal("App page has no session token")
	}
	call := func(method, path, body string, result any) {
		req, err := http.NewRequest(method, address+path, strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("X-Jesse-Token", string(token[1]))
		req.Header.Set("Content-Type", "application/json")
		response, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		if response.StatusCode >= 400 {
			t.Fatalf("%s: HTTP %d", path, response.StatusCode)
		}
		if err := json.NewDecoder(response.Body).Decode(result); err != nil {
			t.Fatal(err)
		}
	}

	deadline := time.Now().Add(130 * time.Second)
	for {
		var status struct{ State, Detail string }
		call("GET", "/api/desktop-setup", "", &status)
		if status.State == "done" {
			break
		}
		if status.State == "failed" || time.Now().After(deadline) {
			log, _ := os.ReadFile(filepath.Join(os.Getenv("LOCALAPPDATA"), "JesseAI", "data", "models", "engine.log"))
			t.Fatalf("Built-in model startup: %v\n%s", status, log)
		}
		time.Sleep(500 * time.Millisecond)
	}
	sendTask := func(prompt string) (tool, model, artifact string) {
		payload, err := json.Marshal(map[string]string{
			"conversation": "f7aa07b41242496682cf2e7466a5bb33", "prompt": prompt,
		})
		if err != nil {
			t.Fatal(err)
		}
		var task struct{ ID string }
		call("POST", "/api/tasks", string(payload), &task)
		deadline := time.Now().Add(90 * time.Second)
		for {
			var activity struct {
				Task struct{ State, Detail, Tool, Model, Artifact string }
			}
			call("GET", "/api/activity?id="+task.ID, "", &activity)
			if activity.Task.State == "done" {
				return activity.Task.Tool, activity.Task.Model, activity.Task.Artifact
			}
			if activity.Task.State == "failed" || time.Now().After(deadline) {
				t.Fatalf("Windows app task: %v", activity.Task)
			}
			time.Sleep(250 * time.Millisecond)
		}
	}
	sendTask("What is the capital of France? Answer with the city name only.")
	var messages []struct{ Role, Text string }
	call("GET", "/api/history?id=f7aa07b41242496682cf2e7466a5bb33", "", &messages)
	if len(messages) != 2 || messages[1].Role != "assistant" || !strings.Contains(messages[1].Text, "Paris") {
		t.Fatalf("No expected answer from the local model: %v", messages)
	}
	if tool, model, _ := sendTask("Open Kladblok"); tool != "computer" || model != "" {
		t.Fatal("Windows opening command was not routed directly")
	}
	tool, model, artifact := sendTask("Maak een screenshot")
	if tool != "computer" || model != "" || !strings.HasSuffix(artifact, ".png") {
		t.Fatal("Screenshot command did not produce a screenshot")
	}
	req, err := http.NewRequest("GET", address+"/api/file/"+artifact, nil)
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("X-Jesse-Token", string(token[1]))
	response, err := client.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	config, err := png.DecodeConfig(response.Body)
	if err != nil || config.Width <= 0 || config.Height <= 0 {
		t.Fatalf("Invalid PNG screenshot: %v", err)
	}
	var saved map[string]bool
	call("POST", "/api/accounts", `{"name":"Testaccount","url":"https://example.com","username":"test","password":"test-only"}`, &saved)
	var accounts []map[string]any
	call("GET", "/api/accounts", "", &accounts)
	if !saved["ok"] || len(accounts) != 1 || accounts[0]["secret"] != nil ||
		accounts[0]["password"] != nil || accounts[0]["can_fill"] != float64(0) {
		t.Fatal("The DPAPI vault did not keep the test password out of the public account response")
	}
}

func TestBackgroundTrayReopens(t *testing.T) {
	if os.Getenv("JESSE_TEST_TRAY") == "" {
		t.Skip("Set JESSE_TEST_TRAY in a Windows desktop session.")
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	event, err := windows.CreateEvent(nil, 0, 0, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer windows.CloseHandle(event)
	timer := time.AfterFunc(500*time.Millisecond, func() { windows.SetEvent(event) })
	defer timer.Stop()
	if !waitInTray(event) {
		t.Fatal("The Windows tray could not reopen Jesse")
	}
}
