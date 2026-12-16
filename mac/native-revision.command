#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export QWENDIVE_REVISE=1
exec ./demo.command native-actions
