#!/bin/bash
# LIVE layer (2026-12-21): the Move Maniac (Crater Town) and his older brother (Battle Frontier) open the choose-a-Pokemon menu, free.
# Control: the same ROM with the first byte of each ask blanked (the 2026-10-17..12-21 bug: free_tutors() wrote 17 bytes over a 16-byte gate,
# so the script ended without a lesson): no menu.
set -u
[ -z "${BASH_VERSION:-}" ] && exec bash "$0" "$@"
cd "$(dirname "$0")/../.." || exit 1
MGBA="${MGBA_HEADLESS:-tools/mgba_src/build/mgba-headless}"; ROM=build/unbound-cm.gba; TEST=build/unbound-cm_relearntest.gba; BUG=build/unbound-cm_relearnbug.gba
CP=${CM_CHECKPOINT:-/tmp/ub_ss_field.ss}
[ -x "$MGBA" ] && [ -f "$ROM" ] || { echo "need headless mGBA and a build"; exit 2; }
if [ ! -f "$CP" ]; then
    CM_CHECKPOINT=$CP timeout 1500 "$MGBA" --script tools/mgba_scripts/mk_checkpoint_field.lua "$ROM" > /tmp/ub_rl_checkpoint.log 2>&1
    [ -f "$CP" ] || { echo "  FAIL no free-roam checkpoint"; exit 1; }
fi
python3 - "$ROM" "$TEST" "$BUG" <<'PY' || { echo "  FAIL test ROMs"; exit 1; }
import struct, sys
r = bytearray(open(sys.argv[1], "rb").read())
o = 0xB4EB00                                        # free block after the round-5 cards: givemon Pikachu L50; lockall; goto gate
assert set(r[o:o + 64]) == {0xFF}, "0x08B4EB00 is not free"
for k, gate in enumerate((0x09E5B344, 0x09EA1D69)):
    s = b"\x79\x19\x00\x32\x00\x00" + bytes(9) + b"\x69\x05" + struct.pack("<I", gate)
    r[o + 32 * k:o + 32 * k + len(s)] = s
for a in (0x09E5B354, 0x09EA1D79):
    assert r[a - 0x08000000] == 0x0F, "the ask at %08X is not a loadword: the relearner is broken" % a
open(sys.argv[2], "wb").write(r)
for a in (0x09E5B354, 0x09EA1D79):
    r[a - 0x08000000] = 0
open(sys.argv[3], "wb").write(r)
PY
QUEUE=$(( 0x$(arm-none-eabi-nm build/character_mode.elf | awk '$3 == "CharacterMode_QueueScriptCb1" {print $1}') | 1 ))
pass=0; fail=0
one() {  # rom script want text
    env QUEUE_CB1=$QUEUE SCRIPT=$2 WANT_MENU=$3 timeout 200 "$MGBA" --script tools/mgba_scripts/cm_relearner_test.lua -t "$CP" "$1" > /tmp/ub_rl.log 2>&1
    if grep -aq "RELEARNER RESULT: PASS" /tmp/ub_rl.log; then echo "[PASS] $4"; pass=$((pass+1)); else echo "[FAIL] $4"; fail=$((fail+1)); fi
}
one $TEST 0x08B4EB00 1 "Move Maniac (Crater Town): the lesson opens, no Heart Scale"
one $TEST 0x08B4EB20 1 "older brother (Battle Frontier): the lesson opens"
one $BUG 0x08B4EB00 0 "control: with the ask blanked the Maniac ends without a lesson"
one $BUG 0x08B4EB20 0 "control: the same for the brother"
if env QUEUE_CB1=$QUEUE SCRIPT=0x08B4EB00 WANT_MENU=1 timeout 200 "$MGBA" --script tools/mgba_scripts/cm_relearner_test.lua -t "$CP" $BUG 2>&1 | grep -aq "RESULT: PASS"; then
    echo "[FAIL] NEGATIVE CONTROL: the bug ROM taught a move"; fail=$((fail+1)); else echo "[PASS] negative control: the bug ROM asked for a lesson fails (want FAIL)"; pass=$((pass+1)); fi
echo "relearner live: $pass passed, $fail failed (want 5)"
[ "$fail" -eq 0 ] && [ "$pass" -eq 5 ]
