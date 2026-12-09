"""Stdlib HTTP API for the DEN Shorts worker.

Contract with DEN (see README): POST /stages/{stage} runs one stage for a run id, GET /healthz.
The legacy /media-pipeline/* run API is kept. Bind address comes from MEDIA_PIPELINE_HOST/PORT (config.py).
"""
from __future__ import annotations
import json, os, tempfile, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .stages.dispatch import dispatch, STAGES
from . import config

STAGES_ORDER = ["news","script_dialogue","reference_cleanup","tts_two_speaker","audio_qa","asset_fetch","render_9x16","human_approval","publish"]
STORE = config.work_root() / "runs"
STORE.mkdir(parents=True, exist_ok=True)

def _put(run: dict) -> None:
    p = STORE / f"{run['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(run, ensure_ascii=False, indent=2))
    tmp.replace(p)

def _get(rid: str):
    p = STORE / f"{rid}.json"
    return json.loads(p.read_text()) if p.exists() else None

def execute(run: dict, work: Path, settings: dict, seed: str) -> None:
    previous = {}
    for name in STAGES_ORDER:
        if name == "publish":
            run["stages"].append({"name": name, "status": "skipped", "output": {"reason": "publish_disabled"}, "durationMs": 0})
            run["status"] = "awaiting_approval"
            run["outputPath"] = (previous.get("render_9x16") or {}).get("output", {}).get("output_path")
            _put(run); return
        import time; t0 = time.time()
        rec = {"name": name, "status": "running", "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S")}
        run["stages"].append(rec); _put(run)
        try:
            out = dispatch(name, run_id=run["id"], work=work, settings=settings, seed=seed)
            rec["status"] = "blocked" if name == "human_approval" else "success"
            rec["output"] = out
            rec["durationMs"] = int((time.time() - t0) * 1000)
            previous[name] = rec
            _put(run)
        except Exception as exc:
            rec["status"] = "failed"; rec["error"] = str(exc); rec["durationMs"] = int((time.time() - t0) * 1000)
            run["status"] = "failed"; _put(run); return

class Handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        return body if isinstance(body, dict) else {}
    def _stage(self, stage: str):
        if stage == "publish":
            return self._json(409, {"error": "publish_disabled", "stage": stage})
        if stage not in STAGES:
            return self._json(404, {"error": "unknown_stage", "stage": stage})
        body = self._body()
        try:
            run_id = config.safe_run_id(body.get("runId"))
        except ValueError as exc:
            return self._json(400, {"error": "invalid_run_id", "detail": str(exc)})
        settings = body.get("settings") if isinstance(body.get("settings"), dict) else {}
        seed = body.get("seed") if isinstance(body.get("seed"), str) else "tesla-fsd-eu"
        work = config.work_root() / "work" / run_id
        work.mkdir(parents=True, exist_ok=True)
        try:
            out = dispatch(stage, run_id=run_id, work=work, settings=settings, seed=seed)
        except Exception as exc:
            return self._json(502, {"error": "stage_failed", "stage": stage, "detail": str(exc)[-800:]})
        return self._json(200, {"stage": stage, "runId": run_id, "output": out})
    def do_GET(self):
        if self.path == "/healthz":
            return self._json(200, {"status": "ok"})
        if self.path == "/media-pipeline/stages":
            return self._json(200, {"stages": STAGES_ORDER, "publishDefault": "disabled"})
        if self.path == "/media-pipeline/runs":
            runs = [_get(p.stem) for p in sorted(STORE.glob("*.json"), reverse=True)]
            return self._json(200, {"data": [r for r in runs if r]})
        if self.path.startswith("/media-pipeline/runs/"):
            run = _get(self.path.rsplit("/", 1)[-1]);
            return self._json(200 if run else 404, {"data": run} if run else {"error": "media_pipeline_run_not_found"})
        self._json(404, {"error": "not_found"})
    def do_POST(self):
        if self.path.startswith("/stages/"):
            return self._stage(self.path[len("/stages/"):])
        if self.path != "/media-pipeline/runs":
            return self._json(404, {"error": "not_found"})
        body = self._body()
        seed = body.get("seed") or "tesla-fsd-eu"
        rid = "mpr_" + uuid.uuid4().hex
        work = config.work_root() / "work" / rid
        work.mkdir(parents=True, exist_ok=True)
        run = {"id": rid, "kind": "media_shorts", "trigger": body.get("trigger") or "api", "status": "running",
               "publishEnabled": False, "stages": [], "outputPath": None, "seed": seed}
        _put(run)
        settings = {}
        try:
            from pathlib import Path as P
            # load default-ish tone so script stage has emotions
            settings = {"domains": {"editorial": {"screens": {"config": {"features": {"tone": {"emotions_selected": ["heyecan","müjde"], "facts_override_tone": True}}}}},
                                   "media": {"screens": {"voice": {"features": {"reference_cleanup": {"vocal_separator": "htdemucs", "denoise": ["deepfilternet"], "highpass_hz": 80, "transcribe": True}}}}}}}
        except Exception:
            settings = {}
        threading.Thread(target=execute, args=(run, work, settings, seed), daemon=True).start()
        self._json(202, {"data": run})
    def log_message(self, fmt, *args):
        return

def make_server(address=None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(address or config.server_address(), Handler)

def main():
    httpd = make_server()
    host, port = httpd.server_address[:2]
    print(f"media-pipeline api http://{host}:{port}", flush=True)
    httpd.serve_forever()

if __name__ == "__main__":
    main()
