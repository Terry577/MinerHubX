package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"
)

func TestMain(m *testing.M) {
	if os.Getenv("MINERHUB_TEST_HELPER") == "1" {
		for _, arg := range os.Args[1:] {
			if strings.HasPrefix(arg, "--query-gpu=") {
				fmt.Println("0, NVIDIA GeForce RTX 4090, 00000000:01:00.0, 55, 65, 210.5, 300, 1800, 10501, 99, 24564")
				os.Exit(0)
			}
		}
		if p := os.Getenv("MINERHUB_TEST_STARTS"); p != "" {
			f, e := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
			if e == nil {
				fmt.Fprintln(f, "start")
				f.Close()
			}
		}
		port := "21550"
		for i, arg := range os.Args {
			if arg == "--api-port" && i+1 < len(os.Args) {
				port = os.Args[i+1]
			}
		}
		fmt.Println("fake miner started")
		http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			fmt.Fprint(w, `{"miner_version":"fixture","algorithms":[{"name":"pearlhash","hashrate":{"gpu":{"total":4200,"gpu0":4200}},"shares":{"accepted":12,"rejected":0},"pool":{"url":"pool.invalid:1234"}}],"gpu_devices":[{"id":0,"bus_id":1}]}`)
		})
		if e := http.ListenAndServe("127.0.0.1:"+port, nil); e != nil {
			fmt.Fprintln(os.Stderr, e)
			os.Exit(2)
		}
		os.Exit(0)
	}
	os.Exit(m.Run())
}
func testCfg(t *testing.T) Config {
	t.Helper()
	return Config{Server: "http://127.0.0.1:8800", FarmKey: "test-only-key", RigID: "win-fixture", APIPort: 21550, Interval: 2, AllowShell: true, base: t.TempDir()}
}
func rigCfg(t *testing.T, body string) *RigConfig {
	t.Helper()
	var c RigConfig
	if e := json.Unmarshal([]byte(body), &c); e != nil {
		t.Fatal(e)
	}
	return &c
}

