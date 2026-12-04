package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

func truth(v any) bool { s := fmt.Sprint(v); return s == "1" || s == "true" || s == "True" }
func kind(c *RigConfig) string {
	if c != nil && c.Flight != nil {
		switch strings.ToLower(c.Flight.Miner) {
		case "wildrig":
			return "wildrig"
		case "ldminer":
			return "ldminer"
		}
	}
	return "srbminer"
}
func minerBinary(c Config, cfg *RigConfig) string {
	switch kind(cfg) {
	case "wildrig":
		return c.WildRigPath
	case "ldminer":
		return c.LDMinerPath
	}
	return c.MinerPath
}

var ocSplit = regexp.MustCompile(`[\s,，;；|/]+`)

func expand(v string, n int) string {
	p := ocSplit.Split(strings.TrimSpace(v), -1)
	if len(p) == 0 || p[0] == "" || n <= 0 {
		return ""
	}
	for len(p) < n {
		p = append(p, p[len(p)-1])
	}
	return strings.Join(p[:n], ",")
}

// Accept the flight sheet's existing shlex-style quotes, preserving Windows path separators.
// No shell is involved: metacharacters remain literal argv values.
func splitArgs(s string) ([]string, error) {
	var out []string
	var b strings.Builder
	quote := rune(0)
	active := false
	r := []rune(s)
	for i := 0; i < len(r); i++ {
		c := r[i]
		if c == '\\' && quote != '\'' && i+1 < len(r) && (r[i+1] == '"' || (quote == 0 && (unicode.IsSpace(r[i+1]) || r[i+1] == '\''))) {
			i++
			b.WriteRune(r[i])
			active = true
			continue
		}
		if quote != 0 {
			if c == quote {
				quote = 0
			} else {
				b.WriteRune(c)
			}
			active = true
			continue
		}
		if c == '\'' || c == '"' {
			quote = c
			active = true
			continue
		}
		if unicode.IsSpace(c) {
			if active {
				out = append(out, b.String())
				b.Reset()
				active = false
			}
			continue
		}
		b.WriteRune(c)
		active = true
	}
	if quote != 0 {
		return nil, errors.New("unclosed quote in extra arguments")
	}
	if active {
		out = append(out, b.String())
	}
	return out, nil
}

func buildArgs(c Config, cfg *RigConfig, n int) ([]string, error) {
	if cfg == nil || cfg.Flight == nil {
		return nil, nil
	}
	f := cfg.Flight
	if strings.TrimSpace(f.Algorithm) == "" || strings.TrimSpace(f.Pool) == "" || strings.TrimSpace(f.Wallet) == "" {
		return nil, nil
	}
	rig := func(s string) string { return strings.ReplaceAll(strings.TrimSpace(s), "%RIG%", c.RigID) }
	port := strconv.Itoa(c.APIPort)
	var a []string
	if kind(cfg) == "wildrig" {
		pool := strings.TrimSpace(f.Pool)
		if !strings.Contains(pool, "://") {
			if truth(f.TLS) {
				pool = "stratum+ssl://" + pool
			} else {
				pool = "stratum+tcp://" + pool
			}
		}
		pass := strings.TrimSpace(f.Password)
		if pass == "" {
			pass = "x"
		}
		a = []string{"--algo", strings.TrimSpace(f.Algorithm), "--url", pool, "--user", rig(f.Wallet), "--pass", pass, "--opencl-platforms", "nvidia", "--api-port", port, "--api-worker-id", c.RigID, "--no-color", "--print-time", "10"}
		if w := rig(f.Worker); w != "" {
			a = append(a, "--worker", w)
		}
		if oc := cfg.OC; oc != nil {
			for _, p := range [][2]string{{oc.COffset, "--gpu-core-offset"}, {oc.MOffset, "--gpu-memory-offset"}, {oc.Fan, "--gpu-fan-speed"}} {
				if v := expand(p[0], n); v != "" {
					a = append(a, p[1], v)
				}
			}
		}
	} else {
		a = []string{"--disable-cpu", "--algorithm", strings.TrimSpace(f.Algorithm), "--pool", strings.TrimSpace(f.Pool), "--wallet", rig(f.Wallet), "--api-enable", "--api-port", port, "--api-rig-name", c.RigID}
		if w := rig(f.Worker); w != "" {
			a = append(a, "--worker", w)
		}
		if f.Password != "" {
			a = append(a, "--password", f.Password)
		}
		if truth(f.TLS) {
			a = append(a, "--tls", "true")
		}
		if f.TLSCert != "" {
			a = append(a, "--tls-cert-sha256", f.TLSCert)
		}
		if oc := cfg.OC; oc != nil {
			if oc.Reset == nil || truth(oc.Reset) {
				a = append(a, "--gpu-reset-oc")
			}
			var oa []string
			for _, p := range [][2]string{{oc.CClock, "--gpu-cclock0"}, {oc.MClock, "--gpu-mclock0"}, {oc.COffset, "--gpu-coffset0"}, {oc.MOffset, "--gpu-moffset0"}, {oc.PLimit, "--gpu-plimit0"}, {oc.Fan, "--gpu-fan0"}} {
				if v := expand(p[0], n); v != "" {
					oa = append(oa, p[1], v)
				}
			}
			if len(oa) > 0 {
				ids := make([]string, n)
				for i := range ids {
					ids[i] = strconv.Itoa(i)
				}
				a = append(a, "--gpu-id", strings.Join(ids, ","))
				a = append(a, oa...)
			}
		} else {
			a = append(a, "--gpu-reset-oc")
		}
	}
	for _, extra := range []string{func() string {
		if cfg.OC != nil {
			return cfg.OC.Extra
		}
		return ""
	}(), f.Extra} {
		p, err := splitArgs(extra)
		if err != nil {
			return nil, err
		}
		a = append(a, p...)
	}
	return a, nil
}

