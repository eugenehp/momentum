#!/usr/bin/env bash
# One entry point for the Potsdam twin.
#
#   ./cli.sh                 serve the committed build on http://localhost:8124/ (static, python3 only)
#   ./cli.sh api             serve with the Rust API server (/api/v1, marks in twin/marks.sqlite)
#   ./cli.sh build           rebuild all Potsdam data (Rust, duckdb, network), then serve
#   ./cli.sh hazards         rebuild only the hazard layers and recompress, then serve
#   ./cli.sh test            Rust tests, then a headless-Chrome check against a temporary server
#
#   PORT=9000 ./cli.sh       use another port
#   OPEN=0 ./cli.sh          don't open the browser
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
TWIN="$ROOT/twin"
PORT="${PORT:-8124}"
URL="http://localhost:$PORT/"

need() { command -v "$1" >/dev/null || { echo "error: $1 not found on PATH${2:+ ($2)}" >&2; exit 1; }; }
pipeline() { (cd "$TWIN" && cargo run --release -q -p pipeline -- potsdam "$@"); }

open_later() {
  [ "${OPEN:-1}" = 1 ] || return 0
  local opener; opener="$(command -v open || command -v xdg-open || true)"
  [ -n "$opener" ] || return 0
  # open once the server answers, without blocking it
  ( for _ in $(seq 60); do curl -fsS -o /dev/null "$URL" 2>/dev/null && { "$opener" "$URL"; exit; }; sleep 0.5; done ) &
}

serve() {
  echo "==> Potsdam twin on $URL  (Ctrl-C to stop; add ?gl=1 for WebGL2)"
  open_later
  exec "$TWIN/web/serve.sh" "$@" "$PORT"
}

case "${1:-serve}" in
  serve|static)
    need python3
    serve --static ;;
  api)
    need cargo "install Rust from https://rustup.rs"
    serve ;;
  build)
    need cargo "install Rust from https://rustup.rs"; need duckdb "brew install duckdb"
    pipeline all
    serve --static ;;
  hazards|layers)
    need cargo "install Rust from https://rustup.rs"
    pipeline layers && pipeline compress
    serve --static ;;
  test)
    need cargo "install Rust from https://rustup.rs"; need python3; need node
    (cd "$TWIN" && cargo test -q -p api -p tilefmt)
    "$TWIN/web/serve.sh" --static "$PORT" >/dev/null 2>&1 &
    srv=$!; trap 'kill $srv 2>/dev/null' EXIT
    for _ in $(seq 60); do curl -fsS -o /dev/null "$URL" 2>/dev/null && break; sleep 0.5; done
    node "$TWIN/web/tools/shoot.cjs" --city potsdam --port "$PORT" ;;
  -h|--help|help)
    sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//' ;;
  *)
    echo "unknown command: $1 (try ./cli.sh help)" >&2; exit 1 ;;
esac
