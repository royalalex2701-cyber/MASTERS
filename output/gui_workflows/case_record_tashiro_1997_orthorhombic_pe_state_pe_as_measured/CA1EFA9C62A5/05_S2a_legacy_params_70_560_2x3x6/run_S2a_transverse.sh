#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp
mpirun -np 4 pw.x -in tashiro_pe_S2a_transverse.in | tee tashiro_pe_S2a_transverse.out
grep -q "JOB DONE" tashiro_pe_S2a_transverse.out
grep -q "End of BFGS Geometry Optimization" tashiro_pe_S2a_transverse.out
echo "TASHIRO_PE_S2A_TRANSVERSE_OK"
