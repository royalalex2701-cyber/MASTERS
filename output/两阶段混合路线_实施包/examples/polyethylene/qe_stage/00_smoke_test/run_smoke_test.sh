#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp
echo "Starting PE PBE-D3 Quantum ESPRESSO smoke test with 4 MPI processes..."
mpirun -np 4 pw.x -in seed_0070_pbe_d3_scf_smoke.in | tee seed_0070_pbe_d3_scf_smoke.out
echo
if grep -q "JOB DONE" seed_0070_pbe_d3_scf_smoke.out; then
  echo "QE_PBE_D3_SMOKE_TEST_OK"
else
  echo "QE_PBE_D3_SMOKE_TEST_FAILED"
  exit 1
fi
