//go:build windows

package main

import (
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestPackagedBackend(t *testing.T) {
	app := os.Getenv("JESSE_TEST_WINDOWS_APP")
	if app == "" {
		t.Skip("Set JESSE_TEST_WINDOWS_APP to the installed program directory.")
	}
	t.Setenv("LOCALAPPDATA", t.TempDir())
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

	stop()
	stop = nil
	if response, err := client.Get(address); err == nil {
		response.Body.Close()
		t.Fatal("Jesse is still listening after the launcher stopped it")
	}
}
