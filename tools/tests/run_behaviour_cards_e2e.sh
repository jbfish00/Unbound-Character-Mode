#!/bin/bash
# LIVE layer (behaviour cards rounds 3-4, 2026-12-11; port of RadicalRed-Character-Mode's run_behaviour_cards_e2e.sh). The
# EXP-share test battle (Pikachu L50 + Caterpie L5 vs a wild Magikarp L2, queued from the free-roam checkpoint through
# CharacterMode_QueueScriptCb1) with the RNG seeded at battle start; tools/mgba_scripts/cm_behaviour_cards_test.lua.
# Round 3 against build/unbound-cm_nobeh3.gba (CM_NO_BEH3): Disable 4-7 / Taunt 4-6 / Encore 4-8 from Random on the
# shipping build, CFRU's fixed 4 / 4 / 3 on the control; the pinned seeds give 7 / 6 / 8, so each control asked for the
# shipping value must FAIL.
# Round 4 against build/unbound-cm_nobeh4.gba (CM_NO_BEH4):
#   Anger Point (Gen IV): a crit on its Substitute maxes Attack (12; control 6; a plain crit maxes it on both = sanity).
#   Explosion / Self-Destruct (Gen IV): the target's Defense is halved: a level 50 / Attack 40 Magikarp's Explosion does
#     142 to the Shell Armor (no crit), Defense 58 lead on the shipping build, 71 on the control. (2026-12-16: the lead's
#     Defense is now set, not the checkpoint's own: a regenerated checkpoint gave Defense 58 and 142 / 71, not 179 / 88.)
#   Sticky Hold (Gen III-IV): measured 2026-12-11, Unbound's Thief / Knock Off never take an item from a holder they
#     faint, with or without Sticky Hold, on both builds (the card drops the hp test in arms the KO path doesn't reach),
#     so the KO case pins 13 on both; the sanity cases prove the probe sees a steal (a live no-ability holder loses it: 0)
#     and that Sticky Hold blocks it while alive (13).
set -u
[ -z "${BASH_VERSION:-}" ] && exec bash "$0" "$@"
cd "$(dirname "$0")/../.." || exit 1
MGBA="${MGBA_HEADLESS:-tools/mgba_src/build/mgba-headless}"
export CM_CHECKPOINT=${CM_CHECKPOINT:-/tmp/ub_ss_field.ss}
ROM=build/unbound-cm.gba
[ -x "$MGBA" ] || { echo "no headless mGBA at $MGBA"; exit 2; }
# the control builds write build/unbound-cm_nobeh3.gba / _nobeh4.gba themselves (and leave build/unbound-cm.gba alone)
rm -f build/unbound-cm_nobeh3.gba build/unbound-cm_nobeh4.gba build/unbound-cm_nobeh5.gba
CM_NO_BEH3=1 python3 tools/build_patch.py >/dev/null || { echo "  FAIL nobeh3 control build"; exit 1; }
CM_NO_BEH4=1 python3 tools/build_patch.py >/dev/null || { echo "  FAIL nobeh4 control build"; exit 1; }
CM_NO_BEH5=1 python3 tools/build_patch.py >/dev/null || { echo "  FAIL nobeh5 control build"; exit 1; }
[ -f build/unbound-cm_nobeh3.gba ] && [ -f build/unbound-cm_nobeh4.gba ] && [ -f build/unbound-cm_nobeh5.gba ] || { echo "  FAIL control ROMs missing"; exit 1; }
python3 tools/build_patch.py >/dev/null || { echo "  FAIL shipping build"; exit 1; }
if [ ! -f "$CM_CHECKPOINT" ] || [ "$ROM" -nt "$CM_CHECKPOINT" ]; then
    echo "making the free-roam checkpoint (~5 min)..."
    rm -f "$CM_CHECKPOINT"
    timeout 1500 "$MGBA" --script tools/mgba_scripts/mk_checkpoint_field.lua "$ROM" > /tmp/ub_bc_checkpoint.log 2>&1
    [ -f "$CM_CHECKPOINT" ] || { echo "  FAIL no free-roam checkpoint"; exit 1; }
