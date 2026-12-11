#!/bin/bash
# AS50 TCI practice with the simulated pump (no hardware): the "AS50 TCI 연습" app opens this in Terminal.
exec "$(dirname "$0")/run_bench_mac.command" --sim "$@"
