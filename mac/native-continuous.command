#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export QWENDIVE_CONTINUOUS=1
exec ./demo.command native-desktop
