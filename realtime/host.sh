# A private, single-line SSH destination for Finder launches. Never source its contents.
if [[ -z "${OMNI_HOST:-}" && -f .omni-host ]]; then
    OMNI_HOST=$(cat .omni-host)
fi
export OMNI_HOST=${OMNI_HOST:-qwendive-spark}
if [[ "$OMNI_HOST" == -* || "$OMNI_HOST" == *[!A-Za-z0-9.@_-]* ]]; then
    echo "Use an SSH host alias or user@hostname." >&2
    exit 2
fi
export QWENDIVE_SPARK=${QWENDIVE_SPARK:-$OMNI_HOST}
