#!/bin/bash
# Install beside the existing offline model and its Python wheels.
set -eu
cd "$(dirname "$0")/.."
source realtime/host.sh
cd realtime
host=${OMNI_HOST:-qwendive-spark}
ssh -oBatchMode=yes -- "$host" 'umask 077; mkdir -p qwendive-realtime'
scp -q -oBatchMode=yes service.py pipeline.py venus_stream.py venus_mel.py duplex.py venus.py venus_fast.py venus_graph.py low_precision.py fp8_probe.py connect.py start.sh ../omni/{grammar,worker}.py "$host:qwendive-realtime/"
ssh -oBatchMode=yes -- "$host" 'bash qwendive-realtime/start.sh'
