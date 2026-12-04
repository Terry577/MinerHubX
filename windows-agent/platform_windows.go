package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"
)

const serviceName = "MinerHubXAgent"

type processJob struct {
	sync.Once
	handle windows.Handle
}

func (j *processJob) close() {
	if j != nil {
		j.Do(func() { _ = windows.CloseHandle(j.handle) })
	}
}

// Start suspended, bind to a kill-on-close job, then resume the primary thread.
// Children cannot escape ownership by spawning between CreateProcess and assignment.
func startManaged(cmd *exec.Cmd) (*processJob, error) {
	h, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return nil, err
	}
	j := &processJob{handle: h}
	info := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	info.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if _, err = windows.SetInformationJobObject(h, windows.JobObjectExtendedLimitInformation, uintptr(unsafe.Pointer(&info)), uint32(unsafe.Sizeof(info))); err != nil {
		j.close()
		return nil, err
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_SUSPENDED | windows.CREATE_NO_WINDOW}
	if err = cmd.Start(); err != nil {
		j.close()
		return nil, err
	}
	fail := func(err error) (*processJob, error) {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		j.close()
		return nil, err
	}
	ph, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(cmd.Process.Pid))
	if err != nil {
		return fail(err)
	}
	err = windows.AssignProcessToJobObject(h, ph)
	windows.CloseHandle(ph)
	if err != nil {
		return fail(err)
	}
	snapshot, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPTHREAD, 0)
	if err != nil {
		return fail(err)
	}
	defer windows.CloseHandle(snapshot)
	entry := windows.ThreadEntry32{Size: uint32(unsafe.Sizeof(windows.ThreadEntry32{}))}
	for err = windows.Thread32First(snapshot, &entry); err == nil; err = windows.Thread32Next(snapshot, &entry) {
		if entry.OwnerProcessID == uint32(cmd.Process.Pid) {
			th, e := windows.OpenThread(windows.THREAD_SUSPEND_RESUME, false, entry.ThreadID)
			if e != nil {
				return fail(e)
			}
			_, e = windows.ResumeThread(th)
			windows.CloseHandle(th)
			if e != nil {
				return fail(e)
			}
			return j, nil
		}
	}
	return fail(errors.New("cannot find suspended process thread"))
}
func lockInstance(base string) (func(), error) {
	p, err := windows.UTF16PtrFromString(filepath.Join(base, "agent.lock"))
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(p, windows.GENERIC_READ|windows.GENERIC_WRITE, 0, nil, windows.OPEN_ALWAYS, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return nil, fmt.Errorf("another agent is running or agent.lock is inaccessible: %w", err)
	}
	return func() { windows.CloseHandle(h) }, nil
}
func findNvidiaSMI() string {
	if p, err := exec.LookPath("nvidia-smi.exe"); err == nil {
		return p
	}
	for _, p := range []string{filepath.Join(os.Getenv("SystemRoot"), "System32", "nvidia-smi.exe"), filepath.Join(os.Getenv("ProgramFiles"), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe")} {
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}
	return "nvidia-smi.exe"
}

var kernel32 = windows.NewLazySystemDLL("kernel32.dll")
var memoryStatus = kernel32.NewProc("GlobalMemoryStatusEx")
var tickCount = kernel32.NewProc("GetTickCount64")

type memoryInfo struct {
	Length        uint32
	Load          uint32
	TotalPhys     uint64
	AvailPhys     uint64
	TotalPage     uint64
	AvailPage     uint64
	TotalVirtual  uint64
	AvailVirtual  uint64
	AvailExtended uint64
}

func systemInfo(c Config) map[string]any {
	host, _ := os.Hostname()
	v := windows.RtlGetVersion()
	info := map[string]any{"os": fmt.Sprintf("Windows %d.%d (build %d)", v.MajorVersion, v.MinorVersion, v.BuildNumber), "platform": "windows", "kernel": fmt.Sprint(v.BuildNumber), "hostname": host, "agent": version, "load": []string{}, "capabilities": map[string]bool{"rtc_wake": false, "shell": c.AllowShell, "power": c.AllowPower}}
	if k, err := registry.OpenKey(registry.LOCAL_MACHINE, `HARDWARE\DESCRIPTION\System\CentralProcessor\0`, registry.QUERY_VALUE); err == nil {
		cpu, _, _ := k.GetStringValue("ProcessorNameString")
		info["cpu"] = strings.TrimSpace(cpu)
		k.Close()
	}
	m := memoryInfo{Length: uint32(unsafe.Sizeof(memoryInfo{}))}
	if ok, _, _ := memoryStatus.Call(uintptr(unsafe.Pointer(&m))); ok != 0 {
		info["mem_total"] = m.TotalPhys / (1024 * 1024)
		info["mem_avail"] = m.AvailPhys / (1024 * 1024)
	}
	uptime, _, _ := tickCount.Call()
	info["uptime"] = uint64(uptime) / 1000
	p, _ := windows.UTF16PtrFromString(c.base)
	var free, total, available uint64
	if windows.GetDiskFreeSpaceEx(p, &available, &total, &free) == nil {
		info["disk_free_gb"] = float64(available) / 1e9
	}
	for k, v := range networkInfo(c.Server) {
		info[k] = v
	}
	return info
}
func networkInfo(server string) map[string]any {
	u, _ := url.Parse(server)
	port := u.Port()
	if port == "" {
		port = "443"
		if u.Scheme == "http" {
			port = "80"
		}
	}
	var chosen net.IP
	if conn, err := net.DialTimeout("udp", net.JoinHostPort(u.Hostname(), port), 2*time.Second); err == nil {
		chosen = conn.LocalAddr().(*net.UDPAddr).IP
		conn.Close()
	}
	ifs, _ := net.Interfaces()
	var fallback map[string]any
	for _, in := range ifs {
		if in.Flags&net.FlagUp == 0 || in.Flags&net.FlagLoopback != 0 {
			continue
		}
		addrs, _ := in.Addrs()
		for _, ad := range addrs {
			ip, n, e := net.ParseCIDR(ad.String())
			if e != nil || ip.To4() == nil {
				continue
			}
			a := ip.To4()
			broadcast := make(net.IP, 4)
			for i := 0; i < 4; i++ {
				broadcast[i] = a[i] | ^n.Mask[i]
			}
			out := map[string]any{"ip": ip.String(), "mac": in.HardwareAddr.String(), "iface": in.Name, "brd": broadcast.String()}
			if chosen != nil && ip.Equal(chosen) {
				return out
			}
			if fallback == nil {
				fallback = out
			}
		}
	}
	if fallback != nil {
		return fallback
	}
	return map[string]any{}
}
func systemPower(ctx context.Context, action string) (string, error) {
	flag := "/s"
	if action == "reboot" {
		flag = "/r"
	}
	return runOutput(ctx, 10*time.Second, filepath.Join(os.Getenv("SystemRoot"), "System32", "shutdown.exe"), flag, "/t", "5", "/d", "p:4:1", "/c", "MinerHubX requested "+action)
}
func sendWOL(mac, broadcast string) error {
	m, err := net.ParseMAC(mac)
	if err != nil || len(m) != 6 {
		return errors.New("invalid WOL MAC address")
	}
	pkt := []byte{255, 255, 255, 255, 255, 255}
	for i := 0; i < 16; i++ {
		pkt = append(pkt, m...)
	}
	var success bool
	var last error
	for _, addr := range []string{"255.255.255.255", broadcast} {
		if addr == "" {
			continue
		}
		for _, port := range []int{9, 7} {
			c, e := net.DialUDP("udp4", nil, &net.UDPAddr{IP: net.ParseIP(addr), Port: port})
			if e != nil {
				last = e
				continue
			}
			raw, e := c.SyscallConn()
			if e == nil {
				var socketErr error
				e = raw.Control(func(fd uintptr) {
					socketErr = windows.SetsockoptInt(windows.Handle(fd), windows.SOL_SOCKET, windows.SO_BROADCAST, 1)
				})
				if e == nil {
					e = socketErr
				}
			}
			if e == nil {
				_ = c.SetWriteDeadline(time.Now().Add(2 * time.Second))
				_, e = c.Write(pkt)
			}
			c.Close()
			if e == nil {
				success = true
			} else {
				last = e
			}
		}
	}
	if success {
		return nil
	}
	if last == nil {
		last = errors.New("WOL send failed")
	}
	return last
}

type serviceHandler struct{ configPath string }

func (h *serviceHandler) Execute(_ []string, r <-chan svc.ChangeRequest, s chan<- svc.Status) (bool, uint32) {
	s <- svc.Status{State: svc.StartPending, WaitHint: 15000}
	c, err := loadConfig(h.configPath)
	if err != nil {
		agentLog.Print(err)
		return true, 1
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- runAgent(ctx, c) }()
	current := svc.Status{State: svc.Running, Accepts: svc.AcceptStop | svc.AcceptShutdown}
	s <- current
	for {
		select {
		case err := <-done:
			if err != nil {
				agentLog.Print(err)
				return true, 2
			}
			return false, 0
		case req := <-r:
			switch req.Cmd {
			case svc.Interrogate:
				s <- current
			case svc.Stop, svc.Shutdown:
				cancel()
				s <- svc.Status{State: svc.StopPending, WaitHint: 30000}
				select {
				case <-done:
					return false, 0
				case <-time.After(25 * time.Second):
					return true, 3
				}
			}
		}
	}
}
func serviceControl(action, path string) error {
	m, err := mgr.Connect()
	if err != nil {
		return err
	}
	defer m.Disconnect()
	if action == "install" {
		if _, err := loadConfig(path); err != nil {
			return err
		}
		exe, err := os.Executable()
		if err != nil {
			return err
		}
		path, err = filepath.Abs(path)
		if err != nil {
			return err
		}
		s, err := m.CreateService(serviceName, exe, mgr.Config{DisplayName: "MinerHubX Windows Agent", Description: "MinerHubX monitoring and miner management", StartType: mgr.StartAutomatic, DelayedAutoStart: true}, "--config", path)
		if err != nil {
			return err
		}
		defer s.Close()
		if err = s.SetRecoveryActions([]mgr.RecoveryAction{{Type: mgr.ServiceRestart, Delay: 10 * time.Second}, {Type: mgr.ServiceRestart, Delay: 30 * time.Second}, {Type: mgr.ServiceRestart, Delay: time.Minute}}, 86400); err != nil {
			return err
		}
		return nil
	}
	s, err := m.OpenService(serviceName)
	if err != nil {
		return err
	}
	defer s.Close()
	switch action {
	case "start":
		return s.Start()
	case "stop":
		_, err = s.Control(svc.Stop)
		if err != nil {
			return err
		}
		deadline := time.Now().Add(30 * time.Second)
		for time.Now().Before(deadline) {
			status, e := s.Query()
			if e != nil {
				return e
			}
			if status.State == svc.Stopped {
				return nil
			}
			time.Sleep(200 * time.Millisecond)
		}
		return errors.New("service stop timed out")
	case "remove":
		status, e := s.Query()
		if e != nil {
			return e
		}
		if status.State != svc.Stopped {
			return errors.New("stop the service before removing it")
		}
		return s.Delete()
	case "status":
		st, e := s.Query()
		if e != nil {
			return e
		}
		fmt.Println("MinerHubXAgent state:", strconv.Itoa(int(st.State)), "(1=stopped, 4=running)")
		return nil
	}
	return errors.New("unknown service action")
}
