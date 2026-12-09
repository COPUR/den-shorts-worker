"""CLI for one media-pipeline stage. Prints a single JSON object to stdout."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .stages import dispatch

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--stage", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--settings-json", default="{}")
    p.add_argument("--seed", default="tesla-fsd-eu")
    args = p.parse_args(argv)
    settings = json.loads(args.settings_json)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    (work / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2))
    try:
        result = dispatch(args.stage, run_id=args.run_id, work=work, settings=settings, seed=args.seed)
    except Exception as exc:
        print(json.dumps({"ok": False, "stage": args.stage, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
