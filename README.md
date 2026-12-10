# night-watch
BYTE CITY Mission 01 - Night Watch

Real-time fraud rule engine for Byte City Bank: `GET /health`, `POST /decide`.
Spec: `docs/Night_Watch_Problem_Statement.pdf`, `docs/Night_Watch_Rule_Language.pdf`.

## Layout

| File | What |
|---|---|
| `main.py` | HTTP routes, validation, `Session` (per-night state, seq sequencer, dispatch) |
| `common.py` | constants and small helpers |
| `features.py` | built-in facts and features (keyword table) |
| `engine.py` | condition evaluation, money pipeline, analyst verdicts |
| `compiler.py` | English rule text -> compiled rule (Claude), cached by text |

All state is in memory, so the service **must run with exactly one worker**.

## Run locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...          # needed to translate rule texts
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1
```

Without an API key, only rule texts listed in a fixtures file can be compiled:
`COMPILE_FIXTURES=tests/fixtures/night0_rules.json uvicorn main:app --port 8000 --workers 1`

## Test

```bash
python replay_night0.py http://localhost:8000 docs/Night_Watch_Night_0.json
bash tests/run_all.sh http://localhost:8000          # every tests/nights/*.json
python tests/load_test.py http://localhost:8000      # 5 nights x 30-event burst
```

The test nights need the server started with `COMPILE_FIXTURES=tests/fixtures/test_rules.json`.

## Deploy

Any host that runs a Docker image or a Procfile works (Render, Railway, Fly.io, a VM).

1. Create a web service from this repository.
   - Docker: the `Dockerfile` is used as is.
   - Buildpack/Procfile hosts: build `pip install -r requirements.txt`, start with the `Procfile` command
     `uvicorn main:app --host 0.0.0.0 --port $PORT --workers 1`.
2. Set the environment variable `ANTHROPIC_API_KEY` (secret).
3. Keep **one instance and one worker**. Turn off autoscaling and any "scale to zero"/sleep on idle
   if the plan allows it (the grader waits up to 90 s for `/health` before the first night only).
4. Check: `curl https://<host>/health` returns `{"status":"ok"}`, then
   `python replay_night0.py https://<host> docs/Night_Watch_Night_0.json` with the
   deployment started with `COMPILE_FIXTURES` unset should still pass (rules are translated by the model).
5. Keep the service up for the whole evaluation window (until 12 Dec, 10:00 PM).

Optional environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `NW_MODEL` / `NW_EFFORT` | `claude-opus-5-5` / `low` | primary translation model |
| `NW_FALLBACK_MODEL` / `NW_FALLBACK_EFFORT` | `claude-haiku-5-5` / `low` | faster model raced alongside |
| `NW_PRIMARY_DEADLINE` / `NW_TOTAL_DEADLINE` | `4.2` / `5.0` s | translation time budget |
| `NW_RULESET_WAIT` | `6.8` s | longest a money event waits for a ruleset, from its arrival |
| `COMPILE_FIXTURES` | unset | JSON file `{"<rule text>": {"when","then","stop"}}` preloaded into the compile cache |
| `NW_LOG_LEVEL` | `INFO` | log level |
