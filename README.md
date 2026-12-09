# den-shorts-worker

This is the Python stage worker for the Daily EV News (DEN) media Shorts pipeline. The stages run in order: news, 5N1K dialogue, reference cleanup, two-speaker TTS, audio QA, asset fetch, 9:16 render, then human approval. Publishing is disabled.

The worker was moved out of `COPUR/daily-ev-news-agent` (PR #31) because DEN's principles gate accepts only Node/TypeScript. DEN keeps the orchestration, settings, dashboard and an HTTP client. This repo owns the Python stages.

## Contract with DEN

DEN's `HttpMediaStageWorker` (`nodejs/src/services/mediaPipeline/httpWorker.ts`) calls this service once per stage. The base URL is set by `MEDIA_WORKER_URL` on the DEN side.

| Method and path | Request | Response |
|---|---|---|
| `GET /healthz` | none | `200 {"status":"ok"}` |
| `POST /stages/{stage}` | `{"runId": "<[A-Za-z0-9_-]{1,128}>", "settings": {domain→screen→feature}, "seed": "tesla-fsd-eu"}` | `200 {"stage", "runId", "output": {…stage result…}}` |
| | unknown stage | `404 {"error":"unknown_stage"}` |
| | unsafe `runId` | `400 {"error":"invalid_run_id"}` |
| | `stage = publish` | `409 {"error":"publish_disabled"}` (publishing is never done here) |
| | the stage raised | `502 {"error":"stage_failed","stage","detail"}` |
| `GET /media-pipeline/stages`, `GET/POST /media-pipeline/runs[/{id}]` | legacy whole-run API | unchanged |

The stages are `news`, `script_dialogue`, `reference_cleanup`, `tts_two_speaker`, `audio_qa`, `asset_fetch`, `render_9x16` and `human_approval`. All stages of one run share the working directory `$MEDIA_PIPELINE_WORK/work/<runId>`.

## Configuration (twelve-factor, env only)

Every variable is loaded, defaulted and validated in one place: `media_pipeline/config.py` (`load_settings()`). No other module reads the environment. A missing or invalid value raises `ConfigError` at startup.

| Variable | Default | Meaning |
|---|---|---|
| `MEDIA_PIPELINE_ENV` | `dev` | `dev`, `test` or `prod`. In `prod`, `MEDIA_PIPELINE_HOST` and `MEDIA_PIPELINE_WORK` are **required**. |
| `MEDIA_PIPELINE_HOST` | loopback (dev/test only) | bind address. It is required in prod. |
| `MEDIA_PIPELINE_PORT` | `8010` | bind port (1-65535) |
| `MEDIA_PIPELINE_WORK` | system temp dir (dev/test only) | run store and per-run working directories. It is required in prod. |
| `MEDIA_PIPELINE_FIXTURE` | bundled `fixtures/tesla_fsd_eu.json` | story fixture for the `news` stage |
| `DEN_MEDIA_FEMALE_REF` | none | consented local voice reference. It is never committed. |
| `MEDIA_PIPELINE_TTS_HOOK`, `MEDIA_PIPELINE_RENDER_HOOK` | none | executables that receive `<work> <runId>` and print JSON |
| `DEN_MEDIA_ASSETS_MANIFEST` | none | licensed asset manifest (JSONL) |

Secrets, keys, tokens and `.env` files are gitignored. See `.env.example`.

## Run and test

```bash
PYTHONPATH=. python3 -m media_pipeline.httpapi                # serves on MEDIA_PIPELINE_HOST:MEDIA_PIPELINE_PORT
PYTHONPATH=. python3 -m media_pipeline.cli --stage news --run-id local --work-dir /tmp/mp --seed tesla-fsd-eu
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
PYTHONPATH=. .venv/bin/python -m coverage run --branch --source=media_pipeline -m unittest discover -s tests -v
.venv/bin/python -m coverage report -m
```

The tests cover three levels: unit (`test_config`, `test_stage_units`, `test_stages`), functional (`test_cli_functional`) and integration (`test_httpapi_contract`, a real HTTP server). CI runs on the free self-hosted Mac runner (`copur-free`), and the build fails if branch coverage drops below the gate or the test count drops below `tests/MIN_TEST_COUNT`.
