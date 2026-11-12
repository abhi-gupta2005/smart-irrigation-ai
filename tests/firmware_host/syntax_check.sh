#!/usr/bin/env bash
# Type-checks every firmware source file on the host against the Arduino API stubs.
# This is NOT an ESP32 build (see arduino_stubs/README.md) - run `pio run` in firmware/ for that.
set -euo pipefail
cd "$(dirname "$0")"
FW=../../firmware
status=0
count=0
while IFS= read -r file; do
    count=$((count + 1))
    if ! g++ -std=gnu++17 -fsyntax-only -Wall -Wextra -Wno-unused-parameter \
            -I arduino_stubs -I "$FW/include" -I "$FW/src" "$file"; then
        status=1
    fi
done < <(find "$FW/src" -name '*.cpp' | sort)
if [ $status -eq 0 ]; then echo "syntax check passed: $count firmware source files"; else echo "syntax check FAILED"; fi
exit $status
