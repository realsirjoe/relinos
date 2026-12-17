#!/bin/bash

set -m
source ~/.relinos/env/bin/activate

[ -f ~/.relinos/config ] && export $(cat ~/.relinos/config | xargs)

uvicorn relinos.browser_worker:app --host 127.0.0.1 --port "${BROWSER_WORKER_PORT:-18765}" --loop asyncio &
PID1=$!
uvicorn relinos.main:app --host 0.0.0.0 --port "${PORT:-8032}" --loop asyncio &
PID2=$!

trap 'kill -INT $PID1 $PID2 2>/dev/null; wait' INT TERM
wait
