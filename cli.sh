#!/usr/bin/env bash
# One entry point for the Potsdam submission: the twin, the PangeAI pipeline, the bonus model and the film.
# ./cli.sh help lists the commands (each is a cmd_* function below, documented by the "##" line above it).
#
#   PORT=9000 ./cli.sh       use another port (a leftover twin server on the port is stopped;
#                            if something else holds it, the next free port is used)
#   OPEN=0 ./cli.sh          don't open the browser
#   PY=/path/to/python       the Python for the data scripts (default: .venv, made by ./cli.sh venv)
#   DEMOREEL=/path/to/hv.py  the demoreel script for ./cli.sh film (default: the installed Claude Code plugin)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
TWIN="$ROOT/twin"
PORT="${PORT:-8124}"
URL="http://localhost:$PORT/"
PYDEPS=(numpy shapely h3 scipy rasterio scikit-learn pyarrow pillow)
FILM="potsdam-vs-the-earth"

# ------------------------------------------------------------------ helpers
need() { command -v "$1" >/dev/null || { echo "error: $1 not found on PATH${2:+ ($2)}" >&2; exit 1; }; }
need_cargo() { need cargo "install Rust from https://rustup.rs"; }
pipeline() { (cd "$TWIN" && cargo run --release -q -p pipeline -- potsdam "$@"); }

# Python with the scientific packages: $PY, else .venv, else the older /tmp venv
sci_python() {
  if [ -n "${PY:-}" ]; then echo "$PY"
  elif [ -x "$ROOT/.venv/bin/python" ]; then echo "$ROOT/.venv/bin/python"
  elif [ -x /tmp/simcity-venv/bin/python ]; then echo /tmp/simcity-venv/bin/python
  else echo "error: no Python with ${PYDEPS[*]} (run ./cli.sh venv)" >&2; exit 1; fi
}
# run a repo script: plain python3 for the standard-library ones, the venv for the rest
std() { need python3; exec python3 -I "$ROOT/$1" "${@:2}"; }
sci() { exec "$(sci_python)" -I "$ROOT/$1" "${@:2}"; }

demoreel() {
  local hv="${DEMOREEL:-$(ls -d "$HOME"/.claude/plugins/cache/demoreel/demoreel/*/skills/demoreel/scripts/hv.py 2>/dev/null | sort -V | tail -1)}"
  [ -n "$hv" ] || { echo "error: demoreel not found (install the plugin, or set DEMOREEL=/path/to/hv.py)" >&2; exit 1; }
  echo "$hv"
}

open_later() {
  [ "${OPEN:-1}" = 1 ] || return 0
  local opener; opener="$(command -v open || command -v xdg-open || true)"
  [ -n "$opener" ] || return 0
  # open once the server answers, without blocking it
  ( for _ in $(seq 60); do curl -fsS -o /dev/null "$URL" 2>/dev/null && { "$opener" "$URL"; exit; }; sleep 0.5; done ) &
}

