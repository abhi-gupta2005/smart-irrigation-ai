#!/usr/bin/env bash
# Host-side unit tests of the hardware-independent firmware modules.
# Requires g++ (Linux, macOS, WSL, or MSYS2/MinGW on Windows).   Usage: tests/firmware_host/run.sh
set -euo pipefail
cd "$(dirname "$0")"
FW=../../firmware/src
OUT=${TMPDIR:-/tmp}/smartirrigation-firmware-tests
mkdir -p "$OUT"
FLAGS="-std=c++17 -Wall -Wextra -Werror -O1 -fsanitize=address,undefined -fno-sanitize-recover=all"
PURE="$FW/core/JsonCodec.cpp $FW/sensors/Calibration.cpp $FW/communication/Payloads.cpp $FW/safety/SafetyRules.cpp"
status=0
for test in test_safety_rules test_codec_calibration; do
    g++ $FLAGS "$test.cpp" $PURE -o "$OUT/$test"
    "$OUT/$test" || status=1
done
g++ $FLAGS contract_tool.cpp $PURE -o "$OUT/contract_tool"
echo "contract_tool built: $OUT/contract_tool"
exit $status
