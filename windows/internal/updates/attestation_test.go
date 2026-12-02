package updates

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/sigstore/sigstore-go/pkg/bundle"
	"github.com/sigstore/sigstore-go/pkg/testing/ca"
	"github.com/sigstore/sigstore-go/pkg/testing/data"
)

func TestAttestationIdentityAndDigest(t *testing.T) {
	authority, err := ca.NewVirtualSigstore()
	if err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256([]byte("manifest test payload"))
	statement := []byte(fmt.Sprintf(`{"_type":"https://in-toto.io/Statement/v1","subject":[{"name":"jesse-update.json","digest":{"sha256":"%x"}}],"predicateType":"https://slsa.dev/provenance/v1","predicate":{}}`, digest))
	for _, test := range []struct {
		name, identity, issuer string
		badDigest              bool
		fail                   bool
	}{
		{name: "valid short-lived signature", identity: releaseIdentity, issuer: actionsIssuer},
		{name: "another repository", identity: strings.Replace(releaseIdentity, "gramarlon242-hue", "attacker", 1), issuer: actionsIssuer, fail: true},
		{name: "pull request", identity: strings.Replace(releaseIdentity, "refs/heads/main", "refs/pull/12/merge", 1), issuer: actionsIssuer, fail: true},
		{name: "wrong workflow", identity: strings.Replace(releaseIdentity, "windows-release.yml", "test.yml", 1), issuer: actionsIssuer, fail: true},
		{name: "untrusted issuer", identity: releaseIdentity, issuer: "https://attacker.example", fail: true},
		{name: "changed manifest", identity: releaseIdentity, issuer: actionsIssuer, badDigest: true, fail: true},
	} {
		t.Run(test.name, func(t *testing.T) {
			entity, err := authority.AttestAtTime(test.identity, test.issuer, statement, time.Now().Add(5*time.Minute), true)
			if err != nil {
				t.Fatal(err)
			}
			expected := digest
			if test.badDigest {
				expected[0] ^= 1
			}
			err = verifyEntity(entity, authority, "sha256", expected[:], releaseIdentity, "", false)
			if (err != nil) != test.fail {
				t.Fatalf("unexpected verification result: %v", err)
			}
		})
	}
}

func TestRealSigstoreFixtureRequiresCompleteProof(t *testing.T) {
	entity := data.Bundle(t, "sigstore.js@2.0.0-provenance.sigstore.json")
	trusted := data.TrustedRoot(t, "public-good.json")
	encoded, err := entity.MarshalJSON()
	if err != nil {
		t.Fatal(err)
	}
	var raw struct {
		Dsse struct {
			Payload string `json:"payload"`
		} `json:"dsseEnvelope"`
	}
	if err := json.Unmarshal(encoded, &raw); err != nil {
		t.Fatal(err)
	}
	payload, err := base64.StdEncoding.DecodeString(raw.Dsse.Payload)
	if err != nil {
		t.Fatal(err)
	}
	var statement struct {
		Subject []struct {
			Digest map[string]string `json:"digest"`
		} `json:"subject"`
	}
	if err := json.Unmarshal(payload, &statement); err != nil {
		t.Fatal(err)
	}
	var algorithm string
	var digest []byte
	for name, value := range statement.Subject[0].Digest {
		algorithm = name
		digest, err = hex.DecodeString(value)
	}
	if err != nil {
		t.Fatal(err)
	}
	identity := "https://github.com/sigstore/sigstore-js/.github/workflows/release.yml@refs/heads/main"
	if err := verifyEntity(entity, trusted, algorithm, digest, identity, "495574555", true); err != nil {
		t.Fatal(err)
	}
	if err := verifyEntity(entity, trusted, algorithm, digest, releaseIdentity, repositoryID, true); err == nil {
		t.Fatal("An authentic attestation from another repository was trusted as Jesse")
	}
	if err := verifyEntity(entity, trusted, algorithm, digest, identity, repositoryID, true); err == nil {
		t.Fatal("A different repository ID was accepted")
	}
}

func TestNewAppNeverFallsBackToLostEd25519Key(t *testing.T) {
	envelope := []byte(`{"manifest":"e30=","signature":"untrusted old signature"}`)
	if _, err := Authenticate(context.Background(), envelope, t.TempDir()); err == nil {
		t.Fatal("legacy envelope accepted")
	}
	if _, err := Authenticate(context.Background(), []byte(`{"manifest":"e30=","attestation":{}}`), t.TempDir()); err == nil {
		t.Fatal("empty proof accepted")
	}
	if _, err := Authenticate(context.Background(), []byte(strings.Repeat("x", maxManifest+1)), t.TempDir()); err == nil {
		t.Fatal("oversized envelope accepted")
	}
}

func TestCIProducedAttestation(t *testing.T) {
	path := os.Getenv("JESSE_TEST_ATTESTATION_BUNDLE")
	if path == "" {
		t.Skip("CI supplies an actual short-lived GitHub attestation")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	payload, err := os.ReadFile(os.Getenv("JESSE_TEST_ATTESTATION_MANIFEST"))
	if err != nil {
		t.Fatal(err)
	}
	var entity bundle.Bundle
	if err := entity.UnmarshalJSON(raw); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cache := t.TempDir()
	material, err := loadTrustedRoot(ctx, cache)
	if err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256(payload)
	identity := os.Getenv("JESSE_TEST_ATTESTATION_IDENTITY")
	if identity == "" || identity == releaseIdentity {
		t.Fatal("The negative identity test must use a separate CI workflow")
	}
	if err := verifyEntity(&entity, material, "sha256", digest[:], identity, "", true); err != nil {
		t.Fatal("Actual GitHub signature could not be verified:", err)
	}
	encoded, _ := json.Marshal(signedRelease{Manifest: base64.StdEncoding.EncodeToString(payload), Attestation: raw})
	if _, err := Authenticate(ctx, encoded, cache); err == nil {
		t.Fatal("The release policy accepted a signature from a test workflow")
	}
}