type Miner struct {
	sync.Mutex
	cmd         *exec.Cmd
	job         *processJob
	done        chan error
	args        []string
	binary      string
	ocSignature string
	started     time.Time
	nextTry     time.Time
	fails       int
	logPath     string
}

func (m *Miner) runningLocked() bool { return m.cmd != nil && !processFinished(m.done) }
func processFinished(done <-chan error) bool {
	if done == nil {
		return true
	}
	select {
	case <-done:
		return true
	default:
		return false
	}
}
func (m *Miner) status() (bool, time.Time) {
	m.Lock()
	defer m.Unlock()
	return m.runningLocked(), m.started
}
func (m *Miner) changed(binary string, args []string, sig string) bool {
	m.Lock()
	defer m.Unlock()
	return m.binary != binary || !reflect.DeepEqual(m.args, args) || m.ocSignature != sig
}
func (m *Miner) stop() {
	m.Lock()
	defer m.Unlock()
	if m.cmd == nil {
		return
	}
	m.job.close() // Closing the job terminates the entire owned process tree.
	select {
	case <-m.done:
	case <-time.After(10 * time.Second):
		_ = m.cmd.Process.Kill()
	}
	m.cmd, m.job, m.done, m.args = nil, nil, nil, nil
}
func (m *Miner) start(ctx context.Context, c Config, cfg *RigConfig, args []string, n int) error {
	m.Lock()
	defer m.Unlock()
	if m.runningLocked() {
		return nil
	}
	if m.cmd != nil {
		m.cmd = nil
		m.fails++
		m.nextTry = time.Now().Add(time.Duration(min(60, 10*m.fails)) * time.Second)
	}
	if time.Now().Before(m.nextTry) {
		return nil
	}
	if time.Since(m.started) > 5*time.Minute {
		m.fails = 0
	}
	binary := minerBinary(c, cfg)
	if _, err := os.Stat(binary); err != nil {
		m.nextTry = time.Now().Add(2 * time.Minute)
		return fmt.Errorf("miner executable unavailable: %s (install the Windows miner locally)", binary)
	}
	if m.binary != "" && m.binary == c.WildRigPath && kind(cfg) != "wildrig" {
		applyNvidiaOC(ctx, c, nil, n)
	}
	if kind(cfg) == "wildrig" {
		applyNvidiaOC(ctx, c, cfg.OC, n)
	}
	if err := os.MkdirAll(filepath.Dir(m.logPath), 0700); err != nil {
		return err
	}
	rotateLog(m.logPath)
	output := &rotatingLog{path: m.logPath}
	// Avoid logging the wallet, pool password, or arbitrary credential arguments.
	if _, err := fmt.Fprintf(output, "\n===== %s MinerHubX starting %s =====\n", time.Now().Format(time.RFC3339), kind(cfg)); err != nil {
		return err
	}
	cmd := exec.CommandContext(ctx, binary, args...)
	cmd.WaitDelay = 2 * time.Second
	cmd.Dir = filepath.Dir(binary)
	cmd.Stdout = output
	cmd.Stderr = output
	cmd.Env = append(os.Environ(), "CUDA_DEVICE_ORDER=PCI_BUS_ID", "NO_COLOR=1")
	job, err := startManaged(cmd)
	if err != nil {
		m.nextTry = time.Now().Add(30 * time.Second)
		return err
	}
	m.cmd, m.job, m.args, m.binary, m.ocSignature, m.started = cmd, job, args, binary, ocSignature(cfg), time.Now()
	m.done = make(chan error, 1)
	done := m.done
	go func() { err := cmd.Wait(); job.close(); done <- err; close(done) }()
	return nil
}
func ocSignature(c *RigConfig) string { b, _ := json.Marshal(c.OC); return string(b) }

