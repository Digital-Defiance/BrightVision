# Local LLM setup (recommended)

BrightVision is **privacy-first**: the default path is a **local** model on your machine via [Ollama](https://ollama.com/), not rented cloud inference.

## Built into the desktop app (no `local-llm.sh`)

BrightVision does **not** shell out to the separate [local-llm](https://github.com/Digital-Defiance/local-llm) repo or `local-llm.sh`. Local inference is built in:

| Layer | What it does |
|-------|----------------|
| **Rust (Tauri)** | **Terminal → Local LLM** — start/stop Ollama, pull model, preload `keep_alive: -1`, ping, refresh |
| **Python (`bright-vision-core`)** | **Terminal → Start** — spawns the headless API; chat turns call Ollama through LiteLLM (`ollama_chat/…`) |

You only need **Ollama** installed plus a small env file (below). Use the in-app **Local LLM** panel or enable **Auto before session** (default).

### What **Start Local LLM** does (Rust)

1. Ensure Ollama is running (starts `ollama serve` on macOS when needed)
2. `ollama pull` your chat model if missing
3. Preload with `keep_alive: -1` when the model is not already in `/api/ps`
4. Refresh `keep_alive` only when the model is already loaded (fast path)

### Dynamic model tiering (#39)

**Settings → Local model router** (Ollama sessions only) classifies each prompt and picks from the **model hopper**: enable **fast**, **code**, and **think** models (toggle per row), set role, reorder priority. Each row has a **Think** toggle for LiteLLM `think` on that model (defaults: on for think tier, off for fast/code). Empty code id uses your main LLM model. Fast tier uses `keep_alive: 5m`; code/think use `keep_alive: -1` (stay loaded during implement/agent loops).

The router **turns on automatically** when your session model is Ollama and at least one **fast** hopper model is enabled. Opt out with **Settings → Local model router** off, or `MODEL_ROUTER=0` in env.

**Configure from disk** (optional) — add to `local-llm.env`:

```bash
# MODEL_ROUTER=0   # opt out of auto router
MODEL_ROUTER=1
FAST_MODEL=deepseek-coder:6.7b
CODE_MODEL=qwen3.6:27b-q4_K_M
THINK_MODEL=deepseek-r1:32b
```

Tags are bare Ollama names (no `ollama_chat/` prefix). `HEAVY_MODEL` is a legacy alias for `CODE_MODEL`. Omit `CODE_MODEL` to use `DATA_MODEL` / the session LLM for the code tier. Then **Settings → Ollama env files → Sync from env files** (overwrites hopper + router flag) or rely on launch **fill empty** for unset hopper slots.

On **Terminal → Start** with the router enabled, BrightVision pulls only the resolved fast/code/think tags (not every hopper row) so startup stays fast when `OLLAMA_MAX_LOADED_MODELS=1`.

**Routing rules (Vision):** Turn context drives role choice — implement/`/agent` → **code**; spec inject / architect / debug keywords → **think**; UI wording → **fast**. When live session context plus a completion reserve would exceed the **fast model’s `max_input_tokens`**, the router picks **code** even for short messages. Middle-band code tasks default **code** when context fits (auto-escalate fast→code→think on failure if enabled).

**Implement / `/agent` coding turns** always use the **code** tier (not think — tool calling). On machines with ample RAM (e.g. 32–64 GB), assign a **capable code model** to that tier (e.g. Qwen2.5-Coder **14B+**). **7B** coder models often loop on ContextManager without `EditText`; they are fine for fast chat, not reliable for spec-focus implement turns.

**Per-model LiteLLM params:** Each hopper row can set **LiteLLM params (JSON)** — e.g. `{"top_p": 0.9}` — applied when that model is routed. The **Think** toggle still owns `think` (overrides any `think` key in the JSON). Global Settings **extraParams** apply to every model as a base; omit `think` there when the router is on.

**Headless** (`bright-vision-core-serve` without the desktop UI): use `BRIGHT_VISION_MODEL_ROUTER=1`, `BRIGHT_VISION_FAST_MODEL=ollama_chat/…`, optional `BRIGHT_VISION_CODE_MODEL` / `BRIGHT_VISION_THINK_MODEL` (or legacy `BRIGHT_VISION_HEAVY_MODEL`) — see [ROADMAP.md](./ROADMAP.md#39--local-model-router).

### What **Start session** does (Python)

1. Optionally runs **Start Local LLM** first (if **Auto before session** is on)
2. Spawns `bright-vision-core-serve` on `http://127.0.0.1:8741`
3. Opens a workspace session; your chat messages hit the core over HTTP/SSE

## Configuration files

Vision loads env keys from these paths (**later files win**). Settings → **local-llm directory** applies last.

1. `~/.config/local-llm/env`
2. `$LOCAL_LLM_DIR/local-llm.env` (if set)
3. `$BRIGHT_VISION_ROOT/local-llm.env` (if set)
4. **`./local-llm.env`** at the BrightVision repo root (recommended; copy from `local-llm.env.example`)
5. `./local-llm/local-llm.env` (optional legacy folder layout)
6. `~/local-llm/local-llm.env`
7. **Settings → local-llm directory** — `local-llm.env` inside that path

The old **`local-llm` symlink** to the separate git repo is **not** required. If you still use `local-llm.sh` for Qdrant/indexed workflows, point it at the same `DATA_MODEL` / `OLLAMA_HOST` values (e.g. via `~/.config/local-llm/env`).

### Example `local-llm.env` (repo root)

```bash
cp local-llm.env.example local-llm.env
# edit DATA_MODEL and OLLAMA_HOST
```

```bash
OLLAMA_HOST=http://127.0.0.1:11434
DATA_MODEL=qwen3.6:27b-q4_K_M
# Optional — model router (see § Dynamic model tiering)
# MODEL_ROUTER=1
# FAST_MODEL=deepseek-coder:6.7b
# CODE_MODEL=qwen3.6:27b-q4_K_M
# THINK_MODEL=deepseek-r1:32b
```

| Variable | BrightVision setting |
|----------|----------------------|
| `OLLAMA_HOST` | **Ollama API base** → injected as `OLLAMA_API_BASE` when spawning the core |
| `DATA_MODEL` / `LLM_MODEL` / `CHAT_MODEL` | **LLM model** as `ollama_chat/<tag>` |
| `FAST_MODEL` | **Model router** — fast-tier Ollama tag (hopper) |
| `CODE_MODEL` | **Model router** — code/implement tier tag |
| `HEAVY_MODEL` | Legacy alias for `CODE_MODEL` |
| `THINK_MODEL` | **Model router** — reasoning tier tag (optional) |
| `MODEL_ROUTER` | `0` / `false` — opt out of auto router; `1` / `true` — force on when syncing env |
| `FAST_THINK` | Optional `0` / `1` — LiteLLM `think` for **fast** hopper row (default off by tier) |
| `CODE_THINK` | Optional `0` / `1` — LiteLLM `think` for **code** hopper row (default off by tier) |

| `FAST_REASONING_STRENGTH` / `CODE_REASONING_STRENGTH` / `THINK_REASONING_STRENGTH` | Optional `low` / `medium` / `high` / `xhigh` — Muse Glimmer reasoning strength per tier (see below) |
| `{TIER}_MODEL_REASONING_STRENGTH`, `{TIER}_MODEL_{N}_REASONING_STRENGTH` | Per-slot override (slot 0 / slots 1–9), same pattern as `*_MODEL_THINK` |
| `REASONING_STRENGTH_MODELS` | Comma-separated model-name substrings that receive the line (default `glimmer`) |
**Think tier** (`THINK_MODEL`) defaults to thinking **on** — there is no `THINK_THINK` env var. Override in Settings hopper (Think toggle or JSON) if needed.

On launch, Vision **fills empty** fields from those files (including hopper fast/code/think when router slots are empty). Use **Settings → Ollama env files → Sync from env files** to overwrite model, Ollama base, and router hopper from disk, then **Start Local LLM** and **Ping stack** in the same section (same as **Terminal → Local LLM**). **Save** (persists Settings), then **Terminal → Start** (session).

## Reasoning strength (Muse Glimmer)

`muse-glimmer-1.5-30b` reasons on every turn and defaults to its maximum level (`Reasoning strength: 512`). **LM Studio ignores request-level reasoning params for this model** (`reasoning_effort`, `chat_template_kwargs.reasoning_effort`, `reasoning.effort` all still render 512). The chat template only appends its own line when the system/developer text does not already contain `reasoning strength:` (case-insensitive), so BrightVision puts `Reasoning strength: N.` at the start of the system prompt.

| Level | N | Measured on one coding prompt |
|-------|---|-------------------------------|
| `low` | 8 | 160 tokens / 12 s |
| `medium` | 32 | 412 tokens / 31 s |
| `high` | 256 | 855 tokens / 91 s |
| `xhigh` | 512 (default) | 979 tokens / 83 s |

Meta recommends `high` or `xhigh` for coding and agentic work. Recommended: `CODE_REASONING_STRENGTH=high`, `THINK_REASONING_STRENGTH=xhigh`.

- Applied per routed turn (code, think, fast tiers) when the **model router** is on, via `bright_vision_core/reasoning_strength.py`. Per-slot keys beat the tier key.
- Unset (or an invalid value) adds nothing; the model default applies.
- Only model names containing `glimmer` get the line (override with `REASONING_STRENGTH_MODELS`), so Qwen and others never receive it.
- Check with `lms log stream -s model --filter input`: the rendered system prompt must show the configured number once.

## Quick path (macOS)

```bash
# 1. Install Ollama from https://ollama.com/

# 2. In the BrightVision repo
cp local-llm.env.example local-llm.env
# edit DATA_MODEL

# 3. BrightVision → Settings → Sync from env files (or launch fill-empty)
#    Terminal → Local LLM → Start
#    Terminal → Start (session)
# Optional: MODEL_ROUTER + FAST_MODEL / HEAVY_MODEL in local-llm.env
```

Or leave **Auto before session** on and use **Terminal → Start** once.

## Ping stack (UI: **Ping stack**)

**Ping stack** (formerly “Ping LLM”) runs two checks (no repo edits). It does **not** start the Vision API:

1. **Ollama** — `/api/tags`, `/api/ps`, then a 1-token `/api/generate` probe.
2. **Vision API** — `GET {coreApiUrl}/health` (default `http://127.0.0.1:8741`).

### Ping status: LLM OK and Vision API not running

| Part | Meaning |
|------|---------|
| **LLM OK (Nms)** | Ollama is up, your model is pulled, and a tiny generate succeeded — local inference works. |
| **Vision API not running** | `bright-vision-core-serve` is not listening on `:8741` yet. That is normal when the session is **Stopped**. The UI shows a **warning** (not green) with the connect error when available. |

Fix: **Settings → Start Vision API** (HTTP only) or **Terminal → Start** (API + coding session). **Ping stack** again; you should see **Vision API OK**. Local LLM (**Start Local LLM**), the API, and the session (**Start**) are separate steps unless **Auto before session** is on.

**Not in /api/ps** only means the model is not loaded in RAM; ping can still pass if the tag is pulled.

## Why a model sometimes unloads

See previous troubleshooting themes: Ollama default TTL, **Unload** in the app, `OLLAMA_MAX_LOADED_MODELS=1` when Vision starts `ollama serve`. Chat turns now send `keep_alive: -1` via LiteLLM. Machine-wide: `export OLLAMA_KEEP_ALIVE=-1` before `ollama serve`.

## Do you need `local-llm.sh`?

**No**, for BrightVision desktop use. **Yes**, only if you separately run the **local-llm** repo for indexed/Qdrant stacks (`./local-llm.sh start indexed`). That script is unrelated to the in-app **Start Local LLM** button.
