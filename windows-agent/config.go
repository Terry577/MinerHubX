package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
)

const version = "1.2.0-windows.1"

type Config struct {
	Server      string `json:"server"`
	FarmKey     string `json:"farm_key"`
	RigID       string `json:"rig_id"`
	MinerPath   string `json:"miner_path"`
	LDMinerPath string `json:"ldminer_path"`
	WildRigPath string `json:"wildrig_path"`
	NvidiaSMI   string `json:"nvidia_smi"`
	APIPort     int    `json:"api_port"`
	Interval    int    `json:"interval"`
	AllowShell  bool   `json:"allow_shell"`
	AllowPower  bool   `json:"allow_power"`
	base        string
}

func defaultConfigPath() string {
	root := os.Getenv("ProgramData")
	if root == "" {
		root = `C:\ProgramData`
	}
	return filepath.Join(root, "MinerHubX", "agent.json")
}

func loadConfig(path string) (Config, error) {
	c := Config{APIPort: 21550, Interval: 10, AllowShell: true, AllowPower: true}
	b, err := os.ReadFile(path)
	if err != nil {
		return c, err
	}
	err = json.Unmarshal(bytes.TrimPrefix(b, []byte{0xef, 0xbb, 0xbf}), &c)
	if err != nil {
		return c, fmt.Errorf("invalid agent.json: %w", err)
	}
	c.base, err = filepath.Abs(filepath.Dir(path))
	if err != nil {
		return c, err
	}
	c.Server = strings.TrimRight(strings.TrimSpace(c.Server), "/")
	u, err := url.Parse(c.Server)
	if err != nil || u.Hostname() == "" || (u.Scheme != "https" && u.Scheme != "http") || u.User != nil || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") {
		return c, errors.New("server must be an http(s) origin without the dashboard entrance suffix")
	}
	if strings.TrimSpace(c.FarmKey) == "" {
		return c, errors.New("farm_key is required")
	}
	if c.RigID == "" {
		c.RigID, _ = os.Hostname()
	}
	if !regexp.MustCompile(`^[A-Za-z0-9_.-]{1,64}$`).MatchString(c.RigID) {
		return c, errors.New("rig_id must contain 1-64 letters, digits, _, - or .")
	}
	if c.APIPort < 1 || c.APIPort > 65535 || c.Interval < 2 || c.Interval > 30 {
		return c, errors.New("api_port must be 1-65535; interval must be 2-30 seconds")
	}
	paths := []*string{&c.MinerPath, &c.LDMinerPath, &c.WildRigPath}
	defaults := []string{`miners\srbminer\SRBMiner-MULTI.exe`, `miners\ldminer\ldminer.exe`, `miners\wildrig\wildrig-multi.exe`}
	for i, p := range paths {
		if *p == "" {
			*p = defaults[i]
		}
		if !filepath.IsAbs(*p) {
			*p = filepath.Join(c.base, *p)
		}
	}
	if c.NvidiaSMI == "" {
		c.NvidiaSMI = findNvidiaSMI()
	}
	return c, nil
}

type Flight struct {
	Miner     string `json:"miner"`
	Algorithm string `json:"algorithm"`
	Pool      string `json:"pool"`
	Wallet    string `json:"wallet"`
	Worker    string `json:"worker"`
	Password  string `json:"password"`
	TLS       any    `json:"tls"`
	TLSCert   string `json:"tls_cert"`
	Extra     string `json:"extra"`
}
type OC struct {
	CClock  string `json:"cclock"`
	MClock  string `json:"mclock"`
	COffset string `json:"coffset"`
	MOffset string `json:"moffset"`
	PLimit  string `json:"plimit"`
	Fan     string `json:"fan"`
	Reset   any    `json:"reset"`
	Extra   string `json:"extra"`
}
type Watchdog struct {
	TempCrit    float64 `json:"temp_crit"`
	TempResume  float64 `json:"temp_resume"`
	ZeroMin     float64 `json:"zero_min"`
	MaxRestarts int     `json:"max_restarts"`
	Reboot      bool    `json:"reboot"`
}
type RigConfig struct {
	Desired  string   `json:"desired"`
	Flight   *Flight  `json:"flight"`
	OC       *OC      `json:"oc"`
	NextWake int64    `json:"next_wake"`
	Watchdog Watchdog `json:"watchdog"`
}