func TestConfigValidation(t *testing.T) {
	for _, server := range []string{"http://host/entrance", "file:///local", "https://user:pass@host", "https://host?key=x", "https://host#fragment"} {
		t.Run(server, func(t *testing.T) {
			p := filepath.Join(t.TempDir(), "agent.json")
			_ = writeJSON(p, map[string]any{"server": server, "farm_key": "test"})
			if _, e := loadConfig(p); e == nil {
				t.Fatal("accepted invalid origin")
			}
		})
	}
	p := filepath.Join(t.TempDir(), "agent.json")
	b := append([]byte{0xef, 0xbb, 0xbf}, []byte(`{"server":"https://miner.example.com/","farm_key":"test","rig_id":"win-01","miner_path":"miners\\srb.exe"}`)...)
	_ = os.WriteFile(p, b, 0600)
	c, e := loadConfig(p)
	if e != nil {
		t.Fatal(e)
	}
	if c.Interval != 10 || c.Server != "https://miner.example.com" || !filepath.IsAbs(c.MinerPath) {
		t.Fatalf("bad defaults: %+v", c)
	}
}
func TestArgsAndOC(t *testing.T) {
	c := testCfg(t)
	c.RigID = "win-01"
	r := rigCfg(t, `{"desired":"mining","flight":{"algorithm":"pearlhash","pool":"pool.invalid:1234","wallet":"wallet.%RIG%","worker":"%RIG%","tls":1,"extra":"--label 'two words' --path \"C:\\Miner Files\\data\""},"oc":{"cclock":"1500 1600","fan":"70","reset":1}}`)
	a, e := buildArgs(c, r, 3)
	if e != nil {
		t.Fatal(e)
	}
	joined := strings.Join(a, "|")
	for _, want := range []string{"wallet.win-01", "--tls|true", "--gpu-cclock0|1500,1600,1600", "--gpu-fan0|70,70,70", "--label|two words", `--path|C:\Miner Files\data`} {
		if !strings.Contains(joined, want) {
			t.Errorf("missing %q in %q", want, joined)
		}
	}
	r.Flight.Miner = "wildrig"
	a, e = buildArgs(c, r, 1)
	if e != nil || !strings.Contains(strings.Join(a, "|"), "--url|stratum+ssl://pool.invalid:1234") {
		t.Fatalf("wildrig args: %v %v", a, e)
	}
	if _, e := splitArgs(`--bad "unclosed`); e == nil {
		t.Fatal("accepted bad quotes")
	}
	p, e := splitArgs(`--label "" ; & $HOME`)
	if e != nil || !reflect.DeepEqual(p, []string{"--label", "", ";", "&", "$HOME"}) {
		t.Fatalf("unexpected argv: %q %v", p, e)
	}
}
func TestTelemetryAndBusMapping(t *testing.T) {
	g := parseGPUs("0, NVIDIA GeForce RTX 4090, 00000000:02:00.0, 55, [N/A], 210.5, 300, 1800, 10501, 99, 24564\n1, NVIDIA RTX A4000, 00000000:01:00.0, N/A, 40, 100, 140, 1200, 7000, 98, 16384\n")
	if len(g) != 2 || g[0]["fan"] != nil || g[1]["temp"] != nil {
		t.Fatalf("GPU parse: %#v", g)
	}
	var j map[string]any
	_ = json.Unmarshal([]byte(`{"algorithms":[{"name":"pearlhash","hashrate":{"gpu":{"total":300,"gpu0":{"now":100},"gpu1":200}},"shares":{"accepted":7,"rejected":0}}],"gpu_devices":[{"id":0,"bus_id":1},{"id":1,"bus_id":2}]}`), &j)
	p := parseMetrics(j, false, "")
	mergeHashrate(g, p)
	if value(g[0]["hs"]) != 200 || value(g[1]["hs"]) != 100 || value(p.Total) != 300 || p.Rejected != float64(0) {
		t.Fatalf("wrong metrics: %+v %#v", p, g)
	}
	p = parseMetrics(nil, true, "Statistics\n #1 RTX 4090 2.5 MH/s\n 10s: 2.5 MH/s\n Accepted: 8 Rejected: 1\n")
	if value(p.Total) != 2.5e6 || p.GPU[0] != 2.5e6 || value(p.Accepted) != 8 {
		t.Fatalf("wildrig log: %+v", p)
	}
	p = parseMetrics(nil, true, "Statistics\n10s: 99 MH/s\nMinerHubX starting wildrig\n")
	if p.Total != nil {
		t.Fatal("used stale hashrate from previous run")
	}
}
func TestProtocolAuthenticationAndRedirect(t *testing.T) {
	var received Report
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Farm-Key") != "test-only-key" || r.Method != "POST" {
			t.Error("bad auth/method")
		}
		_ = json.NewDecoder(r.Body).Decode(&received)
		fmt.Fprint(w, `{"ok":true,"cfg":{"desired":"stopped"},"commands":[]}`)
	}))
	defer backend.Close()
	c := testCfg(t)
	c.Server = backend.URL
	a := newAPI(c)
	if _, e := a.report(context.Background(), Report{RigID: c.RigID}); e != nil {
		t.Fatal(e)
	}
	if received.RigID != c.RigID {
		t.Fatal("bad payload")
	}
	leaked := false
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { leaked = true }))
	defer target.Close()
	redirect := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusTemporaryRedirect)
	}))
	defer redirect.Close()
	c.Server = redirect.URL
	if _, e := newAPI(c).report(context.Background(), Report{}); e == nil || leaked {
		t.Fatal("followed redirect or accepted redirect response")
	}
}
func TestJournalRecoveryAndFarmBinding(t *testing.T) {
	c := testCfg(t)
	s, e := openStore(c)
	if e != nil {
		t.Fatal(e)
	}
	cmds := []Command{{ID: 1, Action: "shell"}, {ID: 2, Action: "get_log"}}
	if e = s.receive(rigCfg(t, `{"desired":"mining"}`), cmds); e != nil {
		t.Fatal(e)
	}
	_ = s.phase(1, "running", false, "")
	s, e = openStore(c)
	if e != nil {
		t.Fatal(e)
	}
	if len(s.receipts("done")) != 1 || len(s.receipts("pending")) != 1 {
		t.Fatal("did not recover interrupted command without replay")
	}
	_ = s.receive(nil, cmds)
	if len(s.state.Commands) != 2 {
		t.Fatal("duplicate commands journaled")
	}
	c.FarmKey = "another-farm"
	s, e = openStore(c)
	if e != nil {
		t.Fatal(e)
	}
	if s.cfg() != nil || len(s.state.Commands) != 0 {
		t.Fatal("reused old farm state")
	}
}
func TestJobTimeoutAndSingleInstance(t *testing.T) {
	c := testCfg(t)
	release, e := lockInstance(c.base)
	if e != nil {
		t.Fatal(e)
	}
	defer release()
	if unlock, e := lockInstance(c.base); e == nil {
		unlock()
		t.Fatal("second instance acquired lock")
	}
	start := time.Now()
	_, e = runOutput(context.Background(), 300*time.Millisecond, powershellPath(), "-NoProfile", "-NonInteractive", "-Command", "Start-Sleep -Seconds 30")
	if e == nil || time.Since(start) > 5*time.Second {
		t.Fatalf("timeout not bounded: %v %v", e, time.Since(start))
	}
}

