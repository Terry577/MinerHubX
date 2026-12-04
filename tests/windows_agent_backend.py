"""Local-only real-backend fixture for windows-agent integration tests. Never deploy this file."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from http.server import ThreadingHTTPServer


def main():
    with tempfile.TemporaryDirectory(prefix="minerhub-windows-test-") as data:
        os.environ["MINERHUB_DATA"] = data
        source = Path(__file__).resolve().parents[1] / "server" / "server.py"
        spec = importlib.util.spec_from_file_location("minerhub_windows_fixture", source)
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        server.init_db(quiet=True)
        server.sset("entrance", "private-test-entrance")
        server.sset("farm_key", "local-integration-test-key")
        offline = False
        fail_acks = False

        class Handler(server.Handler):
            def route(self, method):
                nonlocal offline, fail_acks
                if self.path.startswith("/__test__/"):
                    body = self._body() if method == "POST" else {}
                    action = self.path.removeprefix("/__test__/")
                    rid = "win-fixture"
                    if action == "state":
                        rig = server.q("SELECT * FROM rigs WHERE id=?", (rid,), True)
                        return self._json({"rig": rig, "stats": json.loads((rig or {}).get("stats") or "{}"),
                                           "commands": server.q("SELECT * FROM commands WHERE rig_id=? ORDER BY id", (rid,))})
                    if action == "config":
                        if not server.q("SELECT id FROM flights WHERE id=1", one=True):
                            server.x("INSERT INTO flights(id,name,algorithm,pool,wallet,miner) VALUES(1,?,?,?,?,?)",
                                     ("Windows fixture", "pearlhash", "pool.invalid:1234", "test-wallet.%RIG%", "srbminer"))
                        server.x("UPDATE rigs SET desired=?,flight_id=1 WHERE id=?", (body["desired"], rid))
                        return self._json({"ok": True})
                    if action == "command":
                        cid = server.add_cmd(rid, body["action"], body.get("args"))
                        return self._json({"id": cid})
                    if action == "offline":
                        offline = bool(body["enabled"])
                        return self._json({"ok": True})
                    if action == "ack_failure":
                        fail_acks = bool(body["enabled"])
                        return self._json({"ok": True})
                    return self._json({"error": "unknown test route"}, 404)
                if (offline and self.path.startswith("/api/agent/")) or (fail_acks and self.path == "/api/agent/ack"):
                    if method == "POST":
                        self._body()  # Drain keep-alive requests before simulating an outage.
                    return self._json({"ok": False}, 503)
                return super().route(method)

            def log_message(self, *args):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        httpd.daemon_threads = True
        Path(sys.argv[1]).write_text(json.dumps({"url": "http://127.0.0.1:%d" % httpd.server_port,
                                               "key": server.sget("farm_key")}), encoding="utf-8")
        try:
            httpd.serve_forever()
        finally:
            httpd.server_close()
            server.DB.close()


if __name__ == "__main__":
    main()