func (c *RigConfig) UnmarshalJSON(b []byte) error {
	type plain RigConfig
	v := plain{Watchdog: Watchdog{TempCrit: 85, TempResume: 70, ZeroMin: 10, MaxRestarts: 3}}
	if err := json.Unmarshal(b, &v); err != nil {
		return err
	}
	if v.Watchdog.TempCrit <= 0 || v.Watchdog.TempResume <= 0 || v.Watchdog.TempResume >= v.Watchdog.TempCrit || v.Watchdog.ZeroMin < 0 || v.Watchdog.MaxRestarts < 1 {
		return errors.New("invalid watchdog configuration")
	}
	*c = RigConfig(v)
	return nil
}

type Command struct {
	ID     int64          `json:"id"`
	Action string         `json:"action"`
	Args   map[string]any `json:"args"`
}
type Receipt struct {
	Command Command `json:"command"`
	Phase   string  `json:"phase"`
	OK      bool    `json:"ok"`
	Result  string  `json:"result"`
}
type State struct {
	Binding  string     `json:"binding"`
	Config   *RigConfig `json:"cfg"`
	Commands []Receipt  `json:"commands"`
	Reboots  []int64    `json:"wd_reboots"`
}
type Store struct {
	sync.Mutex
	path  string
	state State
}

func openStore(c Config) (*Store, error) {
	h := sha256.Sum256([]byte(c.Server + "\x00" + c.RigID + "\x00" + c.FarmKey))
	s := &Store{path: filepath.Join(c.base, "state.json"), state: State{Binding: hex.EncodeToString(h[:])}}
	b, err := os.ReadFile(s.path)
	if errors.Is(err, os.ErrNotExist) {
		return s, nil
	}
	if err != nil {
		return nil, err
	}
	var old State
	if err := json.Unmarshal(b, &old); err != nil {
		return nil, fmt.Errorf("state.json is corrupt; restore or rename it before starting: %w", err)
	}
	if old.Binding == s.state.Binding {
		s.state = old
	}
	// A command interrupted by a crash may have had side effects. Never replay it.
	for i := range s.state.Commands {
		r := &s.state.Commands[i]
		if r.Phase == "running" {
			r.Phase, r.OK, r.Result = "done", false, "Agent interrupted during execution; command was not replayed"
		}
	}
	return s, s.saveLocked()
}
func writeJSON(path string, v any) error {
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(path), ".state-*.tmp")
	if err != nil {
		return err
	}
	name := f.Name()
	defer os.Remove(name)
	if err = f.Chmod(0600); err == nil {
		_, err = f.Write(b)
	}
	if err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(name, path)
}
func (s *Store) saveLocked() error { return writeJSON(s.path, s.state) }
func (s *Store) cfg() *RigConfig   { s.Lock(); defer s.Unlock(); return s.state.Config }

// Update config and journal received commands before any command is executed.
func (s *Store) receive(cfg *RigConfig, cmds []Command) error {
	s.Lock()
	defer s.Unlock()
	old := s.state
	s.state.Commands = append([]Receipt(nil), old.Commands...)
	if cfg != nil {
		s.state.Config = cfg
	}
	for _, c := range cmds {
		if c.ID <= 0 {
			continue
		}
		found := false
		for _, r := range s.state.Commands {
			if r.Command.ID == c.ID {
				found = true
				break
			}
		}
		if !found {
			s.state.Commands = append(s.state.Commands, Receipt{Command: c, Phase: "pending"})
		}
	}
	// Retain recent acknowledged IDs for duplicate suppression, and all unfinished work.
	if len(s.state.Commands) > 256 {
		kept := []Receipt{}
		for i, r := range s.state.Commands {
			if r.Phase != "acked" || i >= len(s.state.Commands)-128 {
				kept = append(kept, r)
			}
		}
		s.state.Commands = kept
	}
	if err := s.saveLocked(); err != nil {
		s.state = old
		return err
	}
	return nil
}

func (s *Store) phase(id int64, phase string, ok bool, result string) error {
	s.Lock()
	defer s.Unlock()
	for i := range s.state.Commands {
		if s.state.Commands[i].Command.ID == id {
			old := s.state.Commands[i]
			s.state.Commands[i].Phase, s.state.Commands[i].OK, s.state.Commands[i].Result = phase, ok, limitText(result, 58000)
			if err := s.saveLocked(); err != nil {
				s.state.Commands[i] = old
				return err
			}
			return nil
		}
	}
	return errors.New("command missing from journal")
}
func (s *Store) receipts(phase string) []Receipt {
	s.Lock()
	defer s.Unlock()
	var out []Receipt
	for _, r := range s.state.Commands {
		if r.Phase == phase {
			out = append(out, r)
		}
	}
	return out
}