func TestJobTerminatesDescendants(t *testing.T) {
	ps := strings.ReplaceAll(powershellPath(), "'", "''")
	script := "$child = Start-Process -WindowStyle Hidden -FilePath '" + ps + "' -PassThru -ArgumentList '-NoProfile','-NonInteractive','-Command','Start-Sleep -Seconds 30'; Write-Output $child.Id; Start-Sleep -Seconds 30"
	out, err := runOutput(context.Background(), 1500*time.Millisecond, powershellPath(), "-NoProfile", "-NonInteractive", "-Command", script)
	if err == nil {
		t.Fatal("expected timeout")
	}
	pid := int(value(strings.TrimSpace(out)))
	if pid <= 0 {
		t.Fatalf("child PID missing: %q %v", out, err)
	}
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err == nil {
		defer windows.CloseHandle(h)
		status, e := windows.WaitForSingleObject(h, 3000)
		if e != nil || status != windows.WAIT_OBJECT_0 {
			t.Fatalf("descendant survived job close: pid %d, status %d, %v", pid, status, e)
		}
	}
}

func TestWindowsServiceLifecycle(t *testing.T) {
	t.Setenv("MINERHUB_TEST_HELPER", "1")
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, `{"ok":true,"cfg":{"desired":"stopped"}}`) }))
	defer backend.Close()
	p := filepath.Join(t.TempDir(), "agent.json")
	if err := writeJSON(p, map[string]any{"server": backend.URL, "farm_key": "test", "rig_id": "service-test", "nvidia_smi": os.Args[0]}); err != nil {
		t.Fatal(err)
	}
	requests := make(chan svc.ChangeRequest)
	statuses := make(chan svc.Status, 4)
	done := make(chan uint32, 1)
	go func() { _, code := (&serviceHandler{configPath: p}).Execute(nil, requests, statuses); done <- code }()
	getStatus := func() svc.Status {
		t.Helper()
		select {
		case s := <-statuses:
			return s
		case <-time.After(10 * time.Second):
			t.Fatal("service status timed out")
			return svc.Status{}
		}
	}
	if getStatus().State != svc.StartPending || getStatus().State != svc.Running {
		t.Fatal("bad service startup state")
	}
	requests <- svc.ChangeRequest{Cmd: svc.Interrogate}
	if getStatus().State != svc.Running {
		t.Fatal("interrogate failed")
	}
	requests <- svc.ChangeRequest{Cmd: svc.Stop}
	if getStatus().State != svc.StopPending {
		t.Fatal("bad service stop state")
	}
	select {
	case code := <-done:
		if code != 0 {
			t.Fatalf("service exit code: %d", code)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("service failed to stop")
	}
}
func TestTemperatureProtection(t *testing.T) {
	c := testCfg(t)
	s, e := openStore(c)
	if e != nil {
		t.Fatal(e)
	}
	a := Agent{cfg: c, store: s, miner: &Miner{}}
	r := rigCfg(t, `{"desired":"stopped"}`)
	a.reconcile(context.Background(), r, []GPU{{"temp": 90}}, false, "", Metrics{})
	if !a.tempHold {
		t.Fatal("did not hold hot GPU")
	}
	a.reconcile(context.Background(), r, nil, false, "", Metrics{})
	if !a.tempHold {
		t.Fatal("resumed without temperature readings")
	}
	a.reconcile(context.Background(), r, []GPU{{"temp": 60}}, false, "", Metrics{})
	if a.tempHold {
		t.Fatal("did not resume after cooling")
	}
}
func TestShellAndPowerPolicies(t *testing.T) {
	a := Agent{cfg: Config{}, miner: &Miner{}}
	for _, action := range []string{"shell", "reboot", "shutdown", "unknown"} {
		ok, _ := a.execute(context.Background(), Command{Action: action, Args: map[string]any{"cmd": "echo should-not-run"}})
		if ok {
			t.Fatal("unexpected allowed command:", action)
		}
	}
	a.cfg.AllowShell = true
	ok, out := a.execute(context.Background(), Command{Action: "shell", Args: map[string]any{"cmd": "Write-Output 'Windows 联调'"}})
	if !ok || !strings.Contains(out, "Windows 联调") {
		t.Fatalf("PowerShell UTF-8 output: %v %q", ok, out)
	}
}

