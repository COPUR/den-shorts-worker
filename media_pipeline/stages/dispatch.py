from __future__ import annotations
import json, os, shutil, stat, subprocess
from pathlib import Path
from typing import Optional

from ..config import load_settings, safe_run_id


def _resolve_hook(hook: str, hook_dir: Optional[Path]) -> Path:
    """Allow-list check for an operator-configured hook. Hooks are POSIX sh scripts run with argv only."""
    path = Path(hook)
    if not path.is_absolute():
        raise ValueError("hook must be an absolute path")
    path = path.resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("hook must be an executable file")
    if path.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ValueError("hook must not be writable by group or others")
    if hook_dir is not None and hook_dir.resolve() not in path.parents:
        raise ValueError("hook must live inside MEDIA_PIPELINE_HOOK_DIR")
    return path


def _run_hook(kind: str, hook: str, work: Path, run_id: str) -> dict:
    script = _resolve_hook(hook, load_settings().hook_dir)
    # Fixed interpreter, argv list, no shell parsing: work and run_id reach the hook as $1 and $2 verbatim.
    proc = subprocess.run(["/bin/sh", str(script), str(work), safe_run_id(run_id)], check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-500:] or f"{kind} hook failed")
    return json.loads(proc.stdout.strip().splitlines()[-1])

def _settings_feature(settings: dict, path: str) -> dict:
    domain, screen, feature = path.split(".")
    return (((settings.get("domains") or {}).get(domain) or {}).get("screens") or {}).get(screen, {}).get("features", {}).get(feature) or {}

def dispatch(stage: str, *, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    safe_run_id(run_id)
    fn = STAGES.get(stage)
    if not fn:
        raise ValueError(f"unknown stage {stage}")
    return fn(run_id=run_id, work=work, settings=settings, seed=seed)

def stage_news(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    src = load_settings().fixture
    if seed != "tesla-fsd-eu" and not src.exists():
        raise FileNotFoundError(f"no fixture for seed {seed}")
    data = json.loads(src.read_text())
    out = work / "story.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return {"ok": True, "story_id": data["id"], "source_count": len(data.get("sources") or []), "path": str(out)}

def stage_script(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    story = json.loads((work / "story.json").read_text())
    dialogue = story["dialogue"]
    tone = _settings_feature(settings, "editorial.config.tone")
    out = work / "script_dialogue.json"
    payload = {"tone": tone, "turns": dialogue, "facts_override_tone": tone.get("facts_override_tone", True)}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return {"ok": True, "turns": len(dialogue), "emotions": tone.get("emotions_selected"), "path": str(out)}

def stage_reference_cleanup(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    from .reference_cleanup import clean_reference
    cfg = _settings_feature(settings, "media.voice.reference_cleanup")
    source = load_settings().female_ref
    if source is None or not source.exists():
        raise FileNotFoundError("DEN_MEDIA_FEMALE_REF is not set or the file is missing")
    cleaned, transcript, tools = clean_reference(source, work / "refs", cfg)
    return {"ok": True, "cleaned": str(cleaned), "transcript": transcript, "tools": tools, "source": str(source)}

def stage_tts(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    hook = load_settings().tts_hook
    if hook:
        return _run_hook("tts", hook, work, run_id)
    # Default: record the request; the in-repo hook (media_pipeline.tts_hook) is used in live runs.
    marker = work / "tts_requested.json"
    marker.write_text(json.dumps({"run_id": run_id, "awaiting": "tts_hook"}))
    return {"ok": True, "mode": "deferred_or_hook", "path": str(marker)}

def stage_audio_qa(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    report = work / "audio_qa.json"
    # If a hook already wrote a report, return it.
    if report.exists():
        return json.loads(report.read_text())
    report.write_text(json.dumps({"ok": True, "clip_check": "pending_tts"}))
    return {"ok": True, "path": str(report)}

def stage_assets(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    # Prefer existing licensed manifest; do not scrape if rate-limited.
    manifest_src = load_settings().assets_manifest
    dest = work / "assets_manifest.jsonl"
    if manifest_src is not None and manifest_src.exists():
        shutil.copy(manifest_src, dest)
        lines = [l for l in dest.read_text().splitlines() if l.strip()]
        return {"ok": True, "count": len(lines), "source": "existing_licensed_manifest", "path": str(dest)}
    dest.write_text("")
    return {"ok": True, "count": 0, "source": "none", "path": str(dest)}

def stage_render(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    hook = load_settings().render_hook
    if hook:
        return _run_hook("render", hook, work, run_id)
    # If a previous hook already placed the v2 file, surface it.
    for candidate in (work / "den_tesla_fsd_eu_shorts_v2.mp4", work / "out" / "den_tesla_fsd_eu_shorts_v2.mp4"):
        if candidate.exists():
            return {"ok": True, "output_path": str(candidate)}
    raise FileNotFoundError("render hook did not produce den_tesla_fsd_eu_shorts_v2.mp4")

def stage_approval(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    (work / "AWAITING_APPROVAL").write_text("publish disabled; editor must accept on the dashboard\n")
    return {"ok": True, "status": "blocked", "publish": "disabled"}

STAGES = {
    "news": stage_news,
    "script_dialogue": stage_script,
    "reference_cleanup": stage_reference_cleanup,
    "tts_two_speaker": stage_tts,
    "audio_qa": stage_audio_qa,
    "asset_fetch": stage_assets,
    "render_9x16": stage_render,
    "human_approval": stage_approval,
}
