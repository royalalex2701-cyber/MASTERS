#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p tmp

base="../00_smoke_test/seed_0070_pbe_d3_scf_smoke.in"
settings=("40 360" "50 400" "60 480" "70 560")
echo "ecutwfc_Ry,ecutrho_Ry,total_energy_Ry,d3_energy_Ry" > cutoff_results.csv

for setting in "${settings[@]}"; do
  read -r wfc rho <<< "$setting"
  tag="ecut_${wfc}_${rho}"
  mkdir -p "tmp/$tag"
  sed \
    -e "s/prefix = 'pe_seed0070_smoke'/prefix = 'pe_${tag}'/" \
    -e "s#outdir = './tmp'#outdir = './tmp/${tag}'#" \
    -e "s/ecutwfc = 40.0/ecutwfc = ${wfc}.0/" \
    -e "s/ecutrho = 320.0/ecutrho = ${rho}.0/" \
    "$base" > "${tag}.in"

  echo "Running ${tag} Ry ..."
  mpirun -np 4 pw.x -in "${tag}.in" | tee "${tag}.out"
  if ! grep -q "JOB DONE" "${tag}.out"; then
    echo "FAILED: ${tag}"
    exit 1
  fi
  energy=$(awk '/! *total energy/{value=$(NF-1)} END{print value}' "${tag}.out")
  d3=$(awk '/DFT-D3 Dispersion/{value=$(NF-1)} END{print value}' "${tag}.out")
  echo "${wfc},${rho},${energy},${d3}" >> cutoff_results.csv
done

echo
cat cutoff_results.csv
echo "QE_CUTOFF_CONVERGENCE_BATCH_OK"
