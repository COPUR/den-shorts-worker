from __future__ import annotations
import json, os, shutil, subprocess
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "tesla_fsd_eu.json"

def _settings_feature(settings: dict, path: str) -> dict:
    domain, screen, feature = path.split(".")
    return (((settings.get("domains") or {}).get(domain) or {}).get("screens") or {}).get(screen, {}).get("features", {}).get(feature) or {}

def dispatch(stage: str, *, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    fn = STAGES.get(stage)
    if not fn:
        raise ValueError(f"unknown stage {stage}")
    return fn(run_id=run_id, work=work, settings=settings, seed=seed)

def stage_news(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    src = Path(os.environ.get("MEDIA_PIPELINE_FIXTURE", str(FIXTURE)))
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
    source = Path(os.environ.get("DEN_MEDIA_FEMALE_REF", "")).expanduser()
    if not source.exists():
        # Allowed fallback: a previously prepared local wav already on the machine (not committed).
        alt = Path.home() / "grok-handover/den-x-test/voice/prep/female_sample_clean48.wav"
        source = alt if alt.exists() else source
    if not source.exists():
        raise FileNotFoundError("DEN_MEDIA_FEMALE_REF is not set or the file is missing")
    cleaned, transcript, tools = clean_reference(source, work / "refs", cfg)
    return {"ok": True, "cleaned": str(cleaned), "transcript": transcript, "tools": tools, "source": str(source)}

def stage_tts(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    hook = os.environ.get("MEDIA_PIPELINE_TTS_HOOK")
    if hook:
        proc = subprocess.run([hook, str(work), run_id], check=False, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr[-500:] or "tts hook failed")
        return json.loads(proc.stdout.strip().splitlines()[-1])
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
    manifest_src = Path(os.environ.get("DEN_MEDIA_ASSETS_MANIFEST", str(Path.home() / "grok-handover/den-x-test/assets_manifest.jsonl")))
    dest = work / "assets_manifest.jsonl"
    if manifest_src.exists():
        shutil.copy(manifest_src, dest)
        lines = [l for l in dest.read_text().splitlines() if l.strip()]
        return {"ok": True, "count": len(lines), "source": "existing_licensed_manifest", "path": str(dest)}
    dest.write_text("")
    return {"ok": True, "count": 0, "source": "none", "path": str(dest)}

def stage_render(*, run_id: str, work: Path, settings: dict, seed: str) -> dict:
    hook = os.environ.get("MEDIA_PIPELINE_RENDER_HOOK")
    if hook:
        proc = subprocess.run([hook, str(work), run_id], check=False, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr[-500:] or "render hook failed")
        return json.loads(proc.stdout.strip().splitlines()[-1])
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
