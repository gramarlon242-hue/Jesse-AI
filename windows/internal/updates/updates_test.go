package updates

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestSignedUpdates(t *testing.T) {
	public, private, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	content := []byte("installer test payload")
	valid := release{
		Version: "0.3.10", Commit: strings.Repeat("a", 40),
		Size: int64(len(content)), SHA256: fmt.Sprintf("%x", sha256.Sum256(content)),
	}
	for _, tc := range []struct {
		name, installed string
		tamperSignature bool
		tamperPayload   bool
		wantUpdate      bool
		wantError       bool
	}{
		{name: "signed update", installed: "0.3.9", wantUpdate: true},
		{name: "already installed", installed: "0.3.10"},
		{name: "reject downgrade", installed: "0.4.0"},
		{name: "reject unsigned metadata", installed: "0.3.9", tamperSignature: true, wantError: true},
		{name: "reject modified installer", installed: "0.3.9", tamperPayload: true, wantError: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			payload, err := json.Marshal(valid)
			if err != nil {
				t.Fatal(err)
			}
			signature := ed25519.Sign(private, payload)
			if tc.tamperSignature {
				signature[0] ^= 1
			}
			downloads := 0
			var bypassedCache atomic.Bool
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				if req.URL.Path == "/windows-downloads/latest.json" {
					if req.URL.Query().Get("restart") != "" {
						bypassedCache.Store(true)
					}
					_ = json.NewEncoder(w).Encode(signedRelease{
						Manifest:  base64.StdEncoding.EncodeToString(payload),
						Signature: base64.StdEncoding.EncodeToString(signature),
					})
					return
				}
				if req.URL.Path != "/"+valid.Commit+"/v"+valid.Version+"/JesseAI-Setup-x64.exe" {
					http.NotFound(w, req)
					return
				}
				downloads++
				data := append([]byte{}, content...)
				if tc.tamperPayload {
					data[0] ^= 1
				}
				_, _ = w.Write(data)
			}))
			defer server.Close()
			checker := &Checker{
				client: server.Client(), key: public, root: server.URL + "/",
				installed: tc.installed, dir: t.TempDir(),
			}
			update, err := checker.CheckFresh(context.Background())
			if !bypassedCache.Load() {
				t.Fatal("Manual update check should bypass the cached manifest")
			}
			if (err != nil) != tc.wantError || (update != nil) != tc.wantUpdate {
				t.Fatalf("Unexpected result: update=%v, error=%v", update, err)
			}
			if update != nil {
				if err := update.Verify(); err != nil {
					t.Fatal(err)
				}
				if _, err := checker.Check(context.Background()); err != nil || downloads != 1 {
					t.Fatalf("Installer cache was not reused: %d downloads, %v", downloads, err)
				}
				_ = os.WriteFile(update.Path, []byte("changed after download"), 0600)
				if update.Verify() == nil {
					t.Fatal("Modified staged installer was accepted")
				}
			}
			if tc.tamperSignature && downloads != 0 {
				t.Fatal("Untrusted metadata triggered a download")
			}
		})
	}
}

func TestPublishedUpdate(t *testing.T) {
	version := os.Getenv("JESSE_TEST_PUBLISHED_UPDATE")
	if version == "" {
		t.Skip("Set JESSE_TEST_PUBLISHED_UPDATE to the expected published version.")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	dir := t.TempDir()
	update, err := New("0.2.1", dir).CheckFresh(ctx)
	if err != nil || update == nil || update.Version != version {
		t.Fatalf("Published update: %v, %v", update, err)
	}
	if err := update.Verify(); err != nil {
		t.Fatal(err)
	}
	update, err = New(version, dir).Check(ctx)
	if err != nil || update != nil {
		t.Fatalf("Current version should not offer an update: %v, %v", update, err)
	}
}
