#!/usr/bin/env bash
set -euo pipefail
mkdir -p outputs scratch
pw.x -in inputs/kgrid_2x3x5.in | tee outputs/kgrid_2x3x5.out
pw.x -in inputs/kgrid_3x4x8.in | tee outputs/kgrid_3x4x8.out
pw.x -in inputs/kgrid_4x6x10.in | tee outputs/kgrid_4x6x10.out