fi
sym() { printf '0x%s' "$(arm-none-eabi-nm build/character_mode.elf | awk -v s="$1" '$3 == s {print $1}')"; }
QUEUE=$(( $(sym CharacterMode_QueueScriptCb1) | 1 ))
EXPECT_CASES=74
pass=0; fail=0
ok() { echo "[PASS] $1"; pass=$((pass+1)); }
bad() { echo "[FAIL] $1"; fail=$((fail+1)); }
run_case() {  # rom case seed want label [extra env...]
    local rom=$1 c=$2 sd=$3 want=$4 label=$5; shift 5
    log=/tmp/ub_bc_$label.log
    env QUEUE_CB1=$QUEUE CASE=$c SEED=$sd WANT_VALUE=$want CM_EXPECT_CHECKS=3 "$@" timeout 300 "$MGBA" \
        --script tools/mgba_scripts/cm_behaviour_cards_test.lua -t "$CM_CHECKPOINT" "$rom" > "$log" 2>&1
    grep -aoE "CARDS (SWITCH trapped [0-9]*|RUN trapped [0-9]*|INTREPID second entry stage [0-9]*|ILLUM accuracy stage [0-9]*|ILLUM misses [0-9]*|BRICK reflect [0-9]*|EXPLSUB lead alive [0-9]*|THRASH confused [0-9]*|MAGICPARA moves [0-9]*|MAGICTSPK poisoned [0-9]*|TIMER [a-z]* [0-9]*|ANGER atk stage [0-9]*|STICKY wild item [0-9]*|EXPLOSION damage [0-9]*)" "$log" | head -1 | sed "s/^CARDS /  $label: /"
    grep -aq "CARDS RESULT: PASS" "$log"
}
ON=$ROM; C3=build/unbound-cm_nobeh3.gba; C4=build/unbound-cm_nobeh4.gba; C5=build/unbound-cm_nobeh5.gba; IS=build/unbound-cm_intrepid.gba; DS=build/unbound-cm_dauntless.gba
# Intrepid Sword 0xEE / Dauntless Shield 0xEF test ROMs: Caterpie's three ability slots (gBaseStats, pointer at 0x080001BC, +22/23/26)
python3 - <<'PY' || { echo "  FAIL intrepid / dauntless test ROMs"; exit 1; }
import struct
r = bytearray(open("build/unbound-cm.gba", "rb").read())
a = struct.unpack_from("<I", r, 0x1BC)[0] - 0x08000000 + 10 * 28
assert r[a:a + 8] == bytes([45, 30, 35, 45, 20, 20, 6, 6]), "not Caterpie"
for tag, ab in (("intrepid", 0xEE), ("dauntless", 0xEF)):
    for o in (22, 23, 26):
        r[a + o] = ab
    open("build/unbound-cm_%s.gba" % tag, "wb").write(r)
PY
for c in "disable 10 7 4" "taunt 8 6 4" "encore 10 8 3"; do
    set -- $c
    if run_case $ON $1 $2 $3 $1; then ok "$1: timer $3 (seed $2, Gen IV range)"; else bad "$1 (/tmp/ub_bc_$1.log)"; fi
    if run_case $C3 $1 $2 $4 $1_ctl; then ok "control: $1 keeps CFRU's $4"; else bad "control $1 (/tmp/ub_bc_$1_ctl.log)"; fi
    if run_case $C3 $1 $2 $3 $1_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH3 ROM gave $1 $3"; else ok "negative control: CM_NO_BEH3 asked for $1 $3 fails (want FAIL)"; fi
