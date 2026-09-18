#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp/seed0070

input="seed_0070_pbe_d3_relax.in"
output="seed_0070_pbe_d3_relax.out"

echo "Running fixed-cell PBE-D3 relaxation for seed_0070 ..."
mpirun -np 4 pw.x -in "$input" | tee "$output"

if ! grep -q "JOB DONE" "$output"; then
  echo "FAILED: QE did not reach JOB DONE"
  exit 1
fi

echo
grep -E "End of BFGS Geometry Optimization|Final energy|Total force" "$output" | tail -n 8 || true
echo "QE_SEED0070_FIXED_CELL_RELAX_OK"
