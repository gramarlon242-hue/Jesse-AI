package plugins

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"time"

	"github.com/tetratelabs/wazero"
	"github.com/tetratelabs/wazero/imports/wasi_snapshot_preview1"
	"github.com/tetratelabs/wazero/sys"
)

const MaxCode = 2 * 1024 * 1024
const maxOutput = 16000

type capped struct{ bytes.Buffer }

func (b *capped) Write(p []byte) (int, error) {
	if b.Len()+len(p) > maxOutput {
		return 0, errors.New("plugin output exceeds its limit")
	}
	return b.Buffer.Write(p)
}

// Run provides WASI standard input and output only. It does not mount a filesystem,
// share environment variables, or expose network and application host functions.
func Run(code, input []byte) ([]byte, error) {
	if len(code) < 8 || len(code) > MaxCode || len(input) > 16000 {
		return nil, errors.New("plugin exceeds a size limit")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	config := wazero.NewRuntimeConfigInterpreter().WithMemoryLimitPages(512).WithCloseOnContextDone(true)
	runtime := wazero.NewRuntimeWithConfig(ctx, config)
	defer runtime.Close(context.Background())
	if _, err := wasi_snapshot_preview1.Instantiate(ctx, runtime); err != nil {
		return nil, err
	}
	out, log := &capped{}, &capped{}
	_, err := runtime.InstantiateWithConfig(ctx, code, wazero.NewModuleConfig().WithStdin(
		bytes.NewReader(input)).WithStdout(out).WithStderr(log))
	var exit *sys.ExitError
	if errors.As(err, &exit) && exit.ExitCode() == 0 {
		err = nil
	}
	if err != nil {
		return nil, fmt.Errorf("WASM plugin stopped: %w", err)
	}
	return out.Bytes(), nil
}

func Command(path string) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	code, err := io.ReadAll(io.LimitReader(file, MaxCode+1))
	if err != nil {
		return err
	}
	input, err := io.ReadAll(io.LimitReader(os.Stdin, 16001))
	if err != nil {
		return err
	}
	result, err := Run(code, input)
	if err != nil {
		return err
	}
	_, err = os.Stdout.Write(result)
	return err
}
