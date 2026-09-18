#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp
input="tashiro_pe_S1_fixed_cell.in"
output="tashiro_pe_S1_fixed_cell.out"
mpirun -np 4 pw.x -in "$input" | tee "$output"
grep -q "JOB DONE" "$output"
grep -q "End of BFGS Geometry Optimization" "$output"
echo "TASHIRO_PE_S1_FIXED_CELL_OK"
