#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp
input="masters_S1_fixed_cell.in"
output="masters_S1_fixed_cell.out"
mpirun -np 4 pw.x -in "$input" | tee "$output"
grep -q "JOB DONE" "$output"
grep -q "End of BFGS Geometry Optimization" "$output"
echo "MASTERS_S1_FIXED_CELL_OK"
