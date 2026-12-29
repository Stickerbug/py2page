// A small WASI CLI for exercising a directory, binary output and logs.
// It makes a manifest and copies the source tree within the guest filesystem.
package main

import (
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
)

type record struct {
	Path string `json:"path"`
	Size int    `json:"bytes"`
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "Pass a folder")
		os.Exit(2)
	}
	source := os.Args[1]
	var rows []record
	err := filepath.WalkDir(source, func(path string, entry fs.DirEntry, err error) error {
		if err != nil || entry.IsDir() {
			return err
		}
		body, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		relative, err := filepath.Rel(source, path)
		if err != nil {
			return err
		}
		rows = append(rows, record{relative, len(body)})
		target := filepath.Join("result", "copies", relative)
		if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
			return err
		}
		return os.WriteFile(target, body, 0644)
	})
	if err == nil {
		data, _ := json.MarshalIndent(rows, "", "  ")
		err = os.WriteFile("result/manifest.json", data, 0644)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	fmt.Fprintf(os.Stderr, "Copied %d files\n", len(rows))
	fmt.Printf("%d files\n", len(rows))
}
