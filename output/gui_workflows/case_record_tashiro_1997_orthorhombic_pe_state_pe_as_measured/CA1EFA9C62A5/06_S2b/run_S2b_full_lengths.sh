#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "scratch/masters_S2b_full_lengths"
mpirun -np 4 pw.x -in masters_S2b_full_lengths.in | tee masters_S2b_full_lengths.out
grep -q "JOB DONE" masters_S2b_full_lengths.out
grep -q "End of BFGS Geometry Optimization" masters_S2b_full_lengths.out
echo "MASTERS_S2B_FULL_LENGTHS_OK"
