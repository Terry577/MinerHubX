package main

import (
	"context"
	"encoding/json"
	"fmt"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

type Agent struct {
	cfg             Config
	api             *API
	store           *Store
	miner           *Miner
	mu              sync.Mutex
	events          []Event
	restart         atomic.Bool
	powering        atomic.Bool
	tempHold        bool
	bootGPUs        int
	zeroSince       time.Time
	restarts        []time.Time
	lostWarned      bool
	dropWarned      bool
	flightWarned    bool
	wakeWarned      int64
	lastConfigError string
}

func (a *Agent) event(level, msg string) {
	agentLog.Printf("[%s] %s", level, msg)
	a.mu.Lock()
	defer a.mu.Unlock()
	a.events = append(a.events, Event{level, msg})
	if len(a.events) > 200 {
		a.events = a.events[len(a.events)-200:]
	}
}
func runAgent(ctx context.Context, c Config) error {
	unlock, err := lockInstance(c.base)
	if err != nil {
		return err
	}
	defer unlock()
	s, err := openStore(c)
	if err != nil {
		return err
	}
	a := &Agent{cfg: c, api: newAPI(c), store: s, miner: &Miner{logPath: filepath.Join(c.base, "logs", "miner.log")}}
	defer a.miner.stop()
	a.event("info", "MinerHubX Windows agent "+version+" started; rig="+c.RigID)
	workerDone := make(chan struct{})
	go func() { defer close(workerDone); a.commandLoop(ctx) }()
	defer func() {
		select {
		case <-workerDone:
		case <-time.After(5 * time.Second):
		}
	}()
	timer := time.NewTimer(0)
	defer timer.Stop()
	fails := 0
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-timer.C:
			start := time.Now()
			gpus, gerr, lost := gpuStats(ctx, c)
			running, started := a.miner.status()
			var raw map[string]any
			if running {
				raw = minerAPI(ctx, c.APIPort)
			}
			cfg := s.cfg()
			p := parseMetrics(raw, kind(cfg) == "wildrig", func() string {
				if running {
					return freshMinerLog(a.miner.logPath)
				}
				return ""
			}())
			if cfg != nil && cfg.Flight != nil {
				p.Algo = first(p.Algo, cfg.Flight.Algorithm)
				p.Pool = first(p.Pool, cfg.Flight.Pool)
			}
			mergeHashrate(gpus, p)
			// Temperature protection must run even while the backend is unreachable.
			a.reconcile(ctx, cfg, gpus, lost, gerr, p)
			running, started = a.miner.status()
			uptime := int64(0)
			if running {
				uptime = int64(time.Since(started).Seconds())
			}
			stats := map[string]any{"ts": time.Now().Unix(), "gpu_error": gerr, "temp_hold": a.tempHold, "gpus": gpus, "miner": map[string]any{"running": running, "uptime": uptime, "algo": p.Algo, "pool": p.Pool, "version": p.Version, "hs_total": p.Total, "accepted": p.Accepted, "rejected": p.Rejected, "api_ok": raw != nil}}
			a.mu.Lock()
			events := append([]Event(nil), a.events[:min(50, len(a.events))]...)
			a.mu.Unlock()
			info := systemInfo(c)
			if len(gpus) > 0 {
				info["driver"] = gpus[0]["driver"]
			}
			resp, err := a.api.report(ctx, Report{c.RigID, info, stats, events})
			if err == nil {
				if err = s.receive(resp.Config, resp.Commands); err != nil {
					a.event("error", "Cannot persist backend configuration/commands: "+err.Error())
				} else {
					a.mu.Lock()
					a.events = a.events[min(len(events), len(a.events)):]
					a.mu.Unlock()
					if fails > 0 {
						agentLog.Print("Backend connection restored")
					}
					fails = 0
					a.reconcile(ctx, s.cfg(), gpus, lost, gerr, p)
				}
			} else {
				fails++
				if fails == 1 || fails%30 == 0 {
					agentLog.Printf("Report failed (%d): %v; continuing cached configuration", fails, err)
				}
			}
			timer.Reset(max(time.Second, time.Duration(c.Interval)*time.Second-time.Since(start)))
		}
	}
}

