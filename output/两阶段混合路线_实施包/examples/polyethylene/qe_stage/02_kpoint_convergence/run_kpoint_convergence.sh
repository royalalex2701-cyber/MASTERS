#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp

base="../00_smoke_test/seed_0070_pbe_d3_scf_smoke.in"
grids=("1 2 4" "2 3 6" "3 5 9")
echo "kx,ky,kz,total_energy_Ry,d3_energy_Ry" > kpoint_results.csv

for grid in "${grids[@]}"; do
  read -r kx ky kz <<< "$grid"
  tag="k_${kx}_${ky}_${kz}"
  mkdir -p "tmp/$tag"
  sed \
    -e "s/prefix = 'pe_seed0070_smoke'/prefix = 'pe_${tag}'/" \
    -e "s#outdir = './tmp'#outdir = './tmp/${tag}'#" \
    -e "s/ecutwfc = 40.0/ecutwfc = 70.0/" \
    -e "s/ecutrho = 320.0/ecutrho = 560.0/" \
    -e "/K_POINTS automatic/{n;s/.*/${kx} ${ky} ${kz} 0 0 0/;}" \
    "$base" > "${tag}.in"

  echo "Running k-point grid ${kx}x${ky}x${kz} ..."
  mpirun -np 4 pw.x -in "${tag}.in" | tee "${tag}.out"
  if ! grep -q "JOB DONE" "${tag}.out"; then
    echo "FAILED: ${tag}"
    exit 1
  fi
  energy=$(awk '/! *total energy/{value=$(NF-1)} END{print value}' "${tag}.out")
  d3=$(awk '/DFT-D3 Dispersion/{value=$(NF-1)} END{print value}' "${tag}.out")
  echo "${kx},${ky},${kz},${energy},${d3}" >> kpoint_results.csv
done

echo
cat kpoint_results.csv
echo "QE_KPOINT_CONVERGENCE_BATCH_OK"
