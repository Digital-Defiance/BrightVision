#!/usr/bin/env sh
# Preflight for BrightVision self-dev (local Ollama + superproject workspace).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
# Repo-root cecli/ must not shadow the installed cecli package (docs/CECLI_PIN.md).
export PYTHONSAFEPATH=1

fail() {
  echo "dogfood-check: $*" >&2
  exit 1
}

step() {
  printf '\n== %s ==\n' "$1"
}

step "Repo layout"
test -f bright_vision_core/session.py || fail "missing bright_vision_core/session.py"
test -d cecli/cecli || fail "missing cecli submodule (git submodule update --init cecli)"

step "Python venv"
if [ ! -x .venv/bin/python3 ]; then
  echo "WARN: no .venv — run: source activate.sh"
else
  .venv/bin/python3 -c "import bright_vision_core, cecli" || fail "editable installs broken (source activate.sh)"
fi

step "Submodule workspace verify"
yarn verify:submodule

step "TypeScript unit + types"
yarn test:fast
yarn test:lab

if [ -x .venv/bin/python3 ]; then
  step "Cecli spec unit tests"
  yarn verify:cecli-spec

  step "Cecli hopper unit tests"
  yarn verify:cecli-hopper

  step "Bright core pytest"
  .venv/bin/python3 -m pytest \
    tests/core/test_workspace_paths.py \
    tests/core/test_headless_args.py \
    tests/core/test_superproject_integration.py \
    tests/core/test_superproject_dogfood.py \
    tests/core/test_roadmap_hints.py \
    tests/core/test_cecli_tool_json.py \
    tests/core/test_llm_sse.py \
    tests/core/test_ears_lint.py \
    tests/core/test_ears_index.py \
    tests/core/test_ears_trace.py \
    tests/core/test_http_ears_lint.py \
    tests/core/test_http_ears_index_trace.py \
    tests/core/test_generate_spec_parse.py \
    tests/core/test_http_generate_spec_mock.py \
    tests/core/test_http_steering_files.py \
    tests/core/test_spec_progress.py \
    tests/core/test_implement_progress.py \
    tests/core/test_implement_verify.py \
    -q
fi

step "Ollama (optional)"
if command -v curl >/dev/null 2>&1; then
  host="${OLLAMA_HOST:-http://127.0.0.1:11434}"
  host="${host%/}"
  if curl -sf "${host}/api/tags" >/dev/null 2>&1; then
    echo "PASS: Ollama reachable at ${host}"
    if [ -f local-llm.env ]; then
      echo "PASS: local-llm.env present"
    else
      echo "WARN: no local-llm.env — copy from local-llm.env.example"
    fi
  else
    echo "WARN: Ollama not reachable at ${host} (start Ollama before yarn tauri dev)"
  fi
else
  echo "SKIP: curl not found"
fi

printf '\nDogfood preflight OK. Next: yarn dogfood:agent (see docs/DOGFOOD.md)\n'
