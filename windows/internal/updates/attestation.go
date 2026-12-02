package updates

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"time"

	"github.com/sigstore/sigstore-go/pkg/bundle"
	"github.com/sigstore/sigstore-go/pkg/root"
	"github.com/sigstore/sigstore-go/pkg/tuf"
	"github.com/sigstore/sigstore-go/pkg/verify"
	"github.com/theupdateframework/go-tuf/v2/metadata/fetcher"
)

const releaseIdentity = "https://github.com/gramarlon242-hue/Jesse-AI/.github/workflows/windows-release.yml@refs/heads/main"
const actionsIssuer = "https://token.actions.githubusercontent.com"
const repositoryID = "1476812816"

type attestationVerifier struct {
	directory string
	gate      chan struct{}
}

func newAttestationVerifier(directory string) *attestationVerifier {
	return &attestationVerifier{directory: directory, gate: make(chan struct{}, 1)}
}

// Sigstore's TUF client authenticates and rotates its public trust roots. The cache
// holds public verification material, never a Jesse signing key or GitHub token.
func (v *attestationVerifier) verify(ctx context.Context, payload []byte, proof json.RawMessage) error {
	var entity bundle.Bundle
	if len(proof) > maxManifest || entity.UnmarshalJSON(proof) != nil {
		return errors.New("invalid Sigstore bundle")
	}
	select {
	case v.gate <- struct{}{}:
		defer func() { <-v.gate }()
	case <-ctx.Done():
		return ctx.Err()
	}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	material, err := loadTrustedRoot(ctx, v.directory)
	if err != nil {
		return fmt.Errorf("load authenticated Sigstore trust roots: %w", err)
	}
	digest := sha256.Sum256(payload)
	return verifyEntity(&entity, material, "sha256", digest[:], releaseIdentity, repositoryID, true)
}

type contextTransport struct{ ctx context.Context }

func (t contextTransport) RoundTrip(request *http.Request) (*http.Response, error) {
	return http.DefaultTransport.RoundTrip(request.Clone(t.ctx))
}

func loadTrustedRoot(ctx context.Context, directory string) (root.TrustedMaterial, error) {
	source := fetcher.NewDefaultFetcher()
	source.SetHTTPClient(&http.Client{Timeout: 10 * time.Second, Transport: contextTransport{ctx}})
	options := tuf.DefaultOptions().WithContext(ctx).WithCachePath(directory).WithCacheValidity(1).WithFetcher(source)
	return root.FetchTrustedRootWithOptions(options)
}

// Kept separate so cryptographic rejection policies can be tested with published
// Sigstore fixtures and a virtual CA, without real network access or private keys.
func verifyEntity(entity verify.SignedEntity, material root.TrustedMaterial, algorithm string, digest []byte,
	identity, repoID string, requireSCT bool) error {
	options := []verify.VerifierOption{verify.WithTransparencyLog(1), verify.WithObserverTimestamps(1)}
	if requireSCT {
		options = append(options, verify.WithSignedCertificateTimestamps(1))
	}
	verifier, err := verify.NewVerifier(material, options...)
	if err != nil {
		return err
	}
	certificate, err := verify.NewShortCertificateIdentity(actionsIssuer, "", identity, "")
	if err != nil {
		return err
	}
	result, err := verifier.Verify(entity, verify.NewPolicy(
		verify.WithArtifactDigest(algorithm, digest), verify.WithCertificateIdentity(certificate)))
	if err != nil {
		return err
	}
	if result.Statement == nil || result.Statement.PredicateType != "https://slsa.dev/provenance/v1" {
		return errors.New("expected SLSA build provenance")
	}
	if result.Signature == nil || result.Signature.Certificate == nil {
		return errors.New("missing signing certificate")
	}
	cert := result.Signature.Certificate
	if repoID != "" && (cert.SourceRepositoryIdentifier != repoID ||
		cert.SourceRepositoryRef != "refs/heads/main" || cert.RunnerEnvironment != "github-hosted" ||
		(cert.BuildTrigger != "push" && cert.BuildTrigger != "workflow_dispatch" && cert.BuildTrigger != "schedule")) {
		return errors.New("certificate is not a main-branch release on a GitHub-hosted runner")
	}
	return nil
}

// Authenticate validates the complete envelope for the publisher and smoke tests.
// Production callers always use the fixed release identity above, never values
// supplied by the manifest, environment variables, or command-line flags.
func Authenticate(ctx context.Context, envelope []byte, cacheDirectory string) (Release, error) {
	if len(envelope) > maxManifest {
		return Release{}, errors.New("update envelope is too large")
	}
	var signed signedRelease
	if err := json.Unmarshal(envelope, &signed); err != nil {
		return Release{}, err
	}
	checker := &Checker{verify: newAttestationVerifier(cacheDirectory).verify}
	return checker.authenticate(ctx, signed)
}
