#!/usr/bin/env python3
"""Independent static verification of the built Unbound Character Mode ROM.

rowe_parity.md §9 listed this as the third gap the parity table never carried:
Radical Red, Lazarus and Seaglass each have a verify_artifacts.py and Unbound
had none.  §9 called that "weaker rather than absent" -- the injector asserts
its preconditions at build time and 74 GDB checks run against the built ROM --
and it is right, but the two things it leaves uncovered are the two that have
actually bitten the sibling repos:

  * ⭐ DIFF CONTAINMENT.  build_patch.py counts changed bytes and prints the
    number; nothing checks WHERE they are.  A stray write outside the declared
    windows -- the failure mode that surfaced in Seaglass as "299 stray bytes"
    when an address was rebased and one verifier kept the old value -- would be
    invisible here.  This walks every differing byte between the base ROM and
    the built ROM and requires each to fall inside a declared region.
  * ⭐ The build asserting its own work.  build_patch.py's checks run inside the
    process that does the patching, on the bytes it just wrote.  This reads
    build/unbound-cm.gba back off disk with no shared state.

⚠️ Every address and every window is IMPORTED from tools/build_patch.py rather
than restated here.  Restating them is how Seaglass's verifier ended up
validating a stale CM_MUGSHOT_ADDR while the injector's log printed the right
one, and six checks then failed as "stray bytes" rather than as a stale
constant.  If build_patch rebases something, this file follows automatically.

Exit 1 on any mismatch.  Run after tools/build_patch.py.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(ROOT, "tools")
CM = os.path.join(TOOLS, "character_mode")
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

from cm_tally import assert_tally      # noqa: E402
import build_patch as bp               # noqa: E402  (constants only; no side effects)
import trade_hook                      # noqa: E402
import egg_hook                        # noqa: E402
import unbound_ow_player as owp        # noqa: E402
import pc_hook                         # noqa: E402
import optin_script                    # noqa: E402

# CM_BUILT_ROM lets the negative test point this at a tampered COPY. The real
# build output is never written to by anything here.
BUILT = os.environ.get("CM_BUILT_ROM",
                       os.path.join(ROOT, "build", "unbound-cm.gba"))

# How many checks this layer must run. A deliberate LITERAL -- see
# tools/tests/cm_tally.py for why this must never be a derived expression.
EXPECT_CHECKS = 126   # +1: [O] the wiped text area keeps every pointed-to byte (2026-12-23); +1: [R] Extras heal + PC scripts (2026-11-11); +1: [B9] off-roster intro record (2026-11-08); +1: [K] starter kit (QoL C11/C16, 2026-11-07); +4: [E] EXP rate, +1/-1: [R] Extras row (2026-10-30); +1: [A] instant HP bar (QoL A3, 2026-10-28); +1: [A] battle animations off on new games (QoL A3, 2026-10-28); +2: [M] Mart evolution items (2026-10-24); +2: [X] native new-game Exp. Share pinned (2026-10-24); +3: [Q] free move tutors (2026-10-17); +4: [S] 100% roster catch (2026-10-09); +3: [H] lava Surf (2026-10-05); +5: [H] field moves (2026-10-04); +7: [O] the overworld sprite (2026-10-03); +1: [R] Roster's own START icon (2026-10-03); +1: [R] roots-only hint (2026-10-02); +6: [L] the link-trade sweep (2026-09-30); +8: [G] the PC second guard (2026-09-29); +6: [F] the build fingerprints (2026-09-29); +17: [R] the roster display START row (2026-09-27)
                     # +21: the PC-exit sweep, 5 checks x 4 sites + the tail census (2026-09-10)

failures = []
checks_run = 0


def check(name, ok, detail=""):
    global checks_run
    checks_run += 1
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name,
                           (" -- %s" % detail) if detail and not ok else ""))
    if not ok:
        failures.append(name)


def _find_pc_tails(rom):
    """ROM addresses of the four PC-exit tails, located by CONTENT.

    ⚠️ The first version of this read the base out of site 0's own `goto`
    operand -- which made the "site 0 points at its tail" check SELF-REFERENTIAL
    and therefore unable to fail. Bending that operand moved the expectation
    with it, and the negative test caught it. (It was written that way to avoid
    replaying the injector's packing arithmetic, which is a real hazard: every
    offset in that block depends on the length of everything before it.)

    So locate them by the one thing neither the goto nor the rejoin can fake:
    the four-byte head every tail shares -- `special <storage>; waitstate` --
    inside the injection block. Four of them, evenly spaced, written in SITES
    order. That is independent of every operand under test.

    ⚠️ The head deliberately STOPS before the sweep special, even though
    including it would look tidier. Locating on the sweep too would make a
    tamper that bends the sweep MOVE the tail out from under its own check, so
    every site would fail the census instead of the one site failing the check
    that names the defect. The locator must not depend on anything it is
    helping to test.
    """
    head = (bytes([0x25]) + struct.pack("<H", pc_hook.SPECIAL_PC)
            + bytes([0x27]))
    lo, hi = bp.INJECT_FILE_OFF, bp.INJECT_FILE_OFF + bp.INJECT_BLOCK_LEN
    hits, i = [], lo - 1
    while True:
        i = bytes(rom).find(head, i + 1, hi)
        if i < 0:
            break
        hits.append(bp.ROM_BASE + i)
    return hits


def main():
    if not os.path.isfile(BUILT):
        print("no built ROM at %s -- run tools/build_patch.py first"
              % os.path.relpath(BUILT, ROOT))
        return 1
    with open(bp.ROM, "rb") as f:
        orig = f.read()
    with open(BUILT, "rb") as f:
        rom = f.read()
    # Pokemon Legacy (2026-11-28): the checks below pin every CM byte; Legacy's are checked by tools/tests/check_legacy.py.
    # The view puts the CM_NO_LEGACY value back at the Legacy bytes only (after checking them), every other byte passes through.
    sys.path.insert(0, os.path.join(ROOT, "..", "cfru-kit", "tools"))
    import cfru_legacy
    # Solo Mode (2026-12-05): its bytes are pinned by tools/tests/check_solo.py; the sections below check the rest
    sys.path.insert(0, os.path.join(ROOT, "tools", "tests"))
    import check_solo
    rom = bytes(check_solo.solo_off_view(check_solo.playerart_off(rom), orig))      # player art: check_playerart.sh
    rom = bytes(cfru_legacy.legacy_off_view(rom, "unbound", ROOT))

    manifest = json.load(open(os.path.join(CM, "characters_manifest.json")))
    chars = manifest["characters"] if isinstance(manifest, dict) else manifest
    n_chars = len(chars)

    check("built ROM is the same size as the base ROM",
          len(rom) == len(orig), "%d vs %d" % (len(rom), len(orig)))

    # ---- the declared write windows, all imported ------------------------
    windows = []   # (name, file_off, length)

    def win(name, off, ln):
        windows.append((name, off, ln))

    win("injection block", bp.INJECT_FILE_OFF, bp.INJECT_BLOCK_LEN)
    # START record 6 ("Extras": callback, label, icon gfx + frame = 11 B) and
    # the builder's case-6 byte (the order loops' VarGet literal is untouched
    # since 2026-10-30)
    win("START record 6", bp.START_RECORD6_OFF, 11)
    win("START builder case-6 byte", bp.START_CASE6_OFF, 1)
    # Roster's own icon: the sheet struct's {ptr, size} and the repointed sheet
    win("START icon sheet struct", bp.START_ICON_SHEET_OFF, 6)
    win("START icon sheet (with Roster)", bp.START_ICON_FILE_OFF,
        bp.START_ICON_FILE_END - bp.START_ICON_FILE_OFF)
    win("EXP rate: atk23_getexp BL MathMin", bp.EXPRATE_BL_OFF, 4)
    # PC second guard: the trampoline over CheckHeap, two BLs, CanShiftMon's tail
    win("PC guard trampoline (CheckHeap)", bp.PSS_GUARD_TRAMPOLINE_FILE_OFF, 8)
    for _o in bp.PSS_GUARD_BL_FILE_OFFS + (bp.PSS_CANSHIFT_BL_FILE_OFF,):
        win("PC guard BL %#x" % _o, _o, 4)
    win("CanShiftMon tail", bp.PSS_CANSHIFT_TAIL_FILE_OFF, 4)
    # link-trade sweep: the CheckHeap+8 trampoline and one BL
    win("link-trade trampoline (CheckHeap+8)", bp.LINK_TRADE_TRAMPOLINE_FILE_OFF, 8)
    win("link-trade BL", bp.LINK_TRADE_BL_FILE_OFF, 4)
    # field moves: three bls to CanMonLearnTMTutor
    for _o, _what in bp.FIELD_MOVE_BL_SITES:
        win("field-move bl %#x" % _o, _o, 4)
    win("lava Surf splice", bp.LAVA_SPLICE_FILE_OFF, len(bp.LAVA_SPLICE_ORIG))
    win("catch bl", bp.CATCH_BL_FILE_OFF, 4)
    win("100% catch odds compare", bp.CATCH_ODDS_FILE_OFF, 4)
    win("GiveMonToPlayer trampoline", bp.GMTP_FILE_OFF, 8)
    win("givemon bl", bp.GIVEMON_BL_FILE_OFF, 4)
    win("givemon veneer", bp.GIVEMON_VENEER_FILE_OFF, 8)
    win("gSpecials[0x1B6]", bp.SPECIAL_1B6_FILE_OFF, 4)
    win("marker pool word", bp.CM_MARKER_POOL_FILE_OFF, 4)
    win("marker strings", bp.CM_MARKER_FILE_OFF, (n_chars + 1) * bp.CM_MARKER_STRIDE)
    win("trade special sweep", trade_hook.SPECIAL_SWEEP_FILE_OFF, 4)
    win("trade inline site", trade_hook.INLINE_SITE_OFF,
        len(trade_hook.INLINE_ORIG))
    # SUB_SITES is a {description: file_offset} dict; iterating it bare yields
    # the descriptions, which is how this first tried to treat a string as an
    # address.
    for label, off in sorted(trade_hook.SUB_SITES.items()):
        win("trade sub site (%s)" % label, off, len(trade_hook.SUB_TAIL_ORIG))
    win("egg splice", egg_hook.SPLICE_FILE_OFF, len(egg_hook.SPLICE_ORIG))
    # PC-exit sweep: four overlays (the tails live inside the injection block,
    # which is already a declared window).
    for _i, (_pr, _pf, _po, _anchor, _plabel) in enumerate(pc_hook.SITES):
        win("PC splice %d (%s)" % (_i, _plabel), _pf, len(_po))
    # ⚠️ The opt-in splice. Omitting it is what this checker caught on its first
    # run -- 9 stray bytes at 0x1e6ff2d, which is the entire organic-reach
    # mechanism (the checkflag gate every first-run new game passes through).
    # A window list assembled by reading the injector's constants misses any
    # site whose offset lives in a helper module, which is precisely the shape
    # of hole diff containment exists to catch.
    win("opt-in splice", optin_script.SPLICE_FILE_OFF,
        len(optin_script.SPLICE_ORIG)
        if hasattr(optin_script, "SPLICE_ORIG") else 9)
    for name, (off, _o) in bp.WILD_CALL_SITES.items():
        win("wild call site %s" % name, off, 4)

    # The sprite and marker blobs live in a separate 0xFF run; cover the whole
    # span they occupy rather than restating each blob's length.
    spr_lo = min(bp.CM_SPRITE_PTRS_FILE_OFF, bp.CM_SPRITE_BLOBS_FILE_OFF)
    spr_len = os.path.getsize(os.path.join(CM, "cm_sprite_blobs.bin"))
    spr_ptr_len = os.path.getsize(os.path.join(CM, "cm_sprite_offsets.bin"))
    win("sprite pointer table", bp.CM_SPRITE_PTRS_FILE_OFF, spr_ptr_len)
    win("sprite blobs", bp.CM_SPRITE_BLOBS_FILE_OFF, spr_len)

    # faster stat-change battle messages: two 15-byte battle-script windows
    # reordered in place (same length, so nothing downstream moves).
    for _label, _a, _t in bp.CM_BATTLE_MSG_SITES:
        win("battle message %s" % _label, _a - 0x08000000, 15)

    # overworld sprites (2026-10-03): the planner's own writes, replayed with
    # the builder's reserved list. Their CONTENT is checked independently in
    # [O] below, against the source sheets and the base ROM.
    _ow = owp.build(orig, chars, bp.ow_reserved_ranges(n_chars))
    for _k, (_off, _data) in enumerate(_ow[0]):
        win("overworld data %d" % _k, _off, len(_data))
    for _off, _old, _new in _ow[1]:
        win("overworld word %#x" % _off, _off, 4)
    win("avatar trampoline", bp.AVATAR_FN_FILE_OFF, 8)
    # QoL free tutors (2026-10-17): the [Q] section below checks their content
    _B = bp.ROM_BASE
    for _g, _a in bp.FT_HS_GATES:
        win("Heart Scale gate %#x" % _g, _g - _B, 17)
    for _p, _c in bp.FT_HS_PAYS:
        win("Heart Scale payment %#x" % _p, _p - _B, 13)
    for _p in bp.FT_ASK_PTRS + bp.FT_BYE_PTRS + [x for x, _k in bp.FT_INTRO_PTRS]:
        win("relearner text pointer %#x" % _p, _p - _B, 4)
    win("relearner intro texts", bp.FT_TEXT_ADDR - _B, 0x200)
    for _a, _old, _new in bp.FT_SISTER + bp.FT_BP_ROUTINE:
        win("BP tutor %#x" % _a, _a - _B, len(_old))
    _so = 0x09EA1EA2 - _B
    win("egg-move teacher price", _so - 0x10 + bytes(orig[_so - 0x10:_so]).rfind(bytes.fromhex("1600800f00")) + 3, 2)
    for _a in bp.FT_SHARD_OPS:
        win("shard tutor op %#x" % _a, _a - _B, 5)
    # QoL A1 Mart evolution items (2026-10-24): the pokemart BL and its CheckHeap+16 trampoline ([M] below)
    win("pokemart BL", bp.MART_SITE_FILE_OFF, 4)
    win("mart trampoline (CheckHeap+16)", bp.MART_TRAMPOLINE_FILE_OFF, 8)
    win("NewGameInitData BL (starter kit)", bp.KIT_SITE_FILE_OFF, 4)
    win("starter kit trampoline (CheckHeap+24)", bp.KIT_TRAMPOLINE_FILE_OFF, 8)
    win("SetDefaultOptions' +0x15 value (QoL A3)", 0x5499C, 1)
    win("HP bar fixed-point step (2026-11-14)", bp.HPBAR_QSTEP_SITE[0] - _B, 4)
    win("HP bar toAdd (QoL A3)", bp.HPBAR_TOADD_SITE[0] - _B, 6)
    # Move best-version (2026-11-23): the exact byte of each applied move_changes.json row in the live table (odd address
    # 0x08A769AF); tools/tests/check_move_best.py checks the values and that nothing else in the table moved.
    import movepatch
    for _c in movepatch.plan(json.load(open(os.path.join(ROOT, "tools", "character_mode", "move_changes.json"))), "cfru")[0]:
        _r = movepatch.touched_bytes("cfru", 0xA769AF, _c["hack_move_id"], _c["field"], {})
        win("move %d %s" % (_c["hack_move_id"], _c["field"]), _r.start, len(_r))
    # crit +2 (2026-11-24): the crit routine's flag-bit site and its stub (check_move_best.py pins their bytes)
    win("crit +2 site (bl stub)", bp.CRIT_SITE - _B, 4)
    # (the stub itself is inside the declared injection-block window: CRIT_STUB_ADDR is at its end)
    # behaviour cards (2026-11-26): the exact bytes of each tools/character_mode/behaviour_cards.json edit; its "blob"
    # edits (new script/data) sit in the injection block after the crit stub, which that window already declares.
    # tools/tests/check_behaviour.py checks their values against the CM_NO_BEHAVIOUR control and decodes them.
    for _e in json.load(open(os.path.join(ROOT, "tools", "character_mode", "behaviour_cards.json")))["edits"]:
        if _e["kind"] != "blob":
            win("behaviour card %s" % _e["card"], int(_e["addr"], 16) - _B, len(_e["to"]) // 2)
    check("no two declared windows overlap",
          all(not (a[1] < b[1] + b[2] and b[1] < a[1] + a[2])
              for i, a in enumerate(windows) for b in windows[i + 1:]))

    # ---- 1. diff containment --------------------------------------------
    covered = bytearray(len(rom))
    for _name, off, ln in windows:
        covered[off:off + ln] = b"\x01" * ln
    stray = [i for i in range(min(len(rom), len(orig)))
             if rom[i] != orig[i] and not covered[i]]
    check("every changed byte is inside a declared window",
          not stray,
          "%d stray byte(s), first at file %#x" % (len(stray), stray[0])
          if stray else "")

    changed = sum(1 for a, b in zip(orig, rom) if a != b)
    check("the build changed something at all", changed > 0, str(changed))

    # ---- 1c. activation party sweep --------------------------------------
    # The opt-in block's confirm arm must be: setflag FLAG_CHARACTER_MODE, then
    # a callnative into the injected code, then the "enabled" msgbox. Decoded
    # POSITIONALLY -- the sweep returns immediately unless the mode is active,
    # so it has to come AFTER the setflag; an edit that moved it before would
    # leave it a permanent no-op rather than failing anywhere else.
    #
    # Anchored on the WHOLE shape, not on `29 <flag>` alone: that three-byte
    # pattern occurs six times in the injected code as incidental compiled
    # bytes, and matching it by itself reports "the block sets the flag six
    # times".
    _blk = bp.INJECT_FILE_OFF
    _end = _blk + bp.INJECT_BLOCK_LEN
    _setflag = bytes([0x29]) + struct.pack("<H", optin_script.FLAG_CHARACTER_MODE)
    _hits = []
    _i = _blk - 1
    while True:
        _i = bytes(rom).find(_setflag, _i + 1, _end)
        if _i < 0:
            break
        _a = _i + 3
        if (rom[_a] == 0x23 and rom[_a + 5] == 0x0F and rom[_a + 6] == 0x00
                and rom[_a + 11:_a + 13] == bytes([0x09, 0x04])):
            _hits.append(_a)
    check("exactly one `setflag; callnative; loadword; callstd 4` arm in the "
          "opt-in block", len(_hits) == 1, str(len(_hits)))
    if len(_hits) == 1:
        _sw = struct.unpack_from("<I", rom, _hits[0] + 1)[0]
        check("the sweep callnative is a Thumb pointer", (_sw & 1) == 1,
              f"{_sw:#010x}")
        check("...into the injected code block",
              _blk <= (_sw & ~1) - bp.ROM_BASE < _end, f"{_sw:#010x}")

    # ---- 1b. faster stat-change battle messages --------------------------
    # Pinned in BOTH directions on purpose. Checking only the built bytes would
    # pass just as happily if the base ROM had always been in the new order,
    # which would mean the injector was doing nothing.
    for _label, _a, _t in bp.CM_BATTLE_MSG_SITES:
        _o = _a - 0x08000000
        _play = bytes([0x45, 0x02, 0x01]) + struct.pack("<I", bp.CM_ANIM_ARGS)
        _prnt = bytes([0x13]) + struct.pack("<I", _t)
        _vanilla = _play + _prnt + bytes([0x12]) + struct.pack("<H", 0x0040)
        _fast = _prnt + _play + bytes([0x12]) + struct.pack("<H", 0x0020)
        check("base ROM '%s' still has the vanilla order + wait 64" % _label,
              bytes(orig[_o:_o + 15]) == _vanilla,
              bytes(orig[_o:_o + 15]).hex())
        check("built ROM '%s' prints first, then animates, wait 32" % _label,
              bytes(rom[_o:_o + 15]) == _fast,
              bytes(rom[_o:_o + 15]).hex())

    # ---- 2. the injection block really was free before -------------------
    blk = orig[bp.INJECT_FILE_OFF:bp.INJECT_FILE_OFF + bp.INJECT_BLOCK_LEN]
    check("the injection block was 0xFF in the base ROM",
          all(b == 0xFF for b in blk),
          "%d non-0xFF bytes" % sum(1 for b in blk if b != 0xFF))
    for label, off, ln in (("sprite pointer table", bp.CM_SPRITE_PTRS_FILE_OFF, spr_ptr_len),
                           ("sprite blobs", bp.CM_SPRITE_BLOBS_FILE_OFF, spr_len),
                           ("marker strings", bp.CM_MARKER_FILE_OFF,
                            (n_chars + 1) * bp.CM_MARKER_STRIDE)):
        seg = orig[off:off + ln]
        check("the %s region was 0xFF in the base ROM" % label,
              all(b == 0xFF for b in seg),
              "%d non-0xFF" % sum(1 for b in seg if b != 0xFF))

    # ---- 3. the emitted data actually shipped ---------------------------
    inj = rom[bp.INJECT_FILE_OFF:bp.INJECT_FILE_OFF + bp.INJECT_BLOCK_LEN]
    for name in ("characters.bin", "rosters.bin", "names.bin",
                 "wild_species_meta.bin"):
        path = os.path.join(CM, name)
        if not os.path.isfile(path):
            check("%s present" % name, False, "missing")
            continue
        with open(path, "rb") as f:
            blob = f.read()
        # Searched rather than read at a recomputed offset: duplicating
        # build_patch's layout arithmetic here would be one more thing that can
        # silently disagree with it.
        check("%s appears verbatim in the injection block" % name,
              blob and blob in inj, "%d bytes" % len(blob))

    # ---- 4. the hook sites hold something, and point into our code ------
    def bl_target(off):
        """Decode a Thumb BL pair at a file offset to its target ROM address."""
        hi, lo = struct.unpack_from("<HH", rom, off)
        if (hi & 0xF800) != 0xF000 or (lo & 0xF800) != 0xF800:
            return None
        off11h, off11l = hi & 0x7FF, lo & 0x7FF
        disp = (off11h << 12) | (off11l << 1)
        if disp & (1 << 22):
            disp -= 1 << 23
        return bp.ROM_BASE + off + 4 + disp

    inj_lo = bp.ROM_BASE + bp.INJECT_FILE_OFF
    inj_hi = inj_lo + bp.INJECT_BLOCK_LEN

    check("the catch hook no longer holds its original bytes",
          rom[bp.CATCH_BL_FILE_OFF:bp.CATCH_BL_FILE_OFF + 4] != bp.CATCH_BL_ORIG)
    t = bl_target(bp.CATCH_BL_FILE_OFF)
    check("the catch hook branches into the injection block",
          t is not None and inj_lo <= t < inj_hi,
          hex(t) if t else "not a BL pair")

    check("the GiveMonToPlayer entry no longer holds its original bytes",
          rom[bp.GMTP_FILE_OFF:bp.GMTP_FILE_OFF + 8] != bp.GMTP_ORIG)
    check("gSpecials[0x1B6] was repointed",
          rom[bp.SPECIAL_1B6_FILE_OFF:bp.SPECIAL_1B6_FILE_OFF + 4]
          != bp.SPECIAL_1B6_ORIG)

    bad_wild = []
    for name, (off, origbytes) in sorted(bp.WILD_CALL_SITES.items()):
        if rom[off:off + 4] == origbytes:
            bad_wild.append(name + " (unpatched)")
            continue
        tt = bl_target(off)
        if tt is None or not (inj_lo <= tt < inj_hi):
            bad_wild.append(name + " -> " + (hex(tt) if tt else "not a BL"))
    check("all %d wild call sites retarget into the injection block"
          % len(bp.WILD_CALL_SITES), not bad_wild, ", ".join(bad_wild))

    # ⚠️ The deliberately UNHOOKED CreateWildMon reachers must stay unhooked:
    # scripted, raid, swarm and DexNav encounters are out of scope by spec, and
    # a future retarget that swept them up would be a silent scope change.
    check("the marker pool word was repointed away from the original wrapper",
          struct.unpack_from("<I", rom, bp.CM_MARKER_POOL_FILE_OFF)[0]
          != bp.CM_MARKER_ORIG_TARGET)

    # ---- 5. marker strings: one terminated slot per character -----------
    mk = rom[bp.CM_MARKER_FILE_OFF:
             bp.CM_MARKER_FILE_OFF + (n_chars + 1) * bp.CM_MARKER_STRIDE]
    # QoL B9 (2026-11-08): record n_chars is the shared off-roster line,
    # "A wild {FD06} appeared!\nIt is not on your roster.{FB}" (literal bytes).
    _off_want = bytes.fromhex("bb00ebdde0d800fd0600d5e4e4d9d5e6d9d8abfe"
                              "c3e800dde700e2e3e800e3e200ede3e9e600e6e3e7e8d9e6adfbff")
    check("the off-roster record (after the last character) reads "
          "'A wild X appeared! / It is not on your roster.'",
          mk[n_chars * bp.CM_MARKER_STRIDE:
             n_chars * bp.CM_MARKER_STRIDE + len(_off_want)] == _off_want)
    unterminated = [i for i in range(n_chars + 1)
                    if 0xFF not in mk[i * bp.CM_MARKER_STRIDE:
                                      (i + 1) * bp.CM_MARKER_STRIDE]]
    check("every marker slot is 0xFF-terminated",
          not unterminated, "%d unterminated" % len(unterminated))

    # ---- 6. counts derived, never restated ------------------------------
    # The hardcoded-character-count trap has fired seven times in this
    # workspace and never once presented as a count error.
    # The hardcoded-character-count trap has fired seven times in this
    # workspace and has never once presented as a count error -- it surfaces as
    # "stray bytes", a "size mismatch", or a shim trusting an out-of-range
    # index. So derive the count from the ROM's own bytes.
    #
    # ⚠️ Deliberately NOT by locating the u16 count field. Doing that means
    # replicating build_patch's layout and alignment arithmetic, and a first
    # attempt that assumed the count sat immediately after names.bin read
    # padding and then a neighbouring table -- two different wrong answers. The
    # record COUNT of characters.bin as it sits in the ROM is the same fact,
    # self-locating, and needs no layout knowledge.
    REC = 16                      # record layout: 16 B/character (build_patch)
    cbin = open(os.path.join(CM, "characters.bin"), "rb").read()
    check("characters.bin in the ROM holds one record per manifest entry",
          len(cbin) == n_chars * REC and cbin in inj,
          "%d bytes = %d records, manifest lists %d"
          % (len(cbin), len(cbin) // REC, n_chars))

    # ⚠️ Scope check. build_patch.py documents five CreateWildMon reachers that
    # are deliberately NOT hooked -- scripted (setwildbattle), raid, swarm and
    # two DexNav sites -- because the spec says a roster override replaces a
    # random TABLE ROLL and nothing else. Nothing checked that they stayed
    # unhooked, so a future retarget that swept them up would silently widen
    # the feature. These are the addresses from build_patch's own comment.
    # ⚠️ These are ROM addresses and must be converted to FILE offsets. The
    # first version indexed the ROM with the raw 0x08A14EAC and, because a
    # slice past the end of a bytes object is simply empty, compared b"" to b""
    # and PASSED without testing anything. A check that cannot fail is the
    # exact defect this session's tally guards exist to stop, and it slipped
    # into a brand-new checker anyway -- it was the negative test that caught
    # it, not review.
    UNHOOKED = {"CreateScriptedWildMon": 0x08A14A4A,
                "sp117_CreateRaidMon": 0x08A14C3A,
                "TryGenerateSwarmMon": 0x08A14EAC,
                "DexNav a": 0x089D7B48, "DexNav b": 0x089D863E}
    touched, unreadable = [], []
    for nm, addr in sorted(UNHOOKED.items()):
        off = addr - bp.ROM_BASE
        if not (0 <= off and off + 4 <= len(rom)):
            unreadable.append("%s (%#x out of range)" % (nm, addr))
        elif rom[off:off + 4] != orig[off:off + 4]:
            touched.append(nm)
    check("every deliberately-unhooked call site is readable",
          not unreadable, ", ".join(unreadable))
    check("the scripted/raid/swarm/DexNav call sites are still unhooked",
          not touched, ", ".join(touched))

    # ---- the PC-exit sweep (game_plans/rowe_parity.md §13.24/§13.26c) ----
    # Pinned in BOTH directions and for ALL FOUR sites: checking only one would
    # leave the other three free to be unhooked or to point at the wrong tail.
    # ⚠️ This game has the most sites AND two different tail shapes, so nothing
    # here may assume a fixed replay length.
    _pc_tails = _find_pc_tails(rom)
    check("exactly %d PC-exit tails in the injection block, evenly spaced"
          % len(pc_hook.SITES),
          len(_pc_tails) == len(pc_hook.SITES)
          and all(_pc_tails[_k] == _pc_tails[0] + _k * pc_hook.SPACING
                  for _k in range(len(_pc_tails))),
          "found %d at %s" % (len(_pc_tails), [hex(_a) for _a in _pc_tails]))
    if len(_pc_tails) != len(pc_hook.SITES):
        # Without the tails there is nothing to decode; fail the rest by name
        # rather than indexing off the end of the list.
        _pc_tails = [0] * len(pc_hook.SITES)
    for _i, (_pr, _pf, _po, (_aoff, _aval), _plabel) in enumerate(pc_hook.SITES):
        _n = len(_po)
        check("[PC%d] base ROM still holds the stock PC script tail" % _i,
              orig[_pf:_pf + _n] == _po,
              "%s != %s" % (orig[_pf:_pf + _n].hex(), _po.hex()))
        _site = rom[_pf:_pf + _n]
        _want = _pc_tails[_i]
        check("[PC%d] PC script tail overlaid with `goto <PC tail>`" % _i,
              _site[0] == 0x05
              and struct.unpack_from("<I", _site, 1)[0] == _want,
              _site.hex())
        # ⚠️ Guarded: when the census above has already failed there is no
        # valid tail address, and an unguarded negative slice raised
        # IndexError here -- a checker that CRASHES reports nothing by name,
        # which is exactly what the negative test is trying to read.
        _toff = _want - bp.ROM_BASE
        _pt = (bytes(rom[_toff:_toff + _n + 8])
               if 0 <= _toff <= len(rom) - (_n + 8) else b"")
        _pt = _pt + b"\x00" * (_n + 8 - len(_pt))
        # ORDERING IS LOAD-BEARING: the sweep must run AFTER the waitstate.
        # Before it the storage UI has not opened, so the sweep would see the
        # party the player walked IN with -- a silent no-op that still passes
        # any "the sweep special is present" check.
        check("[PC%d] PC tail replays the storage special and its waitstate, "
              "then sweeps" % _i,
              _pt[0] == 0x25
              and struct.unpack_from("<H", _pt, 1)[0] == pc_hook.SPECIAL_PC
              and _pt[3] == 0x27
              and _pt[4] == 0x25
              and struct.unpack_from("<H", _pt, 5)[0] == pc_hook.SPECIAL_SWEEP,
              _pt.hex())
        # ⭐ The goto must rejoin THIS site's own caller. A tail that rejoined
        # another site's would be perfectly well-formed -- right special, right
        # waitstate, right sweep -- and would silently send the player into the
        # wrong script on exit. With four sites this is the tamper that matters.
        check("[PC%d] and its goto rejoins its OWN caller" % _i,
              _pt[_n + 3] == 0x05
              and struct.unpack_from("<I", _pt, _n + 4)[0] == _pr + _n,
              _pt.hex())
        check("[PC%d] the hooked script is still the PC access script" % _i,
              struct.unpack_from("<I", rom, _aoff)[0] == _aval,
              "%#x != %#x" % (struct.unpack_from("<I", rom, _aoff)[0], _aval))


    # ---- [R] roster display: a START menu row (2026-09-27) ---------------
    # Every check reads the BUILT ROM; expected values come from the manifest,
    # the base ROM or the linked ELF -- never from the .bin it was built from.
    import re
    import subprocess
    _elf = os.path.join(ROOT, "build", "character_mode.elf")
    _nm = subprocess.run(["arm-none-eabi-nm", _elf], check=True,
                         capture_output=True, text=True).stdout
    _sym = {m.group(3): int(m.group(1), 16)
            for m in re.finditer(r"^([0-9a-f]+) ([TtAaDdRr]) (\w+)$", _nm, re.M)}
    _rm = json.load(open(os.path.join(CM, "roster_roots_manifest.json")))
    _rr_file = open(os.path.join(CM, "roster_roots.bin"), "rb").read()
    _rr_off = _sym["gRosterRoots"] - 0x08000000
    check("[R] roster roots in-ROM == roster_roots.bin (at gRosterRoots)",
          rom[_rr_off:_rr_off + len(_rr_file)] == _rr_file)
    _blob = rom[_rr_off:_rr_off + len(_rr_file)]
    _esz = _rm["entry_size_bytes"]
    _roff = n_chars * _esz
    check("[R] roots[] offset re-derived from the character count == manifest",
          _roff == _rm["roots_offset_bytes"])
    check("[R] roster_roots.bin size == entry table + one u16 per root",
          len(_rr_file) == _roff + _rm["total_roots"] * 2)
    _names = struct.unpack_from("<I", orig, 0x144)[0] - 0x08000000   # CFRU slot
    _bad_e, _bad_n, _cur = [], [], 0
    for _ci, _c in enumerate(chars):
        _want = list(dict.fromkeys(_c["roster_species_ids"]))
        _f, _n = struct.unpack_from("<HH", _blob, _ci * _esz)
        if (_f, _n) != (_cur, len(_want)):
            _bad_e.append((_c["character"], _f, _n))
        _lo = _roff + _f * 2
        _got = (list(struct.unpack_from("<%dH" % _n, _blob, _lo))
                if _n and _lo + _n * 2 <= len(_blob) else ([] if not _n else None))
        if _got != _want:
            _bad_e.append((_c["character"], "roots differ"))
        for _sp in (_got or []):
            if rom[_names + _sp * 11] in (0x00, 0xFF):
                _bad_n.append((_c["character"], _sp))
        _cur += len(_want)
    check("[R] every character's (first,count) and root slice re-derive from the manifest",
          not _bad_e, str(_bad_e[:3]))
    _t, _gap = 0, []
    for _ci in range(n_chars):
        _f, _n = struct.unpack_from("<HH", _blob, _ci * _esz)
        if _f != _t:
            _gap.append(_ci)
        _t += _n
    check("[R] entries tile roots[] exactly, no gap and no overlap",
          not _gap and _t == _rm["total_roots"], "%d %s" % (_t, _gap[:3]))
    check("[R] every root resolves to a non-empty name in the BUILT ROM's gSpeciesNames",
          not _bad_n, str(_bad_n[:5]))
    _late = n_chars - 1
    _lf, _lc = struct.unpack_from("<HH", _blob, _late * _esz)
    _lw = list(dict.fromkeys(chars[_late]["roster_species_ids"]))
    check("[R] late probe: character #%d reads back its own roots" % (_late + 1),
          _lc == len(_lw) and (not _lc or list(struct.unpack_from(
              "<%dH" % _lc, _blob, _roff + _lf * 2)) == _lw))
    _empty = [c["character"] for ci, c in enumerate(chars)
              if struct.unpack_from("<HH", _blob, ci * _esz)[1] == 0]
    check("[R] characters with zero roots in-ROM == the emitter's list",
          _empty == _rm["empty_roster"], str(_empty))
    check("[R] every zero-root character is hidden (the wrapper also hides the row)",
          all(chars[ci].get("hidden") for ci in range(n_chars)
              if struct.unpack_from("<HH", _blob, ci * _esz)[1] == 0))
    # START record 6: callback + label from the ELF, icon from build_patch,
    # the rest of the record (var, flags) untouched.
    _r6 = rom[bp.START_RECORD6_OFF:bp.START_RECORD6_OFF + 16]
    _cb, _tx, _g = struct.unpack_from("<IIH", _r6, 0)
    check("[R] START record 6 callback/label -> CM_StartMenuRosterCallback / gCMRosterMenuText",
          _cb == _sym.get("CM_StartMenuRosterCallback", -2) | 1 and _tx == _sym.get("gCMRosterMenuText", -1),
          "%#x %#x" % (_cb, _tx))
    check("[R] record 6 icon = build_patch's (gfx, frame); var and flags untouched",
          _g == bp.ROSTER_ICON_GFX and _r6[10] == bp.ROSTER_ICON_FRAME
          and _r6[11:16] == bp.START_RECORD6_ORIG[11:16]
          and orig[bp.START_RECORD6_OFF:bp.START_RECORD6_OFF + 16] == bp.START_RECORD6_ORIG)
    # Roster's own icon: the struct points at a sheet whose first 10 frames are
    # the stock sheet's, byte for byte, and whose frame 10 is the drawn icon.
    import lz77
    def _sheet(img):
        _p, _sz, _tag = struct.unpack_from("<IHH", img, bp.START_ICON_SHEET_OFF)
        _o = _p - 0x08000000
        _n = img[_o + 1] | img[_o + 2] << 8 | img[_o + 3] << 16
        return _sz, _tag, lz77.decompress(bytes(img[_o:_o + 2 * _n + 16]))
    _osz, _otag, _old = _sheet(orig)
    _nsz, _ntag, _new = _sheet(rom)
    check("[R] START icon sheet = stock 10 frames + Roster's icon at frame 10 (size 0x1400 -> 0x1600)",
          _osz == 0x1400 and _nsz == 0x1600 and _ntag == _otag == bp.ROSTER_ICON_GFX
          and len(_new) == _nsz and _new[:0x1400] == _old
          and _new[0x1400:] == bp.roster_icon_tiles() and any(_new[0x1400:])
          and _new[0x1400:] not in [_old[i * 0x200:(i + 1) * 0x200] for i in range(10)],
          "%#x %#x" % (_osz, _nsz))
    _lbl = rom[_tx - 0x08000000:_tx - 0x08000000 + 8] if 0x08000000 <= _tx < 0x0A000000 else b""
    check("[R] its label reads 'Extras'",
          _lbl[:7] == bytes([0xBF, 0xEC, 0xE8, 0xE6, 0xD5, 0xE7, 0xFF]), _lbl.hex())
    check("[R] builder case 6 -> append (the rest of the jump table untouched)",
          rom[bp.START_CASE6_OFF] == bp.START_CASE6_APPEND
          and orig[bp.START_CASE6_OFF] == bp.START_CASE6_ORIG
          and rom[bp.START_CASE6_OFF - 6:bp.START_CASE6_OFF] == orig[bp.START_CASE6_OFF - 6:bp.START_CASE6_OFF]
          and rom[bp.START_CASE6_OFF + 1:bp.START_CASE6_OFF + 3] == orig[bp.START_CASE6_OFF + 1:bp.START_CASE6_OFF + 3])
    # the byte's target must still be the unconditional append path
    _tgt = 0x08A0BA80 + bp.START_CASE6_APPEND * 2 - 0x08000000
    check("[R] case 6's target is the append path (lsls r0,r4,#24; lsrs; ldr r3,[sp]; bl)",
          rom[_tgt:_tgt + 6] == bytes.fromhex("2006000e009b"), rom[_tgt:_tgt + 6].hex())
    # 2026-10-30: Extras is in every save, so the order loops read the real
    # VarGet again (the CM-only wrapper is gone)
    _VARGET_LIT, _VARGET = 0xA0C1F4, 0x0806E569
    check("[R] the order loops' VarGet literal is the stock VarGet (Extras shows in every save)",
          struct.unpack_from("<I", rom, _VARGET_LIT)[0] == _VARGET
          and struct.unpack_from("<I", orig, _VARGET_LIT)[0] == _VARGET
          and "CM_StartMenuVarGet" not in _sym)
    # scan the callback's whole extent (to the next symbol): CM_RosterOpen is
    # inlined into it, so its literal pool is well past a fixed window
    _co = (_sym["CM_StartMenuRosterCallback"] & ~1) - 0x08000000
    _next = min(v - 0x08000000 for v in _sym.values() if v - 0x08000000 > _co)
    _cl = {struct.unpack_from("<I", rom, i)[0] for i in range(_co & ~3, _next & ~3, 4)}
    check("[R] compiled callback stops the handler's fade and closes via Unbound's own routine",
          {0x08070A85, 0x08A0BD35} <= _cl, str(sorted(hex(x) for x in _cl if x > 0x08000000)[:8]))
    # 2026-11-11: RosterAvailable (the CM flag read) is its own function now that Extras also has Heal party / PC
    _ro = (_sym["RosterAvailable"] & ~1) - 0x08000000
    _rl = {struct.unpack_from("<I", rom, i)[0] for i in range(_ro & ~3, _co & ~3, 4)}
    check("[R] compiled callback opens the EXP rate chooser (no roster to show); RosterAvailable reads the CM flag",
          (_sym.get("CM_ExpRateOpen", -2) | 1) in _cl and 0x18F8 in _rl and _ro < _co,
          str(sorted(hex(x) for x in _cl)[:12]))
    _hs, _ps = (_sym["gCMHealScript"] & ~1) - 0x08000000, (_sym["gCMPcScript"] & ~1) - 0x08000000
    check("[R] Extras scripts: heal = special 0; message; waitmessage; waitbuttonpress; closemessage; releaseall; end. "
          "PC = special 0x3C; nop; waitstate; special 0x1AF (the party sweep); releaseall; end",
          bytes(rom[_hs:_hs + 4]) == bytes.fromhex("25000067") and bytes(rom[_hs + 8:_hs + 13]) == bytes.fromhex("666d686b02")
          and bytes(rom[_ps:_ps + 10]) == bytes.fromhex("253c00002725af016b02"))

    # ---- [E] EXP rate (2026-10-30, src/exp_rate.c) -----------------------
    _eb = bp.EXPRATE_BL_OFF
    check("[E] atk23_getexp's BL MathMin (0x089E2006) -> CM_ExpRateMin; the base ROM has the stock BL",
          bytes(rom[_eb:_eb + 4]) == bp.thumb_bl(0x08000000 + _eb, _sym.get("CM_ExpRateMin", 0) & ~1)
          and bytes(orig[_eb:_eb + 4]) == bp.thumb_bl(0x08000000 + _eb, bp.MATH_MIN))
    _mo = (_sym["CM_ExpRateMin"] & ~1) - 0x08000000
    _ml = {struct.unpack_from("<I", rom, i)[0] for i in range(_mo & ~3, (_mo & ~3) + 0x60, 4)}
    _fp = _sym.get("CM_ExpRateFingerprint", 0) - 0x08000000
    check("[E] compiled CM_ExpRateMin calls VarGet; its unit's fingerprint reads var 0x51FD, cap 0x190640, rate ON",
          0x0806E569 in _ml and 0 <= _fp < len(rom)
          and struct.unpack_from("<4I", rom, _fp) == (0x52505845, bp.VAR_EXP_RATE, 0x190640, 1),
          str(sorted(hex(x) for x in _ml)))
    _ro = (_sym["CM_ExpRateOpen"] & ~1) - 0x08000000
    _rl = {struct.unpack_from("<I", rom, i)[0] for i in range(_ro & ~3, (_ro & ~3) + 0x100, 4)}
    check("[E] compiled chooser reads var 0x51FD (preselects the current rate)", bp.VAR_EXP_RATE in _rl)
    _ids = b"".join(struct.pack("<I", v) for v in (4, 0, 1, 2, 3))
    _code = rom[0xB2B280:0xB2B280 + bp.INJECT_BLOCK_LEN]
    check("[E] the chooser's rows are x0.5 x1 x1.5 x2 x3 = stored 4 0 1 2 3, labelled 'Exp. Rate'",
          any(_code[k + 4:k + 8] + _code[k + 12:k + 16] + _code[k + 20:k + 24] + _code[k + 28:k + 32]
              + _code[k + 36:k + 40] == _ids for k in range(0, len(_code) - 40, 4))
          and bytes.fromhex("bfece4ad00ccd5e8d9ff") in _code)
    # The roots-only hint (user ruling 2026-10-02): the string AND a header
    # window tall enough for its second line, both new to the ROM.
    _hint = bytes.fromhex("bfeae3e0e9e8dde3e2e700d7e3e9e2e800e8e3e3adff")  # "Evolutions count too."
    _hwin = bytes([0, 1, 1, 18, 4, 15])
    check("[R] roster header holds the 'Evolutions count too.' hint in a 4-row window",
          _hint in rom and _hint not in orig and _hwin in rom[0xB2B280:])

    sha = os.path.join(ROOT, "build", "unbound-cm.gba.sha1")
    check("the build recorded its own sha1", os.path.isfile(sha))

    # ---- [F] compiled constants, read back out of the built ROM ----------
    # (2026-09-29) Every other section checks an emitted .bin, a patched range
    # or source TEXT. None reads what the COMPILER baked in -- the gap that let
    # Seaglass ship a stale WILDPOOL_STRIDE and Lazarus a stale TOBIAS_CHAR_ID
    # behind green suites. Both units export a fingerprint in
    # .rodata.cm_fingerprint; found by magic inside the injection block.
    # ⚠️ _fp*-prefixed locals: a bare name can shadow a counter the summary reads.
    _fp_blk = bytes(rom[bp.INJECT_FILE_OFF:bp.INJECT_FILE_OFF + bp.INJECT_BLOCK_LEN])
    _fp = {}
    for _fp_name, _fp_magic, _fp_words in (("character_mode.c", 0x4D435346, 4),
                                           ("roster_display.c", 0x4D435352, 3)):
        _fp_n = _fp_blk.count(struct.pack("<I", _fp_magic))
        check(f"[F] {_fp_name}: exactly one build fingerprint in the injection block "
              f"({_fp_n} found)", _fp_n == 1)
        if _fp_n == 1:
            _fp[_fp_name] = struct.unpack_from(
                "<%dI" % _fp_words, _fp_blk, _fp_blk.find(struct.pack("<I", _fp_magic)))
    if "character_mode.c" in _fp:
        _, _fp_mstride, _fp_wcount, _fp_wsize = _fp["character_mode.c"]
        _fp_mk = open(os.path.join(CM, "marker_strings.bin"), "rb").read()
        _fp_wm = open(os.path.join(CM, "wild_species_meta.bin"), "rb").read()
        check(f"[F] compiled MARKER_STRIDE={_fp_mstride} == the injector's "
              f"{bp.CM_MARKER_STRIDE}, and x{n_chars} == marker_strings.bin ({len(_fp_mk)} B)",
              _fp_mstride == bp.CM_MARKER_STRIDE and _fp_mstride * (n_chars + 1) == len(_fp_mk))
        check(f"[F] compiled WILD_META_COUNT={_fp_wcount} x compiled "
              f"sizeof(WildSpeciesMetaBin)={_fp_wsize} == wild_species_meta.bin "
              f"({len(_fp_wm)} B) -- a stale count reads past the table or refuses real species",
              _fp_wcount * _fp_wsize == len(_fp_wm))
    if "roster_display.c" in _fp:
        _, _fp_nchars, _fp_roff = _fp["roster_display.c"]
        check(f"[F] roster_display compiled NUM_CHARACTERS={_fp_nchars} == manifest {n_chars}",
              _fp_nchars == n_chars)
        check(f"[F] roster_display compiled ROSTER_ROOTS_OFF={_fp_roff} == manifest "
              f"{_rm['roots_offset_bytes']} == {n_chars} x {_rm['entry_size_bytes']}",
              _fp_roff == _rm["roots_offset_bytes"] == n_chars * _rm["entry_size_bytes"])

    # ---- [G] PC second guard (ROWE's IsRemovingLastAllowedPartyMon) ------
    import re as _re
    import subprocess as _sp

    def _bl(buf, off):
        hw1, hw2 = struct.unpack_from("<HH", buf, off)
        if (hw1 & 0xF800) != 0xF000 or (hw2 & 0xF800) != 0xF800:
            return None
        d = ((hw1 & 0x7FF) << 12) | ((hw2 & 0x7FF) << 1)
        if d & 0x400000:
            d -= 0x800000
        return 0x08000000 + off + 4 + d
    _t = bp.PSS_GUARD_TRAMPOLINE_FILE_OFF
    _count = bp.PSS_COUNT_ALIVE_EXCEPT
    _sites = bp.PSS_GUARD_BL_FILE_OFFS + (bp.PSS_CANSHIFT_BL_FILE_OFF,)
    _c = bp.PSS_CANSHIFT_TAIL_FILE_OFF
    check("[G] base: CheckHeap is vanilla, and nothing calls it or points at it",
          bytes(orig[_t:_t + 8]) == bytes.fromhex("30b508480468051c")
          and not any(_bl(orig, o) == 0x08000000 + _t
                      for o in range(0, len(orig) - 4, 2)
                      if (orig[o + 1] & 0xF8) == 0xF0)
          and struct.pack("<I", 0x08000000 + _t + 1) not in orig
          and struct.pack("<I", 0x08000000 + _t) not in orig)
    _w = struct.unpack_from("<I", orig, 0x15FD60 + 4 * 0x85)[0] & ~1
    check("[G] base: special 0x85's wrapper calls CountPartyAliveNonEggMonsExcept",
          any(_bl(orig, _w - 0x08000000 + k) == _count for k in range(0, 12, 2)))
    check("[G] base: both guard sites call the count routine",
          all(_bl(orig, x) == _count for x in _sites))
    check("[G] built: both guard sites call the CheckHeap trampoline",
          all(_bl(rom, x) == 0x08000000 + _t for x in _sites))
    _nm = _sp.run(["arm-none-eabi-nm", os.path.join(ROOT, "build", "character_mode.elf")],
                  check=True, capture_output=True, text=True).stdout
    _guard = int(_re.search(r"^([0-9a-f]+) T CM_PSSLastMonGuard$", _nm, _re.M).group(1), 16)
    check("[G] trampoline is ldr r3,[pc]; bx r3 -> CM_PSSLastMonGuard",
          bytes(rom[_t:_t + 8]) == struct.pack("<HHI", 0x4B00, 0x4718, _guard | 1))
    check("[G] CanShiftMon tail: lsls; cmp -> b <epilogue 0x0809399A>; nop",
          bytes(orig[_c:_c + 4]) == bytes.fromhex("00060028")
          and bytes(rom[_c:_c + 4]) == struct.pack("<HH", 0xE01E, 0x46C0))
    _g0 = (_guard & ~1) - 0x08000000
    _gcode = bytes(rom[_g0:_g0 + 0x200])
    _glits = {struct.unpack_from("<I", _gcode, k)[0] for k in range(0, len(_gcode) - 3, 4)}
    check("[G] compiled guard (read from the ROM) carries 0x0809395A and gStorage 0x020397B0",
          {0x0809395A, 0x020397B0} <= _glits)
    # Exhaustive: after the patch, the ONLY direct caller of the count routine
    # is special 0x85's wrapper -- no storage-system path skips the guard.
    _left = [o for o in range(0, len(rom) - 4, 2)
             if (rom[o + 1] & 0xF8) == 0xF0 and _bl(rom, o) == _count]
    check("[G] built: the only remaining BL to the count routine is special 0x85's wrapper",
          len(_left) == 1 and 0x08000000 + _left[0] - (_w & ~1) < 16,
          str([hex(0x08000000 + o) for o in _left]))
    # ---- [L] link-trade sweep (rowe_parity.md §13.53, 2026-09-30) ----------
    _ls, _lt = bp.LINK_TRADE_BL_FILE_OFF, bp.LINK_TRADE_TRAMPOLINE_FILE_OFF
    _sep = bp.STRING_EXPAND_PLACEHOLDERS
    _case0 = struct.unpack_from("<I", orig, 0x053EB4)[0]   # CB2_SaveAndEndTrade's table, entry 0
    _c0 = _case0 - 0x08000000
    check("[L] base: CB2_SaveAndEndTrade's state 0 loads \"Communication standby\" "
          "and branches to the BL at the site, which calls StringExpandPlaceholders",
          _case0 == 0x0805404C
          and struct.unpack_from("<I", orig, ((_c0 + 14 + 4) & ~3) + 8)[0] == 0x0841E325
          and bytes(orig[_c0 + 16:_c0 + 18]) == bytes.fromhex("45e0")
          and _bl(orig, _ls) == _sep)
    _ptrs = [o for o in range(0, len(orig) - 3, 4)
             if struct.unpack_from("<I", orig, o)[0] == 0x08053E8D]
    check("[L] base: CB2_SaveAndEndTrade has one pointer to it (CB2_TryLinkTradeEvolution's "
          "pool, 0x080537F8) and no BL callers",
          _ptrs == [0x0537F8]
          and not any(_bl(orig, o) == 0x08053E8C for o in range(0, len(orig) - 4, 2)
                      if (orig[o + 1] & 0xF8) == 0xF0))
    check("[L] base: CheckHeap+8 is vanilla, and nothing calls it or points at it",
          bytes(orig[_lt:_lt + 8]) == bp.LINK_TRADE_DEAD_BYTES
          and not any(_bl(orig, o) == 0x08000000 + _lt
                      for o in range(0, len(orig) - 4, 2)
                      if (orig[o + 1] & 0xF8) == 0xF0)
          and struct.pack("<I", 0x08000000 + _lt + 1) not in orig)
    check("[L] built: the site calls the CheckHeap+8 trampoline",
          _bl(rom, _ls) == 0x08000000 + _lt)
    _lshim = int(_re.search(r"^([0-9a-f]+) T CharacterMode_LinkTradeSweepThenExpand$",
                            _nm, _re.M).group(1), 16)
    _sweep = int(_re.search(r"^([0-9a-f]+) T CharacterMode_SweepPartyToPC$",
                            _nm, _re.M).group(1), 16)
    check("[L] trampoline is ldr r3,[pc]; bx r3 -> CharacterMode_LinkTradeSweepThenExpand",
          bytes(rom[_lt:_lt + 8]) == struct.pack("<HHI", 0x4B00, 0x4718, _lshim | 1))
    _l0 = (_lshim & ~1) - 0x08000000
    _lcode = bytes(rom[_l0:_l0 + 0x24])
    check("[L] compiled link shim (read from the ROM) BLs CharacterMode_SweepPartyToPC "
          "and carries StringExpandPlaceholders",
          any(_bl(rom, _l0 + k) == (_sweep & ~1) for k in range(0, 0x20, 2))
          and (_sep | 1) in {struct.unpack_from("<I", _lcode, k)[0]
                             for k in range(0, len(_lcode) - 3, 4)})

    # ---- [H] field moves (src/character_mode.c CharacterMode_FieldMoveCanLearn,
    # 2026-10-04): any party mon can use an HM in the bag while the mode is on.
    _cml = bp.CAN_MON_LEARN_TM_TUTOR
    _fsites = [o for o, _ in bp.FIELD_MOVE_BL_SITES]
    _base_callers = sorted(o for o in range(0, len(orig) - 4, 2)
                           if (orig[o + 1] & 0xF8) == 0xF0 and _bl(orig, o) == _cml)
    check("[H] base: exactly five BLs to CanMonLearnTMTutor: the three field-move sites, "
          "Dig (0x08A035B4) and TM teaching (0x089C6D58)",
          _base_callers == sorted(_fsites + [0xA035B4, 0x9C6D58]),
          str([hex(0x08000000 + o) for o in _base_callers]))
    check("[H] base: the Fly site passes HM02 (438) and the Grim Woods site HM01 (437)",
          bytes(orig[0xA0357C:0xA03582]) == bytes.fromhex("db21019a4900")
          and bytes(orig[0xA0350E:0xA03514]) == bytes.fromhex("b6213200ff31"))
    _fhook = int(_re.search(r"^([0-9a-f]+) T CharacterMode_FieldMoveCanLearn$",
                            _nm, _re.M).group(1), 16)
    check("[H] built: the three sites call CharacterMode_FieldMoveCanLearn",
          all(_bl(rom, o) == _fhook & ~1 for o in _fsites))
    _left = sorted(o for o in range(0, len(rom) - 4, 2)
                   if (rom[o + 1] & 0xF8) == 0xF0 and _bl(rom, o) == _cml)
    _f0 = (_fhook & ~1) - 0x08000000
    _fcode = bytes(rom[_f0:_f0 + 0x80])
    check("[H] built: Dig and TM teaching still call CanMonLearnTMTutor directly, and "
          "nothing else does except the compiled hook's own fallback",
          [o for o in _left if not _f0 <= o < _f0 + 0x80] == [0x9C6D58, 0xA035B4],
          str([hex(0x08000000 + o) for o in _left]))
    _flits = {struct.unpack_from("<I", _fcode, k)[0] for k in range(0, len(_fcode) - 3, 4)}
    check("[H] compiled hook (read from the ROM) carries CanMonLearnTMTutor and flag 0x18F8",
          {_cml | 1, 0x18F8} <= _flits, str(sorted(hex(x) for x in _flits)))

    # ---- [H] lava Surf (2026-10-05): the magma script's Fire-type search is
    # reached through a tail that first asks the ordinary Surf question.
    _ls = bp.LAVA_SPLICE_FILE_OFF
    check("[H] base: CFRU's water routine returns the magma script, whose Fire search "
          "(setvar 0x8000, 10; special 0xB2) sits at the splice and rejoins at compare VAR_RESULT, 6",
          struct.unpack_from("<I", orig, 0xA00DA4)[0] == 0x089A4A52
          and bytes(orig[_ls:_ls + 8]) == bytes.fromhex("1600800a0025b200")
          and bytes(orig[0x9A4A6F:0x9A4A74]) == bytes.fromhex("210d800600"))
    _lslot = int(_re.search(r"^([0-9a-f]+) T CharacterMode_LavaSurfSlot$", _nm, _re.M).group(1), 16)
    _lt = struct.unpack_from("<I", rom, _ls + 1)[0]
    _t = _lt - 0x08000000
    _want = (bytes([0x23]) + struct.pack("<I", _lslot | 1)
             + bytes.fromhex("210d800600") + bytes([0x06, 0x01]) + struct.pack("<I", _lt + 21)
             + bytes([0x05]) + struct.pack("<I", 0x089A4A6F)
             + bytes.fromhex("1600800a0025b200") + bytes([0x05]) + struct.pack("<I", 0x089A4A6F))
    check("[H] built: the splice is goto <tail>; nop x3, and the tail callasms "
          "CharacterMode_LavaSurfSlot, keeps the Fire search as its fallback and rejoins at 0x089A4A6F",
          rom[_ls] == 0x05 and bytes(rom[_ls + 5:_ls + 8]) == b"\x00\x00\x00"
          and 0 <= _t < len(rom) - len(_want) and bytes(rom[_t:_t + len(_want)]) == _want,
          bytes(rom[_ls:_ls + 8]).hex())
    _l0 = (_lslot & ~1) - 0x08000000
    _llits = {struct.unpack_from("<I", rom, a)[0] for a in range(_l0, _l0 + 0x80) if a % 4 == 0}
    check("[H] compiled CharacterMode_LavaSurfSlot (read from the ROM) carries flag 0x18F8 "
          "and PartyHasMonWithFieldMovePotential",
          {0x18F8, 0x08A00A65} <= _llits)

    # ---- [O] overworld sprite (../game_plans/overworld_sprites.md, 2026-10-03)
    # Expected art comes from sprites/ow_player/ and the BASE ROM, never from
    # the planner's output, so a build that wrote the wrong bytes fails here.
    _R = lambda a: a - 0x08000000
    _af = bp.AVATAR_FN_FILE_OFF
    _ahook = int(_re.search(r"^([0-9a-f]+) T CharacterMode_CustomAvatarGfx$", _nm, _re.M).group(1), 16)
    _gtab = int(_re.search(r"^([0-9a-f]+) A gCharacterOwGfx$", _nm, _re.M).group(1), 16)
    _callers = sorted(o + 0x08000000 for o in range(0x9C0000, 0x9D0000, 2)
                      if (orig[o + 1] & 0xF8) == 0xF0 and _bl(orig, o) == owp.AVATAR_FN)
    check("[O] base: GetCustomGraphicsIdByState has exactly its five known callers and its "
          "per-state var pool (walk/run 0x4054 first)",
          bytes(orig[_af:_af + 8]) == owp.AVATAR_FN_ORIG
          and _callers == [0x089C9D36, 0x089C9D78, 0x089C9DD0, 0x089C9E10, 0x089C9E2A]
          and struct.unpack_from("<7I", orig, _R(owp.AVATAR_VAR_POOL)) == owp.AVATAR_POOL_ORDER,
          [hex(c) for c in _callers])
    check("[O] built: the trampoline is ldr r3,[pc]; bx r3 -> CharacterMode_CustomAvatarGfx",
          bytes(rom[_af:_af + 8]) == struct.pack("<HHI", 0x4B00, 0x4718, _ahook | 1))
    _sheets = owp.sheets()
    _ids = struct.unpack_from("<%dH" % n_chars, rom, _R(_gtab))
    _want_kind = []
    for _c in chars:
        _nmc = _c["character"]
        _want_kind.append(None if _c.get("hidden") else
                          "costume" if _nmc in owp.NATIVE_COSTUMES else
                          "sheet" if _nmc in _sheets else None)
    check("[O] built: the id table gives every offered character with art an id, and no one else",
          all((_ids[i] != 0) == (k is not None) for i, k in enumerate(_want_kind))
          and all(_ids[i] == owp.NATIVE_COSTUMES[c["character"]]
                  for i, (c, k) in enumerate(zip(chars, _want_kind)) if k == "costume"),
          "%d ids" % sum(1 for x in _ids if x))
    _palrefs = {struct.unpack_from("<I", rom, _R(r))[0] for r in owp.PAL_TABLE_REFS}
    _pt = _R(next(iter(_palrefs)))
    _base_pt = bytes(orig[_R(owp.PAL_TABLE):_R(owp.PAL_TABLE) + owp.PAL_TABLE_ENTRIES * 8])
    _pals = {}
    _i = 0
    while True:
        _p, _tag = struct.unpack_from("<IH", rom, _pt + 8 * _i)
        if _tag == owp.PAL_TAG_NONE:
            break
        _pals[_tag] = _p
        _i += 1
    check("[O] built: all three palette-table readers share one copy that starts with the "
          "base table verbatim and ends {0, 0x11FF}",
          len(_palrefs) == 1 and bytes(rom[_pt:_pt + len(_base_pt)]) == _base_pt
          and struct.unpack_from("<IH", rom, _pt + 8 * _i) == (0, owp.PAL_TAG_NONE))
    _art_bad, _ranges = [], []
    for i, k in enumerate(_want_kind):
        if k != "sheet":
            continue
        _e = _sheets[chars[i]["character"]]
        _fb = _e["width"] * _e["height"] // 2
        _gfx = open(os.path.join(owp.SHEETS, _e["stem"] + ".4bpp"), "rb").read()
        _pal = open(os.path.join(owp.SHEETS, _e["stem"] + ".gbapal"), "rb").read()
        _gid = _ids[i]
        _slot = _R(owp.OW_TABLES[_gid >> 8]) + (_gid & 0xFF) * 4
        _info = struct.unpack_from("<I", rom, _slot)[0]
        _tag, _refl, _size, _w, _h = struct.unpack_from("<HHHhh", rom, _R(_info) + 2)
        _anims, _imgs = struct.unpack_from("<II", rom, _R(_info) + 0x18)
        _ok = (struct.unpack_from("<I", orig, _slot)[0] == 0 and (_w, _h, _size) == (_e["width"], _e["height"], _fb)
               and _anims == owp.PLAYER_ANIMS and _refl == owp.PAL_TAG_NONE
               and _tag in _pals and bytes(rom[_R(_pals[_tag]):_R(_pals[_tag]) + 32]) == _pal)
        _ranges += [(_R(_info), 0x24), (_R(_imgs), 8 * owp.FRAMES), (_R(_pals.get(_tag, 0x08000000)), 32)]
        for _f, _src in enumerate(owp.FRAME_MAP):
            _d, _sz = struct.unpack_from("<IH", rom, _R(_imgs) + 8 * _f)
            _ok = _ok and _sz == _fb and bytes(rom[_R(_d):_R(_d) + _fb]) == _gfx[_src * _fb:(_src + 1) * _fb]
            if bytes(orig[_R(_d):_R(_d) + _fb]) != _gfx[_src * _fb:(_src + 1) * _fb]:   # not one of the game's own frames
                _ranges.append((_R(_d), _fb))
        if not _ok:
            _art_bad.append(chars[i]["character"])
    check("[O] built: every sheet character's id was a NULL slot and now draws its own sheet "
          "(20 frames in FRAME_MAP order, its palette, player anims)",
          not _art_bad and any(k == "sheet" for k in _want_kind), ", ".join(_art_bad[:5]))
    _ours = set(_ids)
    _other = [(t, e) for t in range(3) for e in range(256)
              if ((t << 8) | e) not in _ours
              and struct.unpack_from("<I", rom, _R(owp.OW_TABLES[t]) + 4 * e)[0]
              != struct.unpack_from("<I", orig, _R(owp.OW_TABLES[t]) + 4 * e)[0]]
    check("[O] built: no other overworld table entry changed (no NPC or opponent sprite)",
          not _other, str(_other[:4]))
    _ranges.append((_pt, 8 * (_i + 1)))
    _ranges.append((_R(_gtab), 2 * n_chars))
    _targets = owp.credible_targets(orig)
    import array
    import bisect as _bis
    _in_text = lambda a: owp.TEXT_AREA[0] <= a < owp.TEXT_AREA[1]
    _hit = [hex(s) for s, ln in _ranges
            if any(orig[s:s + ln] != b"\xff" * ln for _ in [0])
            or (not _in_text(s) and
                _bis.bisect_right(_targets, s - owp.POINTER_MARGIN) != _bis.bisect_left(_targets, s + ln))]   # forbidden: [t, t + margin)
    check("[O] base: every byte the sprites occupy was 0xFF and no table or literal pool "
          "points into it (or within 0x800 before it; in the wiped text area see the next check)", not _hit, ", ".join(_hit[:4]))
    # The wiped text: whatever still points there must read the 0xFF it read before. Counted here on its own (a plain
    # scan of every word at every alignment), not with the planner's text_targets().
    _lo, _hi = owp.TEXT_AREA
    _pointed = set()
    for _al in range(4):
        _w = array.array("I")
        _w.frombytes(bytes(orig[_al:_al + ((len(orig) - _al) & ~3)]))
        _pointed.update(v - bp.ROM_BASE for v in _w if _lo <= v - bp.ROM_BASE < _hi)
    _lost = sorted(t for t in _pointed if orig[t] == 0xFF and rom[t] != 0xFF)
    _moved = [k for k in range(_lo + 1, _hi) if rom[k] != orig[k] and orig[k] == 0xFF and orig[k - 1] != 0xFF]
    check("[O] wiped text area: every byte something points to, and the byte that ends each text, is still 0xFF",
          len(_pointed) > 1000 and not _lost and not _moved, str([hex(x) for x in (_lost + _moved)[:4]]))

    # ---- [S] 100% catch for on-roster species (2026-10-09) ----------------
    _syms = {}
    for _l in subprocess.run(["arm-none-eabi-nm", os.path.join(ROOT, "build", "character_mode.elf")],
                             check=True, capture_output=True, text=True).stdout.splitlines():
        _p = _l.split()
        if len(_p) == 3:
            _syms[_p[2]] = int(_p[0], 16)
    _stub, _fn = _syms["CharacterMode_CatchOddsStub"], _syms["CharacterMode_CatchOdds"]
    _site = bp.CATCH_ODDS_FILE_OFF
    check("[S] base: atkEF_handleballthrow's `cmp r5,#254 ; bls 0x089C8E24` is at the site, "
          "and its literals give gBattlerPartyIndexes 0x02023BCE / gEnemyParty 0x0202402C",
          orig[_site:_site + 4] == bytes.fromhex("fe2d63d9")
          and struct.unpack_from("<I", orig, 0x9C8E10)[0] == 0x02023BCE
          and struct.unpack_from("<I", orig, 0x9C8E14)[0] == 0x0202402C)
    check("[S] built: the odds compare is a BL to CharacterMode_CatchOddsStub",
          bl_target(_site) == _stub & ~1, hex(bl_target(_site) or 0))
    _so = (_stub & ~1) - bp.ROM_BASE
    _sh = struct.unpack_from("<10H", rom, _so)
    check("[S] built: the stub passes r5 to CharacterMode_CatchOdds, writes it back, and "
          "returns to 0x089C8D5C when it is above 254, else to 0x089C8E24",
          _sh[0] == 0xB500 and _sh[1] == 0x1C28 and bl_target(_so + 4) == _fn & ~1
          and _sh[4] == 0x1C05 and _sh[5] == 0xBC02 and _sh[6] == 0x2DFE
          and _sh[7] == 0xD800 and _sh[8] == 0x31C8 and _sh[9] == 0x4708
          and bp.ROM_BASE + _site + 4 + 1 + 200 == 0x089C8E25)
    _fc = rom[(_fn & ~1) - bp.ROM_BASE:_so]
    _fl = {struct.unpack_from("<I", _fc, k)[0] for k in range(0, len(_fc) - 3, 4)}
    check("[S] built: CharacterMode_CatchOdds reads gBankTarget, gBattlerPartyIndexes and "
          "gEnemyParty, asks IsSpeciesAllowedForCharacter and returns 255",
          {0x02023D6C, 0x02023BCE, 0x0202402C} <= _fl
          and any(bl_target((_fn & ~1) - bp.ROM_BASE + k) == _syms["IsSpeciesAllowedForCharacter"] & ~1
                  for k in range(0, len(_fc) - 3, 2))
          and any(struct.unpack_from("<H", _fc, k)[0] & 0xF8FF == 0x20FF
                  for k in range(0, len(_fc) - 1, 2)))

    # ---- A. new games start with battle animations off (QoL A3, 2026-10-28) ----------------------------------------
    check("[A] SetDefaultOptions stores +0x15 = 0xFD (Unbound's own bits + battle scene off; base: movs r0,#0xF9)",
          bytes(orig[0x5499A:0x549A0]) == bytes.fromhex("4042f9205075") and bytes(rom[0x5499A:0x549A0]) == bytes.fromhex("4042fd205075"))
    check("[A] instant HP bar (fixed 2026-11-14): CFRU's MoveBattleBar tail keeps scale 6 and passes toAdd 255; "
          "CalcNewBarValue's fixed-point step (max HP < 48) is a whole bar (base: the max-HP/48 call, bl __divsi3)",
          all(bytes(orig[a - bp.ROM_BASE:a - bp.ROM_BASE + len(o)]) == o and bytes(rom[a - bp.ROM_BASE:a - bp.ROM_BASE + len(n)]) == n
              for a, o, n in bp.HPBAR_SITES)
          and bytes(rom[0x9A35C4:0x9A35C6]) == bytes.fromhex("0624"))

    # ---- Q. free move tutors (QoL 2026-10-17) --------------------------------------------------------------------
    _B = bp.ROM_BASE
    check("[Q] Heart Scale relearners (Move Maniac x2, his brother): gates are gotos to the ask, payments loop back "
          "(base: checkitem / removeitem 0x6F)",
          all(rom[g - _B] == 0x05 and struct.unpack_from("<I", rom, g - _B + 1)[0] == a and orig[g - _B:g - _B + 2] == b"\x47\x6f"
              for g, a in bp.FT_HS_GATES)
          and all(rom[p_ - _B] == 0x05 and struct.unpack_from("<I", rom, p_ - _B + 1)[0] == c and orig[p_ - _B:p_ - _B + 2] == b"\x45\x6f"
                  for p_, c in bp.FT_HS_PAYS))
    _so = 0x09EA1EA2 - _B
    _pv = _so - 0x10 + bytes(orig[_so - 0x10:_so]).rfind(bytes.fromhex("1600800f00"))
    check("[Q] BP: the egg-move teacher's compare and price are 0 (base 15); the BP tutors' purchase compares BP to 0 "
          "and no longer subtracts",
          all(bytes(rom[a - _B:a - _B + len(new)]) == new and bytes(orig[a - _B:a - _B + len(old)]) == old
              for a, old, new in bp.FT_SISTER + bp.FT_BP_ROUTINE)
          and bytes(rom[_pv:_pv + 5]) == bytes.fromhex("1600800000"))
    check("[Q] 10 shard tutors: 20 checkitem/removeitem SHARD ops -> setvar VAR_RESULT, 1",
          all(bytes(rom[a - _B:a - _B + 5]) == bytes.fromhex("160d800100") and orig[a - _B] in (0x45, 0x47)
              for a in bp.FT_SHARD_OPS) and len(bp.FT_SHARD_OPS) == 20)

    # ---- M. Mart evolution items (QoL A1, 2026-10-24) --------------------------------------------------------------
    # Every [mart][set] list is rebuilt from the BASE ROM (its pokemart lists, its evolution table, the rosters) and
    # compared with the built ROM's; the BL reaches CharacterMode_CreatePokemartMenu through CheckHeap+16.
    _msym = {k: _syms[k] for k in ("gMartPtrs", "gMartSet", "gMartCount", "gMartSetCount", "gMartLists",
                                  "CharacterMode_CreatePokemartMenu")}
    _marts = bp.find_marts(orig)
    with open(os.path.join(bp.CM_DIR, "rosters.bin"), "rb") as _f:
        _sets = bp.mart_need_sets(orig, _f.read(), manifest)
    _dist = sorted({x for x in _sets if x})
    _R = lambda a: a - bp.ROM_BASE
    _nm, _ns = struct.unpack_from("<HH", rom, _R(_msym["gMartCount"]))
    _good = (_nm, _ns) == (len(_marts), len(_dist)) and \
        list(struct.unpack_from("<%dI" % _nm, rom, _R(_msym["gMartPtrs"]))) == list(_marts)
    for _i, (_mp, _stock) in enumerate(_marts.items()):
        for _k, _st in enumerate(_dist):
            _q = _R(struct.unpack_from("<I", rom, _R(_msym["gMartLists"]) + 4 * (_i * _ns + _k))[0])
            _got = []
            while struct.unpack_from("<H", rom, _q)[0]:
                _got.append(struct.unpack_from("<H", rom, _q)[0]); _q += 2
            _good = _good and _got == _stock + [x for x in _st if x not in _stock]
    _good = _good and all(rom[_R(_msym["gMartSet"]) + c] == (_dist.index(_sets[c]) + 1 if _sets[c] else 0)
                          for c in range(len(_sets)))
    check("[M] Mart evolution items: every [mart][set] list = the base ROM's stock + the set's missing items; "
          "per-character set index (%d marts x %d sets)" % (len(_marts), len(_dist)), _good)
    _mt = bp.MART_TRAMPOLINE_FILE_OFF
    check("[M] the pokemart BL -> CheckHeap+16 trampoline -> CharacterMode_CreatePokemartMenu (base: BL CreatePokemartMenu)",
          rom[bp.MART_SITE_FILE_OFF:bp.MART_SITE_FILE_OFF + 4] == bp.thumb_bl(bp.ROM_BASE + bp.MART_SITE_FILE_OFF, bp.ROM_BASE + _mt)
          and rom[_mt:_mt + 8] == struct.pack("<HHI", 0x4B00, 0x4718, _msym["CharacterMode_CreatePokemartMenu"] | 1)
          and orig[bp.MART_SITE_FILE_OFF:bp.MART_SITE_FILE_OFF + 4] == bp.thumb_bl(bp.ROM_BASE + bp.MART_SITE_FILE_OFF, bp.CREATE_POKEMART_MENU)
          and orig[_mt:_mt + 8] == bp.MART_TRAMPOLINE_ORIG)

    _kt = bp.KIT_TRAMPOLINE_FILE_OFF
    check("[K] starter kit (QoL C11/C16 2026-11-07): NewGameInitData's last BL -> CheckHeap+24 trampoline -> "
          "CharacterMode_NewGameKit (base: BL ResetTrainerTowerResults; CheckHeap's dead bytes)",
          rom[bp.KIT_SITE_FILE_OFF:bp.KIT_SITE_FILE_OFF + 4] == bp.thumb_bl(bp.ROM_BASE + bp.KIT_SITE_FILE_OFF, bp.ROM_BASE + _kt)
          and rom[_kt:_kt + 8] == struct.pack("<HHI", 0x4B00, 0x4718, _syms["CharacterMode_NewGameKit"] | 1)
          and orig[bp.KIT_SITE_FILE_OFF:bp.KIT_SITE_FILE_OFF + 4] == bp.thumb_bl(bp.ROM_BASE + bp.KIT_SITE_FILE_OFF, bp.RESET_TRAINER_TOWER)
          and orig[_kt:_kt + 8] == bp.KIT_TRAMPOLINE_ORIG)

    # ---- X. party-wide Exp. Share with CM off: native, pinned (2026-10-24) ----------------------------------------
    # Unbound's new-game init script (traced live: ScrCmd_setflag, script 0x09E70DB0) runs a straight line of setflags
    # that includes setflag 0x9F2, and the exp award's party share reads FlagGet(0x9F2) (literal pools 0x089E2154 /
    # 0x089E268C). Live layer: tools/test_harness/run_expshare_test.sh.
    check("[X] the new-game script's unconditional `setflag 0x9F2` is intact (base and built)",
          orig[0x1E70E21:0x1E70E24] == b"\x29\xf2\x09" and rom[0x1E70DB0:0x1E70E40] == orig[0x1E70DB0:0x1E70E40]
          and all(orig[o] == 0x29 for o in range(0x1E70DB5, 0x1E70DDD, 3)))
    check("[X] the exp award's two FlagGet(0x9F2) literals are intact (base and built)",
          all(struct.unpack_from("<I", orig, o)[0] == 0x9F2 and rom[o:o + 4] == orig[o:o + 4]
              for o in (0x9E2154, 0x9E268C)))

    if assert_tally(checks_run, EXPECT_CHECKS, "verify_artifacts"):
        return 1
    print("\n%s -- %d checks ran"
          % ("ALL PASS" if not failures else "FAILURES: " + ", ".join(failures),
             checks_run))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