done
if run_case $ON anger 1 12 anger; then ok "Anger Point: a crit on its Substitute maxes Attack (12)"; else bad "anger (/tmp/ub_bc_anger.log)"; fi
if run_case $C4 anger 1 6 anger_ctl; then ok "control: Anger Point stays at 6 behind a Substitute"; else bad "control anger (/tmp/ub_bc_anger_ctl.log)"; fi
if run_case $C4 anger 1 12 anger_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH4 ROM maxed Attack behind a Substitute"; else ok "negative control: CM_NO_BEH4 asked for 12 fails (want FAIL)"; fi
if run_case $C4 anger 1 12 anger_plain NOSUB=1; then ok "probe sanity: a plain crit maxes Anger Point on the control too"; else bad "probe sanity (/tmp/ub_bc_anger_plain.log)"; fi
if run_case $ON explosion 1 142 explosion; then ok "Explosion: Defense halved (142 damage)"; else bad "explosion (/tmp/ub_bc_explosion.log)"; fi
if run_case $C4 explosion 1 71 explosion_ctl; then ok "control: full Defense (71 damage)"; else bad "control explosion (/tmp/ub_bc_explosion_ctl.log)"; fi
if run_case $C4 explosion 1 142 explosion_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH4 ROM halved Defense"; else ok "negative control: CM_NO_BEH4 asked for 142 fails (want FAIL)"; fi
if run_case $ON sticky 1 13 sticky; then ok "Sticky Hold: the fainted holder keeps its Potion (13)"; else bad "sticky (/tmp/ub_bc_sticky.log)"; fi
if run_case $C4 sticky 1 13 sticky_ctl; then ok "control: also 13 (Unbound's Thief never takes from a fainted holder)"; else bad "control sticky (/tmp/ub_bc_sticky_ctl.log)"; fi
if run_case $C4 sticky 1 0 sticky_steal ABIL=1 WILD_HP=400; then ok "probe sanity: Thief takes a live no-ability holder's Potion (0)"; else bad "steal sanity (/tmp/ub_bc_sticky_steal.log)"; fi
if run_case $C4 sticky 1 13 sticky_alive WILD_HP=400; then ok "probe sanity: Sticky Hold blocks Thief while alive (13)"; else bad "alive sanity (/tmp/ub_bc_sticky_alive.log)"; fi
if run_case $C4 sticky 1 13 sticky_neg ABIL=1 WILD_HP=400; then bad "NEGATIVE CONTROL: a live no-ability holder kept its item"; else ok "negative control: the live no-ability holder asked for 13 fails (want FAIL)"; fi
# round 5 (2026-12-21): Magic Guard, Gen IV. Paralysed Magic Guard lead: every one of 14 turns uses its move (the roll is skipped);
# the CM_NO_BEH5 control, and a non-Magic-Guard lead on the shipping ROM, lose turns (11). Toxic Spikes: Magic Guard is not poisoned.
if run_case $ON magicpara 1 14 magicpara; then ok "Magic Guard: a paralysed lead is never fully paralysed (14 of 14 turns act)"; else bad "magicpara (/tmp/ub_bc_magicpara.log)"; fi
if run_case $C5 magicpara 1 11 magicpara_ctl; then ok "control: CM_NO_BEH5 loses turns to full paralysis (11)"; else bad "control magicpara (/tmp/ub_bc_magicpara_ctl.log)"; fi
if run_case $ON magicpara 1 11 magicpara_plain ABIL=1; then ok "probe sanity: a paralysed non-Magic-Guard lead loses turns on the shipping ROM (11)"; else bad "magicpara sanity (/tmp/ub_bc_magicpara_plain.log)"; fi
if run_case $C5 magicpara 1 14 magicpara_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM never lost a turn"; else ok "negative control: CM_NO_BEH5 asked for 14 fails (want FAIL)"; fi
if run_case $ON magictspk 1 0 magictspk; then ok "Magic Guard: Toxic Spikes do not poison it (0)"; else bad "magictspk (/tmp/ub_bc_magictspk.log)"; fi
if run_case $C5 magictspk 1 1 magictspk_ctl; then ok "control: CM_NO_BEH5 poisons a Magic Guard switch-in (1)"; else bad "control magictspk (/tmp/ub_bc_magictspk_ctl.log)"; fi
if run_case $ON magictspk 1 1 magictspk_plain ABIL=1; then ok "probe sanity: Toxic Spikes still poison a non-Magic-Guard switch-in on the shipping ROM (1)"; else bad "magictspk sanity (/tmp/ub_bc_magictspk_plain.log)"; fi
if run_case $C5 magictspk 1 0 magictspk_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM spared a Magic Guard switch-in"; else ok "negative control: CM_NO_BEH5 asked for 0 fails (want FAIL)"; fi
# Thrash (Gen III, Decision 6 = per move): a MISSED last rampage turn ends with no confusion (seed 2 misses); Petal Dance keeps CFRU's rule.
if run_case $ON thrash 2 0 thrash; then ok "Thrash: a failed last turn ends the rampage without confusion (0)"; else bad "thrash (/tmp/ub_bc_thrash.log)"; fi
if run_case $C5 thrash 2 1 thrash_ctl; then ok "control: CM_NO_BEH5 confuses after the failed last turn (1)"; else bad "control thrash (/tmp/ub_bc_thrash_ctl.log)"; fi
if run_case $C5 thrash 2 0 thrash_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM skipped the confusion"; else ok "negative control: CM_NO_BEH5 asked for 0 fails (want FAIL)"; fi
if run_case $ON thrash 2 1 petal PETAL=1; then ok "Petal Dance keeps CFRU's rule on the shipping ROM (confused, 1)"; else bad "petal (/tmp/ub_bc_petal.log)"; fi
if run_case $C5 thrash 2 1 petal_ctl PETAL=1; then ok "control: Petal Dance confused too (1)"; else bad "petal control (/tmp/ub_bc_petal_ctl.log)"; fi
# Explosion (Gen I): a hit that only breaks a Substitute does not faint the user; without a Substitute it still does.
if run_case $ON explsub 1 1 explsub; then ok "Explosion: breaking only a Substitute leaves the user alive (1)"; else bad "explsub (/tmp/ub_bc_explsub.log)"; fi
if run_case $C5 explsub 1 0 explsub_ctl; then ok "control: CM_NO_BEH5 faints the user first (0)"; else bad "control explsub (/tmp/ub_bc_explsub_ctl.log)"; fi
if run_case $C5 explsub 1 1 explsub_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM spared the user"; else ok "negative control: CM_NO_BEH5 asked for 1 fails (want FAIL)"; fi
if run_case $ON explsub 1 0 explsub_nosub NOSUB=1; then ok "probe sanity: with no Substitute the user faints on the shipping ROM (0)"; else bad "explsub sanity (/tmp/ub_bc_explsub_nosub.log)"; fi
# Brick Break (Gen III): breaks Reflect even into an immune (Ghost) target, not on a miss (seed 2 misses).
if run_case $ON brick 1 0 brick; then ok "Brick Break: Reflect is broken through a Ghost's immunity (0)"; else bad "brick (/tmp/ub_bc_brick.log)"; fi
if run_case $C5 brick 1 1 brick_ctl; then ok "control: CM_NO_BEH5 keeps Reflect against the immune target (1)"; else bad "control brick (/tmp/ub_bc_brick_ctl.log)"; fi
if run_case $C5 brick 1 0 brick_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM broke Reflect through immunity"; else ok "negative control: CM_NO_BEH5 asked for 0 fails (want FAIL)"; fi
if run_case $ON brick 1 0 brick_hit NOGHOST=1; then ok "probe sanity: a normal Brick Break hit breaks Reflect (0)"; else bad "brick sanity (/tmp/ub_bc_brick_hit.log)"; fi
if run_case $ON brick 2 1 brick_miss NOGHOST=1 MISS=1; then ok "a MISSED Brick Break keeps Reflect (1)"; else bad "brick miss (/tmp/ub_bc_brick_miss.log)"; fi
if run_case $C5 brick 2 1 brick_miss_ctl NOGHOST=1 MISS=1; then ok "control: a missed Brick Break keeps Reflect too (1)"; else bad "brick miss control (/tmp/ub_bc_brick_miss_ctl.log)"; fi
# Illuminate (Gen IX): accuracy cannot be lowered (stage 6 after four Sand-Attacks vs 5), and the target's +6 evasion is ignored (1 miss vs 4 in 2400 frames, seed 1).
if run_case $ON illum 1 6 illum_drop; then ok "Illuminate: Sand-Attack cannot lower accuracy (stage 6)"; else bad "illum drop (/tmp/ub_bc_illum_drop.log)"; fi
if run_case $C5 illum 1 5 illum_drop_ctl; then ok "control: CM_NO_BEH5 lowers it to 5"; else bad "control illum drop (/tmp/ub_bc_illum_drop_ctl.log)"; fi
if run_case $C5 illum 1 6 illum_drop_neg; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM kept accuracy at 6"; else ok "negative control: CM_NO_BEH5 asked for 6 fails (want FAIL)"; fi
if run_case $ON illum 1 5 illum_drop_plain ABIL=1; then ok "probe sanity: a non-Illuminate lead is lowered to 5 on the shipping ROM"; else bad "illum drop sanity (/tmp/ub_bc_illum_drop_plain.log)"; fi
if run_case $ON illum 1 1 illum_eva EVA=1; then ok "Illuminate: +6 evasion is ignored (1 miss)"; else bad "illum eva (/tmp/ub_bc_illum_eva.log)"; fi
if run_case $C5 illum 1 4 illum_eva_ctl EVA=1; then ok "control: CM_NO_BEH5 misses 4 times against +6 evasion"; else bad "control illum eva (/tmp/ub_bc_illum_eva_ctl.log)"; fi
if run_case $C5 illum 1 1 illum_eva_neg EVA=1; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM ignored +6 evasion"; else ok "negative control: CM_NO_BEH5 asked for 1 miss fails (want FAIL)"; fi
# Arena Trap / Magnet Pull / Shadow Tag (Gen III): Ghost types and Shadow Tag holders are trapped like any other, switching and running.
tcase() {  # rom case want label text [env...]
    local rom=$1 c=$2 want=$3 label=$4 text=$5; shift 5
    if run_case $rom $c 1 $want $label "$@"; then ok "$text ($want)"; else bad "$label (/tmp/ub_bc_$label.log)"; fi
}
for c in switch run; do
    tcase $ON $c 1 ${c}_shadow "$c: Shadow Tag traps a Shadow Tag lead" TRAP=shadow
    tcase $C5 $c 0 ${c}_shadow_ctl "control: CM_NO_BEH5 lets it $c" TRAP=shadow
    tcase $ON $c 1 ${c}_arena "$c: Arena Trap traps a Ghost-typed lead" TRAP=arena
    tcase $C5 $c 0 ${c}_arena_ctl "control: CM_NO_BEH5 lets the Ghost $c" TRAP=arena
    tcase $C5 $c 1 ${c}_plain "probe sanity: Shadow Tag traps a plain lead on the control too" TRAP=plain
    tcase $ON $c 0 ${c}_free "probe sanity: with nothing trapping, $c works on the shipping ROM" TRAP=free
    tcase $ON $c 0 ${c}_meanlook "sanity (not this card): a Ghost lead still gets out of Mean Look" TRAP=meanlook
    tcase $ON $c 1 ${c}_meanlook_plain "sanity (not this card): Mean Look holds a plain lead" TRAP=meanlook_plain
    if run_case $C5 $c 1 1 ${c}_neg TRAP=shadow; then bad "NEGATIVE CONTROL: the CM_NO_BEH5 ROM trapped a Shadow Tag lead ($c)"; else ok "negative control: CM_NO_BEH5 asked for 1 fails (want FAIL)"; fi
done
tcase $ON run 0 run_runaway "Run Away still flees from Shadow Tag" TRAP=plain RUNAWAY=1
# Intrepid Sword / Dauntless Shield: native, every entry (no once-per-battle flag). Second entry of Caterpie.
tcase $IS intrepid 7 intrepid "Intrepid Sword: +1 Attack on the second entry too"
tcase $DS intrepid 7 dauntless "Dauntless Shield: +1 Defense on the second entry too" STAT=def
tcase $ON intrepid 6 intrepid_plain "probe sanity: an unpatched Caterpie stays at 6"
if run_case $ON intrepid 1 7 intrepid_neg; then bad "NEGATIVE CONTROL: the unpatched Caterpie got +1"; else ok "negative control: unpatched asked for 7 fails (want FAIL)"; fi
echo "behaviour cards live: $pass passed, $fail failed (want $EXPECT_CASES)"
[ "$fail" -eq 0 ] && [ $((pass+fail)) -eq "$EXPECT_CASES" ]
