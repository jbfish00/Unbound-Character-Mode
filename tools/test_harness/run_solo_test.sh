#!/bin/bash
# LIVE layer: Solo Mode (2026-12-05; src/solo_mode.c; tools/tests/check_solo.py is the static side). Headless mGBA + Lua
# from the free-roam checkpoint (mk_checkpoint_field.lua answers No to Character Mode and to Solo Mode). Scenes are
# queued through CharacterMode_QueueScriptCb1 (tools/mgba_scripts/cm_solo_test.lua). Every battle / catch / gift scene
# runs with Solo on and again with VAR_SOLO left 0 (the control); the picker scene drives the real prompt + picker
# (No. 026 -> form list -> its second entry, Raichu-Alola) and the refusal (a Pokemon already in the party).
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -u
cd "$(dirname "$0")/../.."
MGBA="${MGBA_HEADLESS:-tools/mgba_src/build/mgba-headless}"
STATE=${CM_CHECKPOINT:-/tmp/ub_ss_field.ss}
ROM=build/unbound-cm.gba
[ -x "$MGBA" ] || { echo "no headless mGBA at $MGBA -- build it with 'sh tools/build_mgba.sh'"; exit 2; }
[ -f "$ROM" ] && [ -f build/solo_report.json ] || { echo "build first: python3 tools/build_patch.py"; exit 2; }
if [ ! -f "$STATE" ]; then
    CM_CHECKPOINT="$STATE" timeout 900 "$MGBA" --script tools/mgba_scripts/mk_checkpoint_field.lua "$ROM" \
        > /tmp/ub_solo_checkpoint.log 2>&1 || true
    [ -f "$STATE" ] || { echo "  FAIL no free-roam checkpoint"; exit 1; }
fi
eval "$(python3 -I - <<'PY'
import json, struct
r = json.load(open("build/solo_report.json")); d = {k: int(v, 16) for k, v in r["defs"].items()}
b = open("build/unbound-cm.gba", "rb").read(); o = lambda a: a - 0x08000000; n = d["SOLO_COUNT"]
nums = struct.unpack_from("<%dH" % n, b, o(d["SOLO_NUMS_ADDR"])); first = struct.unpack_from("<%dH" % (n + 1), b, o(d["SOLO_FIRST_ADDR"]))
i = nums.index(26)
print("ALOLA=%d" % struct.unpack_from("<H", b, o(d["SOLO_SPECIES_ADDR"]) + 2 * (first[i] + 1))[0])
print("PROMPT=%d" % int(r["data"]["prompt"], 16))
print("PICKER_OPEN=%d" % int(r["syms"]["CM_SoloPickerOpen"], 16))
print("EGGCOPY=%d" % int(r["syms"]["CM_SoloEggCopy"], 16))
v = d["VAR_SOLO"]; print("VAR_SOLO=%d" % v); print("VAR_SOLO_ADDR=%d" % (0x0203B768 + 2 * (v - 0x51FA)))   # 0x51FA -> 0x0203B768
PY
)"
QUEUE=$(( 0x$(arm-none-eabi-nm build/character_mode.elf | awk '/ CharacterMode_QueueScriptCb1$/{print $1}') | 1 ))
export QUEUE_CB1=$QUEUE EGGCOPY PROMPT PICKER_OPEN VAR_SOLO VAR_SOLO_ADDR
fail=0; runs=0
SCENE=$((0x08B4F000))   # test ROM copies only: the scene script in the Solo window's blank tail (high EWRAM is
                        # overwritten by a battle, so a script there resumes into garbage after its waitstate)
one() {  # name checks env...
    local name=$1 n=$2; shift 2
    [ -z "${ONLY:-}" ] || [ "$ONLY" = "$name" ] || return 0
    runs=$((runs+1)); local log=/tmp/ub_solo_$name.log rom=build/unbound-cm_solotest_$name.gba
    local hex
    hex=$(env "$@" SCENE=$SCENE DUMP_SCRIPT=1 timeout 60 "$MGBA" --script tools/mgba_scripts/cm_solo_test.lua "$ROM" 2>&1 \
          | sed -n 's/.*SCENE_HEX \([0-9a-f]*\).*/\1/p' | head -1)
    python3 -I - "$ROM" "$rom" "$SCENE" "$hex" <<'PY' || { echo "[FAIL] $name (test ROM)"; fail=1; return; }
import sys
src, dst, at, hx = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
d = bytearray(open(src, "rb").read()); b = bytes.fromhex(hx); o = at - 0x08000000
assert b and set(d[o:o + len(b) + 16]) == {0xFF}, "scene page not blank"
d[o:o + len(b)] = b
open(dst, "wb").write(d)
PY
    env "$@" SCENE=$SCENE MGBA_HEADLESS_DEBUGGER=1 CM_EXPECT_CHECKS=$n timeout 600 "$MGBA" \
        --script tools/mgba_scripts/cm_solo_test.lua -t "$STATE" "$rom" > "$log" 2>&1
    if grep -aq "RESULT: PASS" "$log"; then echo "[PASS] $name"; else echo "[FAIL] $name (see $log)"; fail=1; fi
}
one pick_on      3 MODE=pick SOLO_ON=1 KEYS=RIGHT,RIGHT,UP,UP,UP,UP,UP,A,DOWN,A EXPECT_SPECIES=$ALOLA
one pick_refuse  3 MODE=pick SOLO_ON=1 KEYS=A PREFILL=1
for m in battle catch gift; do
    case $m in battle) n1=6; n0=5;; catch) n1=2; n0=1;; gift) n1=1; n0=1;; esac
    one ${m}_on  $n1 MODE=$m SOLO_ON=1
    one ${m}_off $n0 MODE=$m SOLO_ON=0
done
# two-opponent doubles (2026-12-08, user 2026-12-07: a 1-vs-2 double is fine): one family member fights both trainers
# with the player's second battler absent; a non-family Pidgey never joins; won and lost; Solo off = the whole party
one two_on    8 MODE=two SOLO_ON=1
one two_alone 7 MODE=two SOLO_ON=1 ALONE=1
one two_lose  8 MODE=two SOLO_ON=1 LOSE=1
one two_off   5 MODE=two SOLO_ON=0
# whiteout + evolution (2026-12-20): the family-only battle party is lost with a non-family Pokemon alive (whiteout heals
# all; off: no whiteout); the slot that levelled evolves, not the battle slot (Solo Caterpie, Kakuna + Metapod)
one white_on  5 MODE=white SOLO_ON=1
one white_off 5 MODE=white SOLO_ON=0
one evo_on    3 MODE=evo SOLO_ON=1
one evo_off   3 MODE=evo SOLO_ON=0
# scripted egg (2026-12-08, user ruling: eggs go to the PC in Solo)
one egg_on  1 MODE=gift EGG=1 SOLO_ON=1
one egg_off 1 MODE=gift EGG=1 SOLO_ON=0
# Daycare egg (2026-12-08): the Memcpy literal in GiveEggFromDaycare -> CM_SoloEggCopy, called through a test stub
one eggcopy_on  1 MODE=eggcopy SOLO_ON=1
one eggcopy_off 1 MODE=eggcopy SOLO_ON=0
# in-game trade (2026-12-08): the received Pokemon is boxed
one trade_on  2 MODE=trade SOLO_ON=1
one trade_off 3 MODE=trade SOLO_ON=0
echo "solo live: $runs runs, $([ $fail = 0 ] && echo 'all pass' || echo 'FAILURES')"
[ $runs = 22 ] && [ $fail = 0 ]
