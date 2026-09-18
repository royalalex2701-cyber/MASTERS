#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp/seed0070 tmp/seed0098

echo "candidate,total_energy_Ry,d3_energy_Ry" > high_accuracy_results.csv
for seed in 0070 0098; do
  input="seed_${seed}_high_accuracy.in"
  output="seed_${seed}_high_accuracy.out"
  echo "Running high-accuracy SCF for seed_${seed} ..."
  mpirun -np 4 pw.x -in "$input" | tee "$output"
  if ! grep -q "JOB DONE" "$output"; then
    echo "FAILED: seed_${seed}"
    exit 1
  fi
  energy=$(awk '/! *total energy/{value=$(NF-1)} END{print value}' "$output")
  d3=$(awk '/DFT-D3 Dispersion/{value=$(NF-1)} END{print value}' "$output")
  echo "seed_${seed},${energy},${d3}" >> high_accuracy_results.csv
done

e70=$(awk -F, '$1=="seed_0070"{print $2}' high_accuracy_results.csv)
e98=$(awk -F, '$1=="seed_0098"{print $2}' high_accuracy_results.csv)
delta=$(awk -v a="$e70" -v b="$e98" 'BEGIN{printf "%.6f", (b-a)*13.605693122994*1000.0}')

echo
cat high_accuracy_results.csv
echo "seed_0098_minus_seed_0070_meV_per_cell,${delta}"
echo "QE_TOP2_HIGH_ACCURACY_SCF_OK"
