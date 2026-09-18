#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "scratch/masters_S2a_transverse"
mpirun -np 4 pw.x -in masters_S2a_transverse.in | tee masters_S2a_transverse.out
grep -q "JOB DONE" masters_S2a_transverse.out
grep -q "End of BFGS Geometry Optimization" masters_S2a_transverse.out
echo "MASTERS_S2A_TRANSVERSE_OK"
