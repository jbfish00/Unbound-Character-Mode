#!/bin/bash
# The chosen character on the bike, on the water, fishing, in battle, on the trainer card .. (2026-12-26).
# usage: check_playerart.sh static|live|wardrobe [run_live.py options, e.g. --all]
# wardrobe: the same as live, but the characters also wear Unbound's Red costume in every state, another battle back and card
# picture, and changed skin, hair and clothes colours: a chosen character has to look like himself all the same.
# The checks are shared by every GBA hack: ../RadicalRed-Character-Mode/tools/player_art/tests/. Control = CM_NO_PLAYERART=1
# (the release before). --late-line: the packed battle pictures take up to most of a screen frame to unpack; they are done
# before the screen gets to their last line (the picture is on lines 48-111).
cd "$(dirname "$0")/../.." || exit 2
M=$1; shift
B=build/unbound-cm; C=tools/character_mode/characters_manifest.json; P=../RadicalRed-Character-Mode/tools/player_art/tests
[ -f $B.gba ] && [ -f $B.json ] || { echo "build first: python3 tools/build_patch.py"; exit 2; }
if [ ! -e ${B}_noplayerart.gba ] || [ ${B}_noplayerart.gba -ot $B.gba ]; then
  CM_NO_PLAYERART=1 python3 tools/build_patch.py >/dev/null 2>&1 || { echo "control build failed"; exit 1; }
fi
case $M in
  static) python3 tools/character_mode/unbound_room.py --check $B.gba $B.json ${B}_noplayerart.gba || exit 1    # everybody else's pictures
    python3 $P/static_check.py $B.gba $B.json ${B}_noplayerart.gba $C --tamper;;
  live|wardrobe) W=$(python3 -c "
import sys; sys.path.insert(0, 'tools/character_mode')
import unbound_ow_player as o; print(o.FRAME_MAP)") || exit 1
    T=${PA_WORK:-build/playerart_$M}; mkdir -p "$T"
    [ $M = live ] && echo 'return {[0] = {}}' > "$T/worn.lua" || {
      python3 -c "
V = {0x4054: 0x184, 0x4055: 0x185, 0x4056: 0x186, 0x4057: 0x188, 0x4058: 0x187, 0x5032: 0x189, 0x4060: 0x88, 0x4061: 0x87, 0x508A: 3,
     0x5022: 3, 0x5023: 4, 0x5024: 5, 0x5025: 6, 0x5122: 5, 0x5123: 6, 0x50F9: 4}
w = lambda on: '{' + ', '.join('{0x%X, %d}' % (v, x * on) for v, x in V.items()) + '}'
print('return setmetatable({[0] = ' + w(0) + '}, {__index = function() return ' + w(1) + ' end})')" > "$T/worn.lua"
      set -- --chars 3,16,41,88,154 "$@"; }
    python3 $P/run_live.py $B.gba ${B}_noplayerart.gba $B.json $C --engine cfru --walk "$W" --work "$T" --late-line 112 "$@" \
      --env PA_FLAG=0x18F8 PA_VAR=0x51FC PA_VSBIKE=1 PA_MUGTILES=64 PA_DRAWPIC=0x089CA264 PA_WORN="$(realpath "$T")/worn.lua" PA_BOOT="$PWD/tools/mgba_scripts/playerart_boot.lua";;
  *) echo "usage: check_playerart.sh static|live"; exit 2;;
esac
