#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source realtime/host.sh
case "${1:-}" in
    mac)
        command -v swift >/dev/null
        python3 -m venv .venv
        .venv/bin/python -m pip install --only-binary=:all: -r requirements.txt sounddevice==0.5.6
        .venv/bin/python -c 'import PIL, sounddevice'
        swift mac/desktop.swift --self-test
        ;;
    spark)
        echo "Setting up pinned Venus weights and Python dependencies on $OMNI_HOST"
        ssh -oBatchMode=yes -- "$OMNI_HOST" 'bash -s' < realtime/setup-spark.sh
        ssh -oBatchMode=yes -- "$OMNI_HOST" 'python3 -' < realtime/checkpoint.py
        bash realtime/install.sh
        ;;
    doctor)
        .venv/bin/python -c 'import PIL, sounddevice'
        swift mac/desktop.swift --self-test
        echo "Checking private worker on $OMNI_HOST. Cold starts can take several minutes."
        .venv/bin/python - <<'PY'
from realtime.link import connect
with connect() as link:
    for profile in ("studio","live"):
        link.start(profile)
        print(link.info["model"], profile, link.block_ms, "ms audio ready")
PY
        ;;
    *) echo "Usage: bash setup.sh mac | spark | doctor"; exit 2 ;;
esac
