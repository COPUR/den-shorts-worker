"""Clean a consented voice reference: vocal isolation → denoise → high-pass → trim → optional ASR."""
from __future__ import annotations
import shutil, subprocess, json
from pathlib import Path

def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)

def _ffmpeg_wav(src: Path, dest: Path, af: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "48000", "-af", af, "-c:a", "pcm_f32le", str(dest)])

def clean_reference(source: Path, out_dir: Path, cfg: dict) -> tuple[Path, str, list[str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tools: list[str] = []
    work = out_dir / "female_source.wav"
    if source.suffix.lower() in {".mov", ".mp4", ".m4a"}:
        _ffmpeg_wav(source, work, "anull")
        tools.append("ffmpeg-extract")
    else:
        _ffmpeg_wav(source, work, "anull")
        tools.append("ffmpeg-resample")

    vocals = out_dir / "female_vocals.wav"
    highpass = int(cfg.get("highpass_hz") or 80)
    used_demucs = False
    if (cfg.get("vocal_separator") or "htdemucs") == "htdemucs" and shutil.which("demucs"):
        dest = out_dir / "demucs"
        dest.mkdir(exist_ok=True)
        try:
            _run(["demucs", "-n", "htdemucs", "--two-stems", "vocals", "-o", str(dest), str(work)])
            found = list(dest.rglob("vocals.wav"))
            if found:
                _ffmpeg_wav(found[0], vocals, f"highpass=f={highpass}")
                tools.append("demucs-htdemucs")
                used_demucs = True
        except subprocess.CalledProcessError:
            used_demucs = False
    if not used_demucs:
        # Still isolate speech as far as ffmpeg can: high-pass + denoise + gentle gate.
        _ffmpeg_wav(work, vocals, f"highpass=f={highpass},afftdn=nr=18:nf=-40,agate=threshold=-42dB:ratio=4:attack=5:release=120")
        tools.append("ffmpeg-afftdn-gate-fallback")

    cleaned = out_dir / "female_clean.wav"
    denoise = cfg.get("denoise") or []
    if "deepfilternet" in denoise:
        try:
            import importlib
            importlib.import_module("df")
            _run(["deepFilter", str(vocals), "-o", str(out_dir)])
            cand = next(out_dir.glob("*DeepFilter*"), None) or next(out_dir.glob("*enhanced*"), None)
            if cand:
                _ffmpeg_wav(cand, cleaned, f"highpass=f={highpass},loudnorm=I=-20:TP=-3:LRA=11")
                tools.append("deepfilternet")
        except Exception:
            pass
    if not cleaned.exists():
        af = f"highpass=f={highpass},afftdn=nr=12:nf=-42,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.12:detection=rms,areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.12:detection=rms,areverse,loudnorm=I=-20:TP=-3:LRA=11"
        _ffmpeg_wav(vocals, cleaned, af)
        tools.append("ffmpeg-loudnorm")

    transcript = ""
    if cfg.get("transcribe", True):
        try:
            from faster_whisper import WhisperModel
            import soundfile as sf
            audio, sr = sf.read(str(cleaned), dtype="float32")
            if sr != 16000:
                import librosa
                audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
            model = WhisperModel("small", device="cpu", compute_type="int8")
            segs, _ = model.transcribe(audio, language="tr", beam_size=5)
            transcript = " ".join(s.text.strip() for s in segs)
            tools.append("faster-whisper")
        except Exception:
            transcript = ""
    (out_dir / "female_transcript.txt").write_text(transcript, encoding="utf-8")
    (out_dir / "cleanup_tools.json").write_text(json.dumps({"tools": tools, "transcript": transcript}, ensure_ascii=False, indent=2))
    return cleaned, transcript, tools