func freePort(t *testing.T) int {
	t.Helper()
	l, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	p := l.Addr().(*net.TCPAddr).Port
	l.Close()
	return p
}

// The fixture starts the actual Python server and an isolated DB, with test-only control routes.
func TestRealBackendIntegration(t *testing.T) {
	python := os.Getenv("MINERHUB_TEST_PYTHON")
	if python == "" {
		t.Skip("set MINERHUB_TEST_PYTHON to a Python 3.10+ executable")
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	meta := filepath.Join(t.TempDir(), "backend.json")
	cmd := exec.CommandContext(ctx, python, "../tests/windows_agent_backend.py", meta)
	var logs boundedOutput
	logs.max = 256 * 1024
	cmd.Stdout = &logs
	cmd.Stderr = &logs
	job, e := startManaged(cmd)
	if e != nil {
		t.Fatal(e)
	}
	defer func() { job.close(); _ = cmd.Wait() }()
	var endpoint struct {
		URL string `json:"url"`
		Key string `json:"key"`
	}
	waitFor(t, 10*time.Second, func() bool { b, e := os.ReadFile(meta); return e == nil && json.Unmarshal(b, &endpoint) == nil }, func() string { return logs.String() })
	request := func(path string, body any) map[string]any {
		t.Helper()
		if body == nil {
			body = map[string]any{}
		}
		b, _ := json.Marshal(body)
		r, e := http.Post(endpoint.URL+"/__test__/"+path, "application/json", strings.NewReader(string(b)))
		if e != nil {
			t.Fatalf("%v\n%s", e, logs.String())
		}
		defer r.Body.Close()
		var v map[string]any
		if e = json.NewDecoder(r.Body).Decode(&v); e != nil {
			t.Fatal(e)
		}
		return v
	}
	t.Setenv("MINERHUB_TEST_HELPER", "1")
	starts := filepath.Join(t.TempDir(), "starts.txt")
	t.Setenv("MINERHUB_TEST_STARTS", starts)
	c := testCfg(t)
	c.Server, c.FarmKey, c.MinerPath, c.NvidiaSMI, c.APIPort = endpoint.URL, endpoint.Key, os.Args[0], os.Args[0], freePort(t)
	agentCtx, stop := context.WithCancel(ctx)
	done := make(chan error, 1)
	go func() { done <- runAgent(agentCtx, c) }()
	defer func() {
		stop()
		select {
		case e := <-done:
			if e != nil {
				t.Error(e)
			}
		case <-time.After(15 * time.Second):
			t.Error("agent did not stop")
		}
	}()
	waitFor(t, 12*time.Second, func() bool { return request("state", nil)["rig"] != nil }, nil)
	request("config", map[string]any{"desired": "mining"})
	waitFor(t, 15*time.Second, func() bool {
		s := request("state", nil)
		return value(obj(obj(s["stats"])["miner"])["hs_total"]) == 4200
	}, nil)
	stats := obj(request("state", nil)["stats"])
	if len(arr(stats["gpus"])) != 1 {
		t.Fatal("missing GPU stats in actual backend")
	}
	// A failed acknowledgment must be retried without repeating the command's side effect.
	request("ack_failure", map[string]any{"enabled": true})
	marker := filepath.Join(c.base, "shell-executions.txt")
	script := "Add-Content -LiteralPath '" + strings.ReplaceAll(marker, "'", "''") + "' -Value 'executed'; Write-Output 'backend-roundtrip'"
	cmdResult := request("command", map[string]any{"action": "shell", "args": map[string]any{"cmd": script}})
	id := value(cmdResult["id"])
	waitFor(t, 12*time.Second, func() bool {
		b, e := os.ReadFile(filepath.Join(c.base, "state.json"))
		var st State
		if e != nil || json.Unmarshal(b, &st) != nil {
			return false
		}
		for _, r := range st.Commands {
			if float64(r.Command.ID) == id {
				return r.Phase == "done" && r.OK
			}
		}
		return false
	}, nil)
	time.Sleep(1200 * time.Millisecond)
	request("ack_failure", map[string]any{"enabled": false})
	waitFor(t, 12*time.Second, func() bool {
		for _, v := range arr(request("state", nil)["commands"]) {
			m := obj(v)
			if value(m["id"]) == id {
				return m["status"] == "done" && strings.Contains(fmt.Sprint(m["result"]), "backend-roundtrip")
			}
		}
		return false
	}, nil)
	if b, e := os.ReadFile(marker); e != nil || strings.Count(string(b), "executed") != 1 {
		t.Fatalf("command side effect repeated or missing: %q %v", b, e)
	}
	request("command", map[string]any{"action": "get_log", "args": map[string]any{"lines": 50}})
	waitFor(t, 12*time.Second, func() bool {
		for _, v := range arr(request("state", nil)["commands"]) {
			m := obj(v)
			if m["action"] == "get_log" && m["status"] == "done" {
				var result map[string]any
				return json.Unmarshal([]byte(fmt.Sprint(m["result"])), &result) == nil && strings.Contains(fmt.Sprint(result["log"]), "fake miner started")
			}
		}
		return false
	}, nil)
	// Backend failures do not stop an already running miner or discard the flight sheet.
	before, _ := os.ReadFile(starts)
	request("offline", map[string]any{"enabled": true})
	time.Sleep(4500 * time.Millisecond)
	after, _ := os.ReadFile(starts)
	if string(before) != string(after) || minerAPI(ctx, c.APIPort) == nil {
		t.Fatal("backend outage interrupted mining")
	}
	// A fresh agent process also resumes the cached flight while offline.
	stop()
	select {
	case e := <-done:
		if e != nil {
			t.Fatal(e)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("agent failed to stop")
	}
	agentCtx, stop = context.WithCancel(ctx)
	defer stop()
	done = make(chan error, 1)
	go func() { done <- runAgent(agentCtx, c) }()
	waitFor(t, 10*time.Second, func() bool { return minerAPI(ctx, c.APIPort) != nil }, nil)
	request("offline", map[string]any{"enabled": false})
	request("config", map[string]any{"desired": "stopped"})
	waitFor(t, 12*time.Second, func() bool { return obj(obj(request("state", nil)["stats"])["miner"])["running"] == false }, nil)
}
func waitFor(t *testing.T, timeout time.Duration, f func() bool, detail func() string) {
	t.Helper()
	end := time.Now().Add(timeout)
	for time.Now().Before(end) {
		if f() {
			return
		}
		time.Sleep(150 * time.Millisecond)
	}
	if detail != nil {
		t.Fatal("timed out: " + detail())
	}
	t.Fatal("timed out")
}
