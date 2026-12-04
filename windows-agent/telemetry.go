package main

import (
	"context"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type GPU map[string]any

const gpuQuery = "index,name,pci.bus_id,temperature.gpu,fan.speed,power.draw,power.limit,clocks.sm,clocks.mem,utilization.gpu,memory.total,driver_version"

func number(v any) *float64 {
	if v == nil {
		return nil
	}
	if _, ok := v.(bool); ok {
		return nil
	}
	if m, ok := v.(map[string]any); ok {
		for _, k := range []string{"now", "total", "10s", "60s", "hashrate", "value"} {
			if n := number(m[k]); n != nil {
				return n
			}
		}
		return nil
	}
	f, e := strconv.ParseFloat(strings.TrimSpace(fmt.Sprint(v)), 64)
	if e != nil || math.IsNaN(f) || math.IsInf(f, 0) {
		return nil
	}
	return &f
}
func value(v any) float64 {
	if n := number(v); n != nil {
		return *n
	}
	return 0
}
func nullable(v any) any {
	if n := number(v); n != nil {
		return *n
	}
	return nil
}

var pciBus = regexp.MustCompile(`^[0-9A-Fa-f]+:([0-9A-Fa-f]{2}):`)

func parseGPUs(out string) []GPU {
	gpus := []GPU{}
	r := csv.NewReader(strings.NewReader(out))
	r.TrimLeadingSpace = true
	r.FieldsPerRecord = -1
	for {
		p, err := r.Read()
		if err == io.EOF {
			break
		}
		if err != nil {
			continue
		}
		if len(p) < 11 {
			continue
		}
		i, err := strconv.Atoi(strings.TrimSpace(p[0]))
		if err != nil {
			continue
		}
		var bus any
		if m := pciBus.FindStringSubmatch(strings.TrimSpace(p[2])); m != nil {
			b, _ := strconv.ParseInt(m[1], 16, 32)
			bus = int(b)
		}
		g := GPU{"i": i, "name": strings.TrimPrefix(strings.TrimPrefix(strings.TrimSpace(p[1]), "NVIDIA GeForce "), "NVIDIA "), "bus": bus, "hs": nil}
		for j, k := range []string{"temp", "fan", "power", "plimit", "core", "mem", "util", "vram"} {
			g[k] = nullable(p[j+3])
		}
		if len(p) > 11 {
			g["driver"] = strings.TrimSpace(p[11])
		}
		gpus = append(gpus, g)
	}
	return gpus
}
func gpuStats(ctx context.Context, c Config) ([]GPU, string, bool) {
	out, err := runOutput(ctx, 6*time.Second, c.NvidiaSMI, "--query-gpu="+gpuQuery, "--format=csv,noheader,nounits")
	if err != nil {
		msg := out
		if msg == "" {
			msg = err.Error()
		}
		lost := strings.Contains(msg, "GPU is lost") || strings.Contains(msg, "Unable to determine") || strings.Contains(msg, "Unknown Error") || ctx.Err() == nil && strings.Contains(err.Error(), "deadline exceeded")
		return []GPU{}, limitText(msg, 300), lost
	}
	return parseGPUs(out), "", false
}
func minerAPI(ctx context.Context, port int) map[string]any {
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	rq, _ := http.NewRequestWithContext(ctx, "GET", fmt.Sprintf("http://127.0.0.1:%d/", port), nil)
	client := http.Client{Timeout: 2 * time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}
	r, err := client.Do(rq)
	if err != nil {
		return nil
	}
	defer r.Body.Close()
	if r.StatusCode != 200 {
		return nil
	}
	var j map[string]any
	if json.NewDecoder(io.LimitReader(r.Body, 1024*1024)).Decode(&j) != nil {
		return nil
	}
	return j
}

type Metrics struct {
	Algo     any
	Total    any
	GPU      map[int]float64
	Bus      map[int]int
	Accepted any
	Rejected any
	Pool     any
	Version  any
}

func obj(v any) map[string]any {
	m, _ := v.(map[string]any)
	if m == nil {
		return map[string]any{}
	}
	return m
}
func arr(v any) []any { a, _ := v.([]any); return a }
func first(v ...any) any {
	for _, x := range v {
		if x != nil && x != "" {
			return x
		}
	}
	return nil
}
func firstNum(v any) any {
	if a, ok := v.([]any); ok {
		for _, x := range a {
			if n := number(x); n != nil && *n != 0 {
				return *n
			}
		}
		if len(a) > 0 {
			return nullable(a[0])
		}
		return nil
	}
	return nullable(v)
}

var gpuKey = regexp.MustCompile(`^gpu(\d+)$`)

func findGPUs(v any, out map[int]float64, depth int) {
	if depth > 4 {
		return
	}
	for k, x := range obj(v) {
		if m := gpuKey.FindStringSubmatch(k); m != nil {
			if n := number(x); n != nil {
				i, _ := strconv.Atoi(m[1])
				out[i] = *n
			}
		} else {
			findGPUs(x, out, depth+1)
		}
	}
}
func parseMetrics(j map[string]any, wild bool, logText string) Metrics {
	p := Metrics{GPU: map[int]float64{}, Bus: map[int]int{}}
	p.Version = first(j["miner_version"], j["version"])
	if wild {
		p.Algo = first(j["algo"], j["algorithm"])
		hr := obj(j["hashrate"])
		p.Total = firstNum(hr["total"])
		for i, x := range arr(hr["threads"]) {
			if n := number(firstNum(x)); n != nil {
				p.GPU[i] = *n
			}
		}
		r := obj(j["results"])
		p.Accepted = nullable(r["shares_good"])
		if p.Accepted != nil && r["shares_total"] != nil {
			p.Rejected = max(0, value(r["shares_total"])-value(p.Accepted))
		}
		p.Pool = obj(j["connection"])["pool"]
		if p.Total == nil || value(p.Total) == 0 {
			parseWildLog(logText, &p)
		}
	} else {
		a := map[string]any{}
		if as := arr(j["algorithms"]); len(as) > 0 {
			a = obj(as[0])
		}
		p.Algo = first(a["name"], a["algorithm"])
		hr := obj(a["hashrate"])
		g := obj(hr["gpu"])
		if len(g) > 0 {
			findGPUs(g, p.GPU, 0)
		} else {
			findGPUs(hr, p.GPU, 0)
		}
		p.Total = nullable(g["total"])
		if p.Total == nil && len(p.GPU) > 0 {
			sum := 0.0
			for _, v := range p.GPU {
				sum += v
			}
			p.Total = sum
		}
		if p.Total == nil {
			p.Total = nullable(first(hr["total"], hr["now"]))
		}
		s := obj(a["shares"])
		p.Accepted, p.Rejected = nullable(s["accepted"]), nullable(s["rejected"])
		if pool, ok := a["pool"].(map[string]any); ok {
			p.Pool = first(pool["pool"], pool["url"])
		} else {
			p.Pool = a["pool"]
		}
		for _, d := range arr(j["gpu_devices"]) {
			m := obj(d)
			id, bus := number(first(m["id"], m["device_id"])), number(first(m["bus_id"], m["bus"]))
			if id != nil && bus != nil {
				p.Bus[int(*id)] = int(*bus)
			}
		}
	}
	if p.Total == nil && len(p.GPU) > 0 {
		sum := 0.0
		for _, x := range p.GPU {
			sum += x
		}
		p.Total = sum
	}
	return p
}

var wildGPU = regexp.MustCompile(`(?m)^\s*#(\d+)\s+.+?\s([\d.]+)\s*([KMGTPE]?)H/s`)
var wildTotal = regexp.MustCompile(`(?m)^\s*10s:\s+([\d.]+)\s*([KMGTPE]?)H/s`)

func hashUnit(s string) float64 {
	switch s {
	case "K":
		return 1e3
	case "M":
		return 1e6
	case "G":
		return 1e9
	case "T":
		return 1e12
	case "P":
		return 1e15
	case "E":
		return 1e18
	}
	return 1
}
func parseWildLog(text string, p *Metrics) {
	if i := strings.LastIndex(text, "MinerHubX starting"); i >= 0 {
		text = text[i:]
	}
	i := strings.LastIndex(text, "Statistics")
	if i < 0 {
		return
	}
	text = text[i:]
	for _, m := range wildGPU.FindAllStringSubmatch(text, -1) {
		id, _ := strconv.Atoi(m[1])
		p.GPU[id-1] = value(m[2]) * hashUnit(m[3])
	}
	if m := wildTotal.FindStringSubmatch(text); m != nil {
		p.Total = value(m[1]) * hashUnit(m[2])
	}
	for _, k := range []string{"Accepted", "Rejected"} {
		if m := regexp.MustCompile(k + `:\s+(\d+)`).FindStringSubmatch(text); m != nil {
			if k == "Accepted" {
				p.Accepted = value(m[1])
			} else {
				p.Rejected = value(m[1])
			}
		}
	}
}
func mergeHashrate(gpus []GPU, p Metrics) {
	byBus := map[int]int{}
	for id, bus := range p.Bus {
		byBus[bus] = id
	}
	for _, g := range gpus {
		id := int(value(g["i"]))
		if len(byBus) > 0 && g["bus"] != nil {
			var ok bool
			id, ok = byBus[int(value(g["bus"]))]
			if !ok {
				g["hs"] = nil
				continue
			}
		}
		if hs, ok := p.GPU[id]; ok {
			g["hs"] = hs
		} else {
			g["hs"] = nil
		}
	}
}
func freshMinerLog(path string) string {
	if s, e := os.Stat(path); e == nil && time.Since(s.ModTime()) < 90*time.Second {
		return tail(path, 150)
	}
	return ""
}
