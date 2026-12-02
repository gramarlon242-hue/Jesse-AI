// Verify a release envelope with exactly the policy embedded in the Windows app.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"time"

	"jesse-ai/desktop/internal/updates"
)

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: verify-update ENVELOPE.json")
		os.Exit(2)
	}
	envelope, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	cache, err := os.MkdirTemp("", "jesse-verify-")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	defer os.RemoveAll(cache)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	info, err := updates.Authenticate(ctx, envelope, cache)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if err := json.NewEncoder(os.Stdout).Encode(info); err != nil {
		os.Exit(1)
	}
}
