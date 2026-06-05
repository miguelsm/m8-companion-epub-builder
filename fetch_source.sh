#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
mkdir -p source
cd source

wget \
  --mirror \
  --convert-links \
  --adjust-extension \
  --page-requisites \
  --no-parent \
  https://cs.uwaterloo.ca/~plragde/flane/TM8C/