# make $PORT usable: stop a leftover twin server on it, or move to the next free port
claim_port() {
  command -v lsof >/dev/null || return 0
  local pid cwd
  while pid="$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | head -1)" && [ -n "$pid" ]; do
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')"
    if [ "$cwd" = "$TWIN/web" ]; then
      echo "==> stopping old twin server on :$PORT (pid $pid)"
      kill "$pid"
      for _ in $(seq 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
      kill -0 "$pid" 2>/dev/null && kill -9 "$pid"
      sleep 0.25
    else
      echo "==> port $PORT is taken by pid $pid ($(ps -o comm= -p "$pid" 2>/dev/null)); trying $((PORT + 1))"
      PORT=$((PORT + 1))
    fi
  done
  URL="http://localhost:$PORT/"
}

serve() {
  claim_port
  echo "==> Potsdam twin on $URL  (Ctrl-C to stop; add ?gl=1 for WebGL2)"
  open_later
  exec "$TWIN/web/serve.sh" "$@" "$PORT"
}

# ------------------------------------------------------------------ the twin
## serve       serve the committed build on http://localhost:8124/ (static, python3 only; the default)
cmd_serve() { need python3; serve --static; }

## api         serve with the Rust API server (/api/v1, marks in twin/marks.sqlite)
cmd_api() { need_cargo; serve; }

## build       rebuild all Potsdam data (Rust, duckdb, network), then serve
cmd_build() { need_cargo; need duckdb "brew install duckdb"; pipeline all; serve --static; }

## hazards     rebuild only the hazard layers and recompress, then serve
cmd_hazards() { need_cargo; pipeline layers && pipeline compress; serve --static; }

## test        Rust tests, then a headless-Chrome check against a temporary server
cmd_test() {
  need_cargo; need python3; need node
  (cd "$TWIN" && cargo test -q -p api -p tilefmt)
  claim_port
  "$TWIN/web/serve.sh" --static "$PORT" >/dev/null 2>&1 &
  local srv=$!; trap 'kill $srv 2>/dev/null' EXIT
  for _ in $(seq 60); do curl -fsS -o /dev/null "$URL" 2>/dev/null && break; sleep 0.5; done
  node "$TWIN/web/tools/shoot.cjs" --city potsdam --port "$PORT"
}

# ------------------------------------------------------------------ PangeAI
## login       sign in to PangeAI once (token in .env, git-ignored)
cmd_login() { std scripts/pangeai.py login; }

## replay      re-run logged PangeAI calls (all, or --only ID ...); the same call_id must come back
cmd_replay() { std scripts/pangeai.py replay "$@"; }

## venv        make .venv with the Python packages the data scripts and the model need (uv)
cmd_venv() { need uv "https://docs.astral.sh/uv/"; uv venv "$ROOT/.venv" && uv pip install --python "$ROOT/.venv/bin/python" "${PYDEPS[@]}"; }

## design      rebuild the 2031 design from the PangeAI exports (scripts/21_design_hex.py, no calls)
cmd_design() { sci scripts/21_design_hex.py "$@"; }

## judge       save the design (save_shapes) and score it (read_sites); --from-log: rebuild design.json, no calls
cmd_judge() { sci scripts/22_judge_design.py "$@"; }

## projects    power, transport, shade, shelters and green (scripts/23_projects.py, calls PangeAI), then PROJECTS.md
cmd_projects() { "$(sci_python)" -I "$ROOT/scripts/23_projects.py" "$@" && std scripts/24_projects_md.py; }

## model       bonus model in rlx: Sentinel-2 -> model/finds.geojson (model/train_rlx.py; --source dop: the 2 m aerial version)
cmd_model() { sci model/train_rlx.py "$@"; }

## aerial      fetch the 2 m aerial photos for the high-res model (model/aerial.py, LGB WMS, cached)
cmd_aerial() { sci model/aerial.py "$@"; }

## sentinel    pull a Sentinel-2 scene (find_scenes, logged) into data/raw/scenes and the twin: [--year Y | --start D --end D] [--list]
cmd_sentinel() { sci model/sentinel.py "$@"; }

## twinlayers  rebuild the twin's Sentinel-2, land cover, model and PangeAI grid layers (model/twin_layers.py, no calls)
cmd_twinlayers() { "$(sci_python)" -I "$ROOT/model/twin_layers.py" "$@" && { command -v cargo >/dev/null && pipeline compress || true; } && touch "$TWIN/web/data/potsdam/index.json"; }

# ------------------------------------------------------------------ the submission
## report      write the README's results from the verified receipts; --check only compares
cmd_report() { std scripts/report.py "$@"; }

## receipts    log/RECEIPTS.md: every PangeAI ID in the order the work used them, for the judges; --check only compares
cmd_receipts() { std scripts/receipts.py "$@"; }

## validate    check the submission against the brief (--online re-runs every call, --twin plays the twin)
cmd_validate() { std scripts/validate.py "$@"; }

## film        build the one-minute film (demoreel) and zip it into film/
cmd_film() {
  need ffmpeg "brew install ffmpeg"; need node; need zip; need python3
  DEMOREEL="$(demoreel)" python3 "$ROOT/pangeai-video/build_film.py" "$@"   # demoreel's build, with a shorter intro and outro
  local cut; cut="$(ls -t "$ROOT"/pangeai-video/out/*.mp4 | head -1)"
  mkdir -p "$ROOT/film"
  rm -f "$ROOT/film/$FILM.zip"
  (cd "$(dirname "$cut")" && zip -q -j "$ROOT/film/$FILM.zip" "$(basename "$cut")")
  echo "==> film/$FILM.zip ($(basename "$cut"))"
}

## site        build the static site as Vercel does (twin/build_site.py -> public/) and serve it
cmd_site() {
  need python3
  python3 -I "$TWIN/build_site.py" --out "$ROOT/public"
  claim_port
  echo "==> static site on $URL  (Ctrl-C to stop)"
  open_later
  cd "$ROOT/public" && exec python3 -m http.server "$PORT"
}

## help        this list
cmd_help() {
  sed -n '2,3p' "$0" | sed 's/^# \{0,1\}//'
  echo
  grep '^## ' "$0" | sed 's/^## /  .\/cli.sh /'
  echo
  awk 'NR >= 5 && /^#/ { sub(/^# ?/, ""); print; next } NR >= 5 { exit }' "$0"
}

# ------------------------------------------------------------------ dispatch
cmd="${1:-serve}"; [ $# -gt 0 ] && shift
case "$cmd" in
  static) cmd=serve ;;
  layers) cmd=hazards ;;
  -h|--help) cmd=help ;;
esac
declare -F "cmd_$cmd" >/dev/null || { echo "unknown command: $cmd (try ./cli.sh help)" >&2; exit 1; }
"cmd_$cmd" "$@"
