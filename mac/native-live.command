#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
exec ./demo.command native-desktop
