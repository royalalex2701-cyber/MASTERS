#!/usr/bin/env bash
set -euo pipefail
mkdir -p outputs scratch
pw.x -in inputs/ecutwfc_050_ecutrho_0410.in | tee outputs/ecutwfc_050_ecutrho_0410.out
pw.x -in inputs/ecutwfc_060_ecutrho_0490.in | tee outputs/ecutwfc_060_ecutrho_0490.out
pw.x -in inputs/ecutwfc_070_ecutrho_0570.in | tee outputs/ecutwfc_070_ecutrho_0570.out
pw.x -in inputs/ecutwfc_080_ecutrho_0650.in | tee outputs/ecutwfc_080_ecutrho_0650.out