func applyNvidiaOC(ctx context.Context, c Config, oc *OC, n int) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	values := func(v string) []string { return strings.Split(expand(v, n), ",") }
	var cc, mc, pl string
	if oc != nil {
		cc, mc, pl = oc.CClock, oc.MClock, oc.PLimit
	}
	for i := 0; i < n; i++ {
		if ctx.Err() != nil {
			return
		}
		for _, flag := range []string{"-rgc", "-rmc"} {
			_, _ = runOutput(ctx, 15*time.Second, c.NvidiaSMI, "-i", strconv.Itoa(i), flag)
		}
		for _, p := range [][2]string{{cc, "-lgc"}, {mc, "-lmc"}, {pl, "-pl"}} {
			v := values(p[0])
			if i >= len(v) || v[i] == "" || v[i] == "0" || v[i] == "*" {
				continue
			}
			if _, err := strconv.ParseFloat(v[i], 64); err != nil {
				continue
			}
			if out, err := runOutput(ctx, 15*time.Second, c.NvidiaSMI, "-i", strconv.Itoa(i), p[1], v[i]); err != nil {
				agentLog.Printf("GPU%d %s failed (driver may not support this on Windows): %s", i, p[1], limitText(out, 200))
			}
		}
		p := values(pl)
		if i >= len(p) || p[i] == "" || p[i] == "0" || p[i] == "*" {
			out, err := runOutput(ctx, 6*time.Second, c.NvidiaSMI, "-i", strconv.Itoa(i), "--query-gpu=power.default_limit", "--format=csv,noheader,nounits")
			if n := number(out); err == nil && n != nil {
				_, _ = runOutput(ctx, 6*time.Second, c.NvidiaSMI, "-i", strconv.Itoa(i), "-pl", strconv.Itoa(int(*n)))
			}
		}
	}
}
func rotateLog(path string) {
	if s, err := os.Stat(path); err == nil && s.Size() > 20*1024*1024 {
		_ = os.Remove(path + ".1")
		_ = os.Rename(path, path+".1")
	}
}
func limitText(s string, n int) string {
	if len(s) > n {
		s = s[len(s)-n:]
		for !utf8.ValidString(s) && len(s) > 0 {
			s = s[1:]
		}
	}
	return s
}

var ansi = regexp.MustCompile(`\x1b\[[0-9;]*[A-Za-z]`)

func tail(path string, lines int) string {
	f, err := os.Open(path)
	if err != nil {
		return "(log unavailable)"
	}
	defer f.Close()
	s, err := f.Stat()
	if err != nil {
		return "(log unavailable)"
	}
	_, _ = f.Seek(max(0, s.Size()-96*1024), io.SeekStart)
	b, _ := io.ReadAll(io.LimitReader(f, 96*1024))
	text := ansi.ReplaceAllString(strings.ToValidUTF8(string(b), "�"), "")
	p := strings.Split(strings.TrimRight(text, "\r\n"), "\n")
	lines = max(1, min(2000, lines))
	if len(p) > lines {
		p = p[len(p)-lines:]
	}
	return strings.Join(p, "\n")
}

type boundedOutput struct {
	sync.Mutex
	data []byte
	max  int
}

func (b *boundedOutput) Write(p []byte) (int, error) {
	b.Lock()
	defer b.Unlock()
	b.data = append(b.data, p...)
	if len(b.data) > b.max {
		b.data = b.data[len(b.data)-b.max:]
	}
	return len(p), nil
}
func (b *boundedOutput) String() string {
	b.Lock()
	defer b.Unlock()
	return strings.ToValidUTF8(string(b.data), "�")
}
func runOutput(ctx context.Context, timeout time.Duration, name string, args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.WaitDelay = 2 * time.Second
	out := &boundedOutput{max: 256 * 1024}
	cmd.Stdout = out
	cmd.Stderr = out
	job, err := startManaged(cmd)
	if err != nil {
		return "", err
	}
	defer job.close()
	err = cmd.Wait()
	if ctx.Err() != nil {
		return out.String(), ctx.Err()
	}
	return out.String(), err
}
