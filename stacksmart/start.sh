#!/bin/bash

# Runs StackSmart on this computer: website on port 3000, API on port 8000.
#   ./start.sh               install anything missing, then start both
#   ./start.sh --setup-only  install only
# Press Ctrl+C to stop both.

ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="$ROOT/backend/.venv"
BACKEND_PID=""
FRONTEND_PID=""

fail() {
    echo "Error: $1" >&2
    exit 1
}

port_in_use() {
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

stop_all() {
    trap - EXIT INT TERM
    echo ""
    echo "Stopping..."
    # shellcheck disable=SC2086
    kill $BACKEND_PID $FRONTEND_PID 2>/dev/null
    wait 2>/dev/null
}

# Waits up to 90 seconds for a page to answer.
wait_for() {
    for _ in $(seq 90); do
        curl -fs -o /dev/null --max-time 20 "$1" && return 0
        kill -0 "$2" 2>/dev/null || return 1
        sleep 1
    done
    return 1
}

for tool in python3 npm curl; do
    command -v "$tool" >/dev/null || fail "$tool is not installed."
done

# --- Install what is missing or out of date ---
if [ ! -x "$VENV/bin/python" ]; then
    echo "Creating the Python environment..."
    python3 -m venv "$VENV" || fail "Could not create it. Try: sudo apt install python3-venv"
fi
if [ ! -f "$VENV/.installed" ] || [ "$ROOT/backend/requirements.txt" -nt "$VENV/.installed" ]; then
    echo "Installing backend packages..."
    "$VENV/bin/python" -m pip install -q -r "$ROOT/backend/requirements.txt" || fail "Backend install failed."
    touch "$VENV/.installed"
fi
if [ ! -x "$ROOT/frontend/node_modules/.bin/next" ] ||
    [ "$ROOT/frontend/package-lock.json" -nt "$ROOT/frontend/node_modules/.package-lock.json" ]; then
    echo "Installing frontend packages..."
    (cd "$ROOT/frontend" && npm install --no-audit --no-fund) || fail "Frontend install failed."
    touch "$ROOT/frontend/node_modules/.package-lock.json"
fi

if [ "$1" = "--setup-only" ]; then
    echo "Setup complete."
    exit 0
fi

# --- Check before starting ---
[ -f "$ROOT/backend/.env" ] || fail "backend/.env is missing. See docs/ENVIRONMENT-SETUP.md"
[ -f "$ROOT/frontend/.env.local" ] || fail "frontend/.env.local is missing. See docs/ENVIRONMENT-SETUP.md"
for port in 3000 8000; do
    port_in_use "$port" && fail "Port $port is already in use. Close whatever is using it, then try again."
done

# --- Start ---
trap stop_all EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Starting StackSmart. The first load can take a minute..."
cd "$ROOT/backend" || fail "backend folder not found."
"$VENV/bin/python" -m uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!
cd "$ROOT/frontend" || fail "frontend folder not found."
./node_modules/.bin/next dev -p 3000 &
FRONTEND_PID=$!

wait_for http://localhost:8000/health "$BACKEND_PID" || fail "The API did not start. See the messages above."
wait_for http://localhost:3000 "$FRONTEND_PID" || fail "The website did not start. See the messages above."

echo ""
echo "StackSmart is running: http://localhost:3000"
echo "Press Ctrl+C to stop."
echo ""

wait -n
echo "One of the servers stopped. See the messages above."
exit 1
