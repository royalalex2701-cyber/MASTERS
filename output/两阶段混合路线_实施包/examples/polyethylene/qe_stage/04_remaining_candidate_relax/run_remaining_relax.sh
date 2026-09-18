#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp/seed0087 tmp/seed0098

echo "candidate,final_energy_Ry,bfgs_steps" > relax_results.csv

for seed in 0087 0098; do
  input="seed_${seed}_pbe_d3_relax.in"
  output="seed_${seed}_pbe_d3_relax.out"
  echo "Running fixed-cell PBE-D3 relaxation for seed_${seed} ..."
  mpirun -np 4 pw.x -in "$input" | tee "$output"

  if ! grep -q "JOB DONE" "$output"; then
    echo "FAILED: seed_${seed} did not reach JOB DONE"
    exit 1
  fi
  if ! grep -q "bfgs converged" "$output"; then
    echo "FAILED: seed_${seed} did not reach BFGS convergence"
    exit 1
  fi

  energy=$(awk '/Final energy/{value=$(NF-1)} END{print value}' "$output")
  steps=$(awk '/bfgs converged/{for(i=1;i<=NF;i++) if($i=="bfgs" && $(i+1)=="steps") value=$(i-1)} END{print value}' "$output")
  echo "seed_${seed},${energy},${steps}" >> relax_results.csv
done

echo
cat relax_results.csv
echo "QE_REMAINING_CANDIDATE_RELAX_BATCH_OK"
