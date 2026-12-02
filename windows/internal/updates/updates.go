package updates

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

const maxInstaller = 100 * 1024 * 1024
const downloadRoot = "https://raw.githubusercontent.com/gramarlon242-hue/Jesse-AI/"
const manifestName = "latest-v2.json"
const maxManifest = 256 * 1024

var (
	releaseVersion = regexp.MustCompile(`^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$`)
	commitID       = regexp.MustCompile(`^[0-9a-f]{40}$`)
	sha256Hex      = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

type Release struct {
	Version string `json:"version"`
	Commit  string `json:"commit"`
	SHA256  string `json:"sha256"`
	Size    int64  `json:"size"`
}
type release = Release

type signedRelease struct {
	Manifest    string          `json:"manifest"`
	Attestation json.RawMessage `json:"attestation"`
}

type Installer struct {
	Path    string
	Version string
	size    int64
	digest  string
}

func (i Installer) Verify() error {
	return verifyFile(i.Path, i.size, i.digest)
}

type Checker struct {
	client       *http.Client
	verify       func(context.Context, []byte, json.RawMessage) error
	root         string
	installed    string
	dir          string
	downloadSlot chan struct{}
	staged       atomic.Pointer[Installer]
}

func New(installed, directory string) *Checker {
	verifier := newAttestationVerifier(filepath.Join(directory, "sigstore"))
	return &Checker{
		client: &http.Client{
			Timeout: 5 * time.Minute,
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return http.ErrUseLastResponse
			},
		},
		verify: verifier.verify, root: downloadRoot, installed: installed, dir: directory, downloadSlot: make(chan struct{}, 1),
	}
}

// Watch checks on launch and periodically until an update is ready or the app closes.
func (c *Checker) Watch(ctx context.Context, ready chan<- Installer, report func(error)) {
	timer := time.NewTicker(15 * time.Minute)
	defer timer.Stop()
	for {
		installer, err := c.Check(ctx)
		if err != nil && ctx.Err() == nil {
			report(err)
		}
		if installer != nil {
			select {
			case ready <- *installer:
			case <-ctx.Done():
			}
			return
		}
		select {
		case <-ctx.Done():
			return
		case <-timer.C:
		}
	}
}

func (c *Checker) Check(ctx context.Context) (*Installer, error) {
	return c.check(ctx, "", nil)
}

// CheckFresh bypasses delivery caches when the user explicitly asks to restart.
func (c *Checker) CheckFresh(ctx context.Context) (*Installer, error) {
	return c.check(ctx, "?restart="+strconv.FormatInt(time.Now().UnixNano(), 10), nil)
}

// ForRestart reuses a signed, downloaded release even when GitHub is offline.
func (c *Checker) ForRestart(ctx context.Context, downloading func(string)) (*Installer, error) {
	if staged := c.staged.Load(); staged != nil {
		return staged, nil
	}
	installer, err := c.check(ctx, "?restart="+strconv.FormatInt(time.Now().UnixNano(), 10), downloading)
	if err != nil && ctx.Err() == nil {
		if staged := c.staged.Load(); staged != nil {
			return staged, nil
		}
	}
	return installer, err
}

func (c *Checker) check(ctx context.Context, query string, downloading func(string)) (*Installer, error) {
	if !releaseVersion.MatchString(c.installed) {
		return nil, errors.New("invalid installed version")
	}
	manifestCtx := ctx
	if downloading != nil {
		var cancel context.CancelFunc
		manifestCtx, cancel = context.WithTimeout(ctx, 4*time.Second)
		defer cancel()
	}
	body, err := c.get(manifestCtx, c.root+"windows-downloads/"+manifestName+query)
	if err != nil {
		return nil, err
	}
	var signed signedRelease
	encoded, err := io.ReadAll(io.LimitReader(body, maxManifest+1))
	body.Close()
	if err != nil {
		return nil, fmt.Errorf("read update manifest: %w", err)
	}
	if len(encoded) > maxManifest {
		return nil, errors.New("update manifest is too large")
	}
	if err := json.Unmarshal(encoded, &signed); err != nil {
		return nil, err
	}
	info, err := c.authenticate(manifestCtx, signed)
	if err != nil {
		return nil, err
	}
	if !newer(info.Version, c.installed) {
		return nil, nil
	}
	if downloading != nil {
		downloading(info.Version)
	}
	select {
	case c.downloadSlot <- struct{}{}:
		defer func() { <-c.downloadSlot }()
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	if err := os.MkdirAll(c.dir, 0700); err != nil {
		return nil, err
	}
	installer := &Installer{
		Path: filepath.Join(c.dir, "JesseAI-"+info.Version+"-Setup.exe"), Version: info.Version,
		size: info.Size, digest: info.SHA256,
	}
	if installer.Verify() != nil {
		if err := c.download(ctx, info, installer.Path); err != nil {
			return nil, err
		}
	}
	c.staged.Store(installer)
	return installer, nil
}

func (c *Checker) authenticate(ctx context.Context, signed signedRelease) (release, error) {
	var info release
	payload, err := base64.StdEncoding.DecodeString(signed.Manifest)
	if err != nil || len(payload) > 4096 {
		return info, errors.New("invalid update manifest encoding")
	}
	if c.verify == nil || len(signed.Attestation) == 0 {
		return info, errors.New("update manifest has no trusted attestation")
	}
	if err := c.verify(ctx, payload, signed.Attestation); err != nil {
		return info, fmt.Errorf("update attestation rejected: %w", err)
	}
	if err := json.Unmarshal(payload, &info); err != nil {
		return info, err
	}
	if !releaseVersion.MatchString(info.Version) || !commitID.MatchString(info.Commit) ||
		!sha256Hex.MatchString(info.SHA256) || info.Size <= 0 || info.Size > maxInstaller {
		return info, errors.New("invalid update manifest fields")
	}
	return info, nil
}

func (c *Checker) get(ctx context.Context, url string) (io.ReadCloser, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	response, err := c.client.Do(req)
	if err != nil {
		return nil, err
	}
	if response.StatusCode != http.StatusOK {
		response.Body.Close()
		return nil, fmt.Errorf("update server returned HTTP %d", response.StatusCode)
	}
	return response.Body, nil
}

func (c *Checker) download(ctx context.Context, info release, destination string) error {
	address := c.root + info.Commit + "/v" + info.Version + "/JesseAI-Setup-x64.exe"
	body, err := c.get(ctx, address)
	if err != nil {
		return err
	}
	defer body.Close()
	file, err := os.CreateTemp(c.dir, "download-*.part")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	written, copyErr := io.Copy(file, io.LimitReader(body, info.Size+1))
	closeErr := file.Close()
	if err := errors.Join(copyErr, closeErr); err != nil {
		return err
	}
	if written != info.Size {
		return errors.New("update download has an unexpected length")
	}
	if err := verifyFile(file.Name(), info.Size, info.SHA256); err != nil {
		return err
	}
	return os.Rename(file.Name(), destination)
}

func verifyFile(path string, size int64, expected string) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	hash := sha256.New()
	count, err := io.Copy(hash, io.LimitReader(file, size+1))
	if err != nil {
		return err
	}
	if count != size || hex.EncodeToString(hash.Sum(nil)) != expected {
		return errors.New("update installer checksum was rejected")
	}
	return nil
}

func newer(candidate, installed string) bool {
	a, b := strings.Split(candidate, "."), strings.Split(installed, ".")
	for index, part := range a {
		left, _ := strconv.Atoi(part)
		right, _ := strconv.Atoi(b[index])
		if left != right {
			return left > right
		}
	}
	return false
}
