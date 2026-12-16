#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export QWENDIVE_RESPONSIVE=1
exec ./demo.command native-desktop