func (a *Agent) reconcile(ctx context.Context, c *RigConfig, gpus []GPU, lost bool, gerr string, p Metrics) {
	if c == nil || ctx.Err() != nil || a.powering.Load() {
		return
	}
	wd := c.Watchdog
	now := time.Now()
	n := len(gpus)
	if a.bootGPUs == 0 && n > 0 {
		a.bootGPUs = n
	}
	if lost && !a.lostWarned {
		a.lostWarned = true
		a.event("error", "GPU/driver failure: "+gerr)
		if wd.Reboot {
			a.watchdogPower(ctx)
		}
	}
	if !lost && n > 0 {
		a.lostWarned = false
	}
	if a.bootGPUs > 0 && n < a.bootGPUs && !a.dropWarned {
		a.dropWarned = true
		a.event("warn", fmt.Sprintf("GPU count fell from %d to %d", a.bootGPUs, n))
	}
	if n >= a.bootGPUs {
		a.dropWarned = false
	}
	tmax := 0.0
	for _, g := range gpus {
		tmax = max(tmax, value(g["temp"]))
	}
	if tmax >= wd.TempCrit && !a.tempHold {
		a.tempHold = true
		a.miner.stop()
		a.event("error", fmt.Sprintf("Temperature protection: %.0f C; mining stopped", tmax))
	}
	if a.tempHold && tmax > 0 && tmax < wd.TempResume && n >= a.bootGPUs {
		a.tempHold = false
		a.event("info", "Temperature recovered; mining may resume")
	}
	if c.NextWake > 0 && c.NextWake != a.wakeWarned {
		a.wakeWarned = c.NextWake
		a.event("warn", "Windows RTC power-on is unsupported; scheduled power-on requires WOL from another online rig and firmware support")
	}
	args, err := buildArgs(a.cfg, c, max(n, a.bootGPUs))
	if err != nil {
		if a.lastConfigError != err.Error() {
			a.event("error", err.Error())
			a.lastConfigError = err.Error()
		}
		a.miner.stop()
		return
	}
	a.lastConfigError = ""
	want := c.Desired == "mining" && args != nil && !a.tempHold
	if c.Desired == "mining" && args == nil && !a.flightWarned {
		a.event("warn", "Mining requested but no complete flight sheet is assigned")
		a.flightWarned = true
	}
	if args != nil {
		a.flightWarned = false
	}
	if !want {
		a.miner.stop()
		a.zeroSince = time.Time{}
		return
	}
	if a.powering.Load() {
		return
	}
	running, started := a.miner.status()
	if running && (a.miner.changed(minerBinary(a.cfg, c), args, ocSignature(c)) || a.restart.Swap(false)) {
		a.miner.stop()
		a.zeroSince = time.Time{}
		running = false
		a.event("info", "Restarting miner to apply configuration/command")
	}
	if !running {
		a.restart.Store(false)
		if err := a.miner.start(ctx, a.cfg, c, args, n); err != nil {
			a.event("error", err.Error())
		}
		a.zeroSince = time.Time{}
		return
	}
	if time.Since(started) > 3*time.Minute && wd.ZeroMin > 0 {
		if value(p.Total) > 0 {
			a.zeroSince = time.Time{}
			return
		}
		if a.zeroSince.IsZero() {
			a.zeroSince = now
			return
		}
		if now.Sub(a.zeroSince) > time.Duration(wd.ZeroMin*float64(time.Minute)) {
			a.zeroSince = time.Time{}
			var recent []time.Time
			for _, t := range a.restarts {
				if now.Sub(t) < time.Hour {
					recent = append(recent, t)
				}
			}
			a.restarts = append(recent, now)
			if len(a.restarts) >= wd.MaxRestarts && wd.Reboot && a.watchdogPower(ctx) {
				return
			}
			a.event("warn", "Zero-hashrate watchdog restarting miner")
			a.miner.stop()
			if err := a.miner.start(ctx, a.cfg, c, args, n); err != nil {
				a.event("error", err.Error())
			}
		}
	}
}
func (a *Agent) watchdogPower(ctx context.Context) bool {
	if !a.cfg.AllowPower || a.powering.Load() {
		return false
	}
	s := a.store
	s.Lock()
	now := time.Now()
	var recent []int64
	for _, t := range s.state.Reboots {
		if time.Unix(t, 0).In(time.Local).Format("2006-01-02") == now.Format("2006-01-02") {
			recent = append(recent, t)
		}
	}
	if len(recent) >= 3 {
		s.Unlock()
		return false
	}
	old := s.state.Reboots
	s.state.Reboots = append(recent, now.Unix())
	err := s.saveLocked()
	if err != nil {
		s.state.Reboots = old
	}
	s.Unlock()
	if err != nil {
		a.event("error", "Cannot persist watchdog reboot budget: "+err.Error())
		return false
	}
	a.powering.Store(true)
	a.miner.stop()
	a.event("error", "Watchdog requesting Windows restart")
	if _, err := systemPower(ctx, "reboot"); err != nil {
		a.powering.Store(false)
		a.event("error", "Windows restart failed: "+err.Error())
		return false
	}
	return true
}
func (a *Agent) commandLoop(ctx context.Context) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			for _, r := range a.store.receipts("pending") {
				if ctx.Err() != nil {
					return
				}
				if err := a.store.phase(r.Command.ID, "running", false, ""); err != nil {
					agentLog.Print(err)
					break
				}
				ok, result := a.execute(ctx, r.Command)
				if err := a.store.phase(r.Command.ID, "done", ok, result); err != nil {
					agentLog.Print(err)
					return
				}
			}
			for i, r := range a.store.receipts("done") {
				if i >= 4 || ctx.Err() != nil {
					break
				}
				if err := a.api.ack(ctx, r); err != nil {
					agentLog.Printf("Acknowledgment pending for command %d: %v", r.Command.ID, err)
					break
				}
				if err := a.store.phase(r.Command.ID, "acked", r.OK, r.Result); err != nil {
					agentLog.Print(err)
					break
				}
			}
		}
	}
}
func (a *Agent) execute(ctx context.Context, c Command) (bool, string) {
	str := func(k string) string {
		if c.Args[k] == nil {
			return ""
		}
		return fmt.Sprint(c.Args[k])
	}
	switch c.Action {
	case "restart_miner":
		a.restart.Store(true)
		return true, "Miner restart scheduled"
	case "get_log":
		lines := 200
		if n := int(value(c.Args["lines"])); n > 0 {
			lines = n
		}
		raw := minerAPI(ctx, a.cfg.APIPort)
		var api any = raw
		if b, _ := json.Marshal(raw); len(b) > 20000 {
			api = map[string]any{"truncated": true, "message": "Miner API response exceeds the command result budget"}
		}
		j := map[string]any{"log": tail(a.miner.logPath, lines), "api": api}
		b, err := json.Marshal(j)
		if err != nil {
			return false, err.Error()
		}
		for len(b) > 56000 {
			text := j["log"].(string)
			j["log"] = limitText(text, len(text)/2)
			b, _ = json.Marshal(j)
		}
		return true, string(b)
	case "shell":
		if !a.cfg.AllowShell {
			return false, "Remote PowerShell is disabled by allow_shell"
		}
		if strings.TrimSpace(str("cmd")) == "" {
			return false, "Empty command"
		}
		timeout := int(value(c.Args["timeout"]))
		if timeout <= 0 {
			timeout = 120
		}
		timeout = max(1, min(300, timeout))
		out, err := runOutput(ctx, time.Duration(timeout)*time.Second, powershellPath(), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); & { "+str("cmd")+" }")
		if err != nil {
			return false, limitText(out+"\n["+err.Error()+"]", 58000)
		}
		return true, limitText(out, 58000)
	case "wol":
		brd, _ := networkInfo(a.cfg.Server)["brd"].(string)
		if err := sendWOL(str("mac"), brd); err != nil {
			return false, err.Error()
		}
		return true, "WOL packet sent to " + str("mac")
	case "reboot", "shutdown":
		if !a.cfg.AllowPower {
			return false, "Remote power control is disabled by allow_power"
		}
		if !a.powering.CompareAndSwap(false, true) {
			return false, "A power operation is already pending"
		}
		a.miner.stop()
		out, err := systemPower(ctx, c.Action)
		if err != nil {
			a.powering.Store(false)
			return false, out + "\n" + err.Error()
		}
		msg := "Windows " + c.Action + " scheduled in 5 seconds"
		if value(c.Args["wake_at"]) > 0 {
			msg += "; Windows RTC power-on is unsupported; use WOL"
		}
		return true, msg
	default:
		return false, "Unsupported command: " + c.Action
	}
}
