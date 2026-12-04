package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"sync"

	"golang.org/x/sys/windows/svc"
)

var agentLog = log.New(os.Stdout, "", log.LstdFlags)

type rotatingLog struct {
	sync.Mutex
	path string
}

func (r *rotatingLog) Write(p []byte) (int, error) {
	r.Lock()
	defer r.Unlock()
	rotateLog(r.path)
	f, e := os.OpenFile(r.path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
	if e != nil {
		return 0, e
	}
	defer f.Close()
	return f.Write(p)
}
func powershellPath() string {
	return filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
}
func main() {
	if err := entry(); err != nil {
		agentLog.Print(err)
		os.Exit(1)
	}
}
func entry() error {
	path := flag.String("config", defaultConfigPath(), "Path to agent.json")
	check := flag.Bool("check", false, "Validate local config and show hardware (does not contact the backend or start miners)")
	showVersion := flag.Bool("version", false, "Print version")
	service := flag.String("service", "", "Service action: install, start, stop, status, remove")
	flag.Parse()
	if flag.NArg() > 0 {
		return fmt.Errorf("unexpected argument: %s", flag.Arg(0))
	}
	if *showVersion {
		fmt.Println(version)
		return nil
	}
	if *service != "" {
		return serviceControl(*service, *path)
	}
	c, err := loadConfig(*path)
	if err != nil {
		return err
	}
	if *check {
		g, e, _ := gpuStats(context.Background(), c)
		b, _ := json.MarshalIndent(map[string]any{"rig_id": c.RigID, "info": systemInfo(c), "gpus": g, "gpu_error": e, "miner_path": c.MinerPath, "backend_contacted": false}, "", "  ")
		fmt.Println(string(b))
		return nil
	}
	if err = os.MkdirAll(filepath.Join(c.base, "logs"), 0700); err != nil {
		return err
	}
	agentLog.SetOutput(io.MultiWriter(&rotatingLog{path: filepath.Join(c.base, "logs", "agent.log")}, os.Stdout))
	inService, err := svc.IsWindowsService()
	if err != nil {
		return err
	}
	if inService {
		return svc.Run(serviceName, &serviceHandler{configPath: *path})
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt)
	defer cancel()
	return runAgent(ctx, c)
}
