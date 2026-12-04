package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"time"
)

type Event struct {
	Level string `json:"level"`
	Msg   string `json:"msg"`
}
type Report struct {
	RigID  string         `json:"rig_id"`
	Info   map[string]any `json:"info"`
	Stats  map[string]any `json:"stats"`
	Events []Event        `json:"events"`
}
type Response struct {
	OK       bool       `json:"ok"`
	Error    string     `json:"error"`
	Config   *RigConfig `json:"cfg"`
	Commands []Command  `json:"commands"`
}
type API struct {
	cfg    Config
	client *http.Client
}

func newAPI(c Config) *API {
	return &API{c, &http.Client{Timeout: 15 * time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}}
}
func (a *API) post(ctx context.Context, path string, body any, out any) error {
	b, err := json.Marshal(body)
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, "POST", a.cfg.Server+path, bytes.NewReader(b))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Farm-Key", a.cfg.FarmKey)
	req.Header.Set("User-Agent", "MinerHubX-Windows/"+version)
	r, err := a.client.Do(req)
	if err != nil {
		return err
	}
	defer r.Body.Close()
	if r.StatusCode < 200 || r.StatusCode >= 300 {
		return fmt.Errorf("%s: HTTP %d (check server origin and Farm Key)", path, r.StatusCode)
	}
	b, err = io.ReadAll(io.LimitReader(r.Body, 2*1024*1024+1))
	if err != nil {
		return err
	}
	if len(b) > 2*1024*1024 {
		return fmt.Errorf("response exceeds 2 MiB")
	}
	if err := json.Unmarshal(b, out); err != nil {
		return fmt.Errorf("invalid backend response: %w", err)
	}
	return nil
}
func (a *API) report(ctx context.Context, r Report) (Response, error) {
	var out Response
	err := a.post(ctx, "/api/agent/report", r, &out)
	if err == nil && !out.OK {
		err = fmt.Errorf("backend rejected report: %s", out.Error)
	}
	return out, err
}
func (a *API) ack(ctx context.Context, r Receipt) error {
	var out Response
	err := a.post(ctx, "/api/agent/ack", map[string]any{"rig_id": a.cfg.RigID, "id": r.Command.ID, "ok": r.OK, "result": r.Result}, &out)
	if err == nil && !out.OK {
		err = fmt.Errorf("backend rejected acknowledgment")
	}
	return err
}
