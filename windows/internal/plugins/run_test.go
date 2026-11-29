package plugins

import (
	"bytes"
	"encoding/hex"
	"testing"
)

func TestWASITextOutput(t *testing.T) {
	// WASI module with one page of memory. _start writes "hello" via fd_write.
	code, err := hex.DecodeString("0061736d01000000010c0260047f7f7f7f017f60000002230116776173695f736e617073686f745f70726576696577310866645f77726974650000030201010503010001071302066d656d6f72790200065f737461727400010a1d011b004100411036020041044105360200410141004101410810001a0b0b0b010041100b0568656c6c6f")
	if err != nil {
		t.Fatal(err)
	}
	output, err := Run(code, nil)
	if err != nil || !bytes.Equal(output, []byte("hello")) {
		t.Fatalf("WASI output %q; %v", output, err)
	}
}

func TestSandboxMemoryLimit(t *testing.T) {
	// A module requesting 513 pages is rejected before execution.
	code, _ := hex.DecodeString("0061736d01000000050401008104")
	if _, err := Run(code, nil); err == nil {
		t.Fatal("oversize memory was accepted")
	}
}
