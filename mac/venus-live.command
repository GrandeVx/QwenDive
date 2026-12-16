#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
exec .venv/bin/python -u -m lab.venus_live
