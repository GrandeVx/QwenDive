#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export QWENDIVE_SYNC=1
exec ./demo.command native-actions
