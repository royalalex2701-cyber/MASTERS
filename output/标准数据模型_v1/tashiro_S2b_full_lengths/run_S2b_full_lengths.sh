#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp
mpirun -np 4 pw.x -in tashiro_pe_S2b_full_lengths.in | tee tashiro_pe_S2b_full_lengths.out
grep -q "JOB DONE" tashiro_pe_S2b_full_lengths.out
grep -q "End of BFGS Geometry Optimization" tashiro_pe_S2b_full_lengths.out
echo "TASHIRO_PE_S2B_FULL_LENGTHS_OK"
