#!/bin/bash
# MapleStory EXP tracker. Usage: ./run.sh [--interval 2] [--calibrate]
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python -u tracker.py "$@"
