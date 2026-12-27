#!/usr/bin/env python3
"""Build the Character Mode patched ROM for Pokemon Unbound v2.1.1.1.

Pipeline (all addresses from docs/ROUTINE_MAP.md v8, double-confirmed):
  1. verify the source ROM against rom.sha1
  2. compile src/character_mode.c (arm-none-eabi-gcc, Thumb, -mlong-calls)
  3. lay out data blobs + code in the confirmed-free block at file 0x00B2B280
  4. link at the real injection address (src/unbound.ld pins engine symbols)
  5. splice data + code into a ROM copy
  6. apply the hooks:
       a. bl retarget at 0x089C8CA6 (atkEF_handleballthrow's
          FlagGet(FLAG_NO_CATCHING) call -> CharacterMode_CatchFlagGet)
       b. 8-byte entry trampoline at 0x089C905C (GiveMonToPlayer ->
          CharacterMode_GiveMonToPlayer)
       c. bl retarget of the 4 real random-table-roll `bl CreateWildMon`
          call sites (TryGenerateWildMon primary+double, GenerateFishingWildMon
          primary+double) -> CharacterMode_CreateWildMon (10% chance to
          override the wild-roll species with a roster member;
          docs/ROUTINE_MAP.md v17 — raid/swarm/scripted/DexNav sites
          deliberately NOT hooked)
  7. self-verify: original-byte preconditions, free-space precondition,
     disassemble the patched sites back and check the expected shape
  8. write build/unbound-cm.gba (+ .sha1) and, if flips is present,
     build/unbound-cm.bps (this flips build only supports IPS/BPS)

Distribution is ALWAYS the patch, never the ROM.
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ROM = os.path.join(ROOT, "rom", "Pokemon Unbound (v2.1.1.1).gba")
BUILD = os.path.join(ROOT, "build")
CM_DIR = os.path.join(HERE, "character_mode")

sys.path.insert(0, CM_DIR)
import optin_script
import egg_hook
import pc_hook
import trade_hook
import unbound_ow_player

ROM_BASE = 0x08000000

# --- in-game roster display: a START menu row (../game_plans/roster_display.md,
# user decision 2026-09-27). Unbound's graphical START menu is built from a
# 12-record table; record 6 ("Costume Box") is DEAD -- the builder's case 6
# never appends it -- so Roster takes that slot. Three verify-then-write
# patches, nothing resized (src/roster_display.c has the full story):
START_RECORD_TABLE   = 0xA6D160               # 12 x 16 B {cb, text, u16 gfx, u8 frame, u8, u16 var, u8, u8}
START_RECORD6_OFF    = START_RECORD_TABLE + 6 * 16
START_RECORD6_ORIG   = bytes.fromhex("69d70108cbe4a408f1270100405001 00".replace(" ", ""))
# Roster's own icon (2026-10-03; it used to borrow the Pokemon List icon,
# frame 2). The bar's main sheet (tag 0x27F0) is a 10-frame LZ77 sheet; the
# sheet struct {ptr, u16 size, u16 tag} is repointed to a copy with one more
# frame (tools/character_mode/roster_start_icon.txt, drawn in the sheet's own
# palette 0x27F0) and its size grows 0x1400 -> 0x1600. Nothing in the ROM
# points at the struct; the bar reads it as base 0x08A6D0AC + 0x6C.
ROSTER_ICON_GFX = 0x27F0
START_ICON_SHEET_OFF  = 0xA6D118
START_ICON_SHEET_ORIG = bytes.fromhex("b8b3b108" "0014" "f027")
START_ICON_FRAMES     = 10
ROSTER_ICON_FRAME     = START_ICON_FRAMES      # appended as frame 10
ROSTER_ICON_TXT       = os.path.join(CM_DIR, "roster_start_icon.txt")
# The new sheet lives in the 344 KB 0xFF run past the encounter markers. Unlike
# the rest of that run, file 0x01634000-0x01635A50 has no word anywhere in the
# ROM pointing into it (scanned 2026-10-03; 0x09635A51 is the first).
START_ICON_FILE_OFF   = 0x01634000
START_ICON_FILE_END   = 0x01635A50
START_CASE6_OFF      = 0xA0BA86               # builder jump table: case 6 byte
START_CASE6_ORIG, START_CASE6_APPEND = 0x11, 0x1D  # -> 0x08A0BAA2 skip / 0x08A0BABA append
# 2026-10-30: the order loops' VarGet literal (0xA0C1F4) is no longer patched: record 6
# is "Extras" and always shown (EXP rate, user: "share the Roster slot").
# Injection block: confirmed 0xFF-free, 147 KiB @ file 0x00B2B280 (docs/FREE_SPACE.md)
INJECT_FILE_OFF = 0x00B2B280
INJECT_ROM_ADDR = ROM_BASE + INJECT_FILE_OFF
INJECT_BLOCK_LEN = 147 * 1024

# Phase 3 character sprites (2026-07-25). The 147 KB block above is nearly full
# and the sprite blobs are ~122 KB, so they live in the separate 344 KB 0xFF run
# at file 0x015FBC90. Additive: this never touches the engine's trainer-pic
# table, so locating that table is not a prerequisite and nothing the game
# already draws changes.
CM_SPRITE_PTRS_FILE_OFF  = 0x015FC000
CM_SPRITE_BLOBS_FILE_OFF = 0x015FC800

# Encounter marker (../game_plans/rowe_parity.md §3). Also inside the 344 KB
# 0xFF run above, past the sprite blobs (which end ~file 0x0161FBC8).
# (208+1)*64 = 13,376 B (the last record is the QoL B9 off-roster line).
CM_MARKER_FILE_OFF = 0x01630000
CM_MARKER_STRIDE   = 64
# Unbound's battle-message code was relocated to high ROM, and the relocated
# copy reaches the low-ROM string wrapper through a POOL WORD rather than a BL:
#   0x089BDBDC  ldr r3, =0x080D77F5   (the word at 0x089BDDC8)
#   0x089BDBDE  bl  0x089BE3A2        (a veneer: `bx r3`)
# So the hook is a single-word patch. Exactly one ldr in the ROM reads this
# pool; the four other copies of 0x080D77F5 belong to unrelated callers.
CM_MARKER_POOL_FILE_OFF = 0x009BDDC8
CM_MARKER_ORIG_TARGET   = 0x080D77F5

# Hook sites (docs/ROUTINE_MAP.md v8)
CATCH_BL_FILE_OFF = 0x9C8CA6          # bl call_via_r6 (FlagGet) inside atkEF_handleballthrow
CATCH_BL_ORIG = bytes.fromhex("00F0E6FE")
# 100% catch for on-roster species (2026-10-09): atkEF_handleballthrow's final
# `cmp r5,#254 ; bls 0x089C8E24` -> bl CharacterMode_CatchOddsStub.
CATCH_ODDS_FILE_OFF = 0x9C8D58
CATCH_ODDS_ORIG = bytes.fromhex("FE2D63D9")
GMTP_FILE_OFF = 0x9C905C              # GiveMonToPlayer entry
GMTP_ORIG = bytes.fromhex("70B504001CF0CEFE")
# Starter grant: the givemon(0x79) handler's `bl ScriptGiveMon 0x080A011C`
# (docs/ROUTINE_MAP.md v9) — retargeted to CharacterMode_ScriptGiveMon so the
# first mon given while Character Mode is active becomes the character's
# roster[0] starter.
GIVEMON_BL_FILE_OFF = 0x6C030
GIVEMON_BL_ORIG = bytes.fromhex("34F074F8")
# The handler is ~11MB below the injection block — out of Thumb bl range
# (±4MB) — so the bl goes through an 8-byte near veneer placed in a
# separate confirmed-0xFF block: `ldr r3,[pc,#0]; bx r3; .word wrapper|1`.
# r3 carries ScriptGiveMon's unused1 arg, which CFRU itself documents as
# the hook-in arg ("don't use it for anything") — clobbering it is safe,
# and the wrapper forwards it unread.
GIVEMON_VENEER_FILE_OFF = 0x1B2940  # first bytes of a 34,940-byte 0xFF run @ 0x1B2938
# ⚠️ That run is NOT all free: 460 aligned pointers target it (e.g. the table
# at 0x0845B080, blanked vanilla text). The lowest target is 0x081B2A1C, so
# these 8 bytes are clear of every reference -- checked 2026-09-29. Do not grow
# into the run without re-checking (rowe_parity.md §13.53).

# PC second guard (2026-09-29): byte-identical to Radical Red's addresses.
PSS_COUNT_ALIVE_EXCEPT        = 0x0808C184
PSS_GUARD_BL_FILE_OFFS        = (0x09391A,)   # IsRemovingLastPartyMon: bl Count
PSS_CANSHIFT_BL_FILE_OFF      = 0x093956      # CanShiftMon: bl Count
PSS_CANSHIFT_TAIL_FILE_OFF    = 0x09395A      # lsls; cmp -> b <epilogue 0x0809399A>; nop
PSS_GUARD_TRAMPOLINE_FILE_OFF = 0x002BEC      # CheckHeap (unused debug routine)
# Link-trade sweep (2026-09-30, rowe_parity.md §13.53): byte-identical to Radical
# Red's. The one BL to StringExpandPlaceholders in CB2_SaveAndEndTrade
# (0x08053E8C), shared by state 0 "Communication standby" and state 2 "Saving",
# both before LinkFullSave_Init. Trampoline: CheckHeap's second 8 bytes.
LINK_TRADE_BL_FILE_OFF         = 0x0540EC
STRING_EXPAND_PLACEHOLDERS     = 0x08008FCC
LINK_TRADE_TRAMPOLINE_FILE_OFF = 0x002BF4      # CheckHeap + 8
LINK_TRADE_DEAD_BYTES          = bytes.fromhex("2868211c1031fff7")
# Overworld sprite (2026-10-03, ../game_plans/overworld_sprites.md): an entry
# trampoline over CFRU's GetCustomGraphicsIdByState sends it to
# CharacterMode_CustomAvatarGfx; the sprite data is planned by
# tools/character_mode/unbound_ow_player.py into pointer-free 0xFF space.
AVATAR_FN_FILE_OFF = unbound_ow_player.AVATAR_FN - ROM_BASE
# Character-select (v3): the reserved gSpecials[0x1B6] slot (script-
# unreachable stale entry, docs/ROUTINE_MAP.md v8.1) is repointed to the
# injected name-buffering special used by the number-entry select flow.
SPECIAL_1B6_FILE_OFF = 0x160438
SPECIAL_1B6_ORIG = bytes.fromhex("c1371508")  # stale 0x081537C1

# Wild-encounter roster override (docs/ROUTINE_MAP.md v17): CreateWildMon's
# real body (0x08A14838, behind the low-ROM veneer at 0x080829FC) is left
# 100% untouched; instead ONLY the 4 real table-roll `bl CreateWildMon` call
# sites inside the compiled wild_encounter.c unit are retargeted to
# CharacterMode_CreateWildMon. They are near calls (well within Thumb bl's
# ±4MB range of the 0x00B2B280 injection block), so no veneer is needed.
#
# Per-site attribution (docs/ROUTINE_MAP.md v17): every `bl` to 0x08A14838
# in the whole ROM was located (9 near callers + 2 low-ROM veneer callers +
# 1 function pointer) and each was decoded by argument shape + surrounding
# calls against the CFRU donor's wild_encounter.c source. Of the 9 near
# callers, exactly these 4 are genuine random-table rolls; the other
# CreateWildMon reachers are deliberately EXCLUDED:
#   - 0x8A14A4A  CreateScriptedWildMon (setwildbattle; r2=0, r3=firstMon) —
#                a SCRIPTED encounter, spec says never touch it.
#   - 0x8A14C3A  sp117_CreateRaidMon (r2=0, r3=1, FlagSet raid/hidden-ability
#                flags, species+level from two globals) — raid, not a roll.
#   - 0x8A14EAC  TryGenerateSwarmMon (guarded by Random()%100 < SWARM_CHANCE)
#                — swarm, matches the RadicalRed sibling's own exclusion.
#   - 0x89D7B48 / 0x89D863E  DexNav (FindHeaderIndexWithLetter for r2) — not
#                a table roll.
#   - 0x8082B52 / 0x8082B8E  DEAD low-ROM vanilla TryGenerateWildMon /
#                GenerateFishingWildMon copies: their entry points were
#                overwritten with veneers pointing at the live high-ROM
#                versions below, so this old code is unreachable.
#   - function pointer at 0x09EC354C -> the veneer (0x080829FD), a direct
#                pointer call that bypasses these call sites entirely and so
#                never sees the override — correct (not a random roll).
# All four kept sites cover the required set: grass/cave, surf, and rock
# smash all funnel through the single high-ROM TryGenerateWildMon
# (0x08A14EC4, called by Standard/RockSmash/SweetScent/StartRandom
# encounter entries), whose two CreateWildMon calls are the primary +
# double-battle sites; both fishing-rod tiers funnel through
# GenerateFishingWildMon (inlined into FishingWildEncounter 0x08A15BE8).
WILD_CALL_SITES = {
    "trygenwild_primary_0x8a14fe6": (0xA14FE6, bytes.fromhex("fff727fc")),
    "trygenwild_double_0x8a150c4":  (0xA150C4, bytes.fromhex("fff7b8fb")),
    "fishing_primary_0x8a15c20":    (0xA15C20, bytes.fromhex("fef70afe")),
    "fishing_double_0x8a15c54":     (0xA15C54, bytes.fromhex("fef7f0fd")),
}


# Field moves (src/character_mode.c CharacterMode_FieldMoveCanLearn,
# 2026-10-04). Every bl to CanMonLearnTMTutor (0x089F3B6C) in the ROM: five.
# These three decide whether a party mon may use a field move it doesn't know
# (CFRU ONLY_CHECK_ITEM_FOR_HM_USAGE, on in Unbound). Not hooked: 0x08A035B4
# (Dig, TM28, in the party menu) and 0x089C6D58 (teaching a TM).
CAN_MON_LEARN_TM_TUTOR = 0x089F3B6C
FIELD_MOVE_BL_SITES = (
    (0x00A00AE0, "PartyHasMonWithFieldMovePotential (every overworld HM + Flash)"),
    (0x00A03584, "party menu: Fly"),
    (0x00A03516, "party menu: Cut in Grim Woods"),
)

# Lava Surf (2026-10-05). CFRU's magma script asks for a Fire-type with
# `setvar 0x8000, 10; special 0xB2` at LAVA_SPLICE_FILE_OFF. Those 8 bytes
# become `goto <tail>; nop x3`. The tail callasms CharacterMode_LavaSurfSlot
# (mode on: the ordinary Surf check) and falls back to the original two
# commands, then rejoins at the script's `compare VAR_RESULT, 6`.
# Mart evolution items (QoL A1, 2026-10-24; src/character_mode.c
# CharacterMode_CreatePokemartMenu). ScrCmd_pokemart (byte-identical to
# FireRed) calls CreatePokemartMenu at MART_SITE_FILE_OFF; the shim is out of BL
# reach, so the BL goes through 8 bytes at CheckHeap+16 (the dead routine's body,
# after the PSS guard (+0) and link-trade (+8) trampolines; RR uses +16 the same way).
MART_SITE_FILE_OFF = 0x06C3B2
CREATE_POKEMART_MENU = 0x0809C164
MART_TRAMPOLINE_FILE_OFF = 0x002BFC
MART_TRAMPOLINE_ORIG = bytes.fromhex("95ff0028" "08d0e468")
# QoL C11/C16 starter kit (2026-11-07, src/character_mode.c CharacterMode_NewGameKit): NewGameInitData's last BL
# (ResetTrainerTowerResults, vanilla FireRed 0x08054B3E) -> CheckHeap+24 (the routine's last 8 dead bytes, after +0/+8/+16;
# RR's new-game hook uses the same slot) -> the shim. CM_NO_STARTKIT=1 builds the control (BL and bytes untouched).
KIT_SITE_FILE_OFF = 0x054B3E
RESET_TRAINER_TOWER = 0x0815EE0C
KIT_TRAMPOLINE_FILE_OFF = 0x002C04
KIT_TRAMPOLINE_ORIG = bytes.fromhex("28688442f4d10120")
EVO_TABLE_FILE_OFF = 0x19F3A7A          # gEvolutionTable (6 code literals point here), 16 x 8 B per species
EVO_STRIDE = 128
# CFRU methods whose param is an item: ITEM 7, HOLD_ITEM_NIGHT 24, HOLD_ITEM_DAY 25,
# ITEM_LOCATION 34, ITEM_HOLD_ITEM 36, ITEM_NIGHT 39 (TRADE_ITEM 6 needs a trade: no Mart fixes it)
MART_ITEM_METHODS = (7, 24, 25, 34, 36, 39)


def find_marts(rom):
    """Every `pokemart <list>` (script cmd 0x86) whose target is a 0-terminated list of 2..63 distinct items."""
    marts = {}
    for m in re.finditer(rb"\x86(....)", bytes(rom)):
        p = struct.unpack("<I", m.group(1))[0]
        if not (ROM_BASE <= p < ROM_BASE + len(rom) and p % 2 == 0):
            continue
        o, items = p - ROM_BASE, []
        while len(items) < 64:
            v = struct.unpack_from("<H", rom, o + 2 * len(items))[0]
            if v == 0:
                break
            items.append(v)
        if 2 <= len(items) < 64 and all(0 < v < 2000 for v in items) and len(set(items)) == len(items):
            marts[p] = items
    return dict(sorted(marts.items()))


def mart_need_sets(rom, rosters, manifest):
    """Per character: the evolution items its (pre-expanded) roster needs: item-method edges to an on-roster
    target that no other edge reaches. Hidden characters get none."""
    def evos(sp):
        out = []
        for j in range(EVO_STRIDE // 8):
            mt, prm, t, _ = struct.unpack_from("<HHHH", rom, EVO_TABLE_FILE_OFF + sp * EVO_STRIDE + 8 * j)
            if t:
                out.append((mt, prm, t))
        return out
    sets = []
    for rec in manifest["characters"]:
        off, on = rec["roster_offset"], set()
        while True:
            (sid,) = struct.unpack_from("<H", rosters, off)
            off += 2
            if sid == 0:
                break
            on.add(sid)
        need = set()
        for sp in on:
            es = evos(sp)
            other = {t for mt, _, t in es if mt not in MART_ITEM_METHODS}
            need |= {prm for mt, prm, t in es if mt in MART_ITEM_METHODS and t in on and t not in other and prm}
        sets.append(tuple(sorted(need)) if not rec.get("hidden") else ())
    return sets


LAVA_SCRIPT_ROM_ADDR = 0x089A4A52
LAVA_SPLICE_FILE_OFF = 0x009A4A67
LAVA_SPLICE_ORIG = bytes.fromhex("1600800a0025b200")   # setvar 0x8000,10; special 0xB2
LAVA_REJOIN_ROM_ADDR = 0x089A4A6F
LAVA_REJOIN_ORIG = bytes.fromhex("210d800600")         # compare VAR_RESULT, 6


def lava_tail(tail_addr, slot_fn):
    """The script the magma splice jumps to (34 bytes)."""
    orig = tail_addr + 5 + 5 + 6 + 5
    s = bytearray()
    s += bytes([0x23]) + struct.pack("<I", slot_fn | 1)        # callasm
    s += bytes([0x21]) + struct.pack("<HH", 0x800D, 6)         # compare VAR_RESULT, 6
    s += bytes([0x06, 0x01]) + struct.pack("<I", orig)         # if == goto ORIG
    s += bytes([0x05]) + struct.pack("<I", LAVA_REJOIN_ROM_ADDR)
    assert tail_addr + len(s) == orig
    s += LAVA_SPLICE_ORIG                                      # ORIG: the Fire search
    s += bytes([0x05]) + struct.pack("<I", LAVA_REJOIN_ROM_ADDR)
    return bytes(s)


def ow_reserved_ranges(n_chars):
    """File ranges this build fills by other means, kept out of the overworld
    sprite planner (which scans the BASE ROM). verify_artifacts.py replays the
    planner with the same list."""
    sblobs = os.path.join(CM_DIR, "cm_sprite_blobs.bin")
    sblobs_len = os.path.getsize(sblobs) if os.path.isfile(sblobs) else 0
    return [
        (INJECT_FILE_OFF, INJECT_FILE_OFF + INJECT_BLOCK_LEN),
        (CM_SPRITE_PTRS_FILE_OFF, CM_SPRITE_BLOBS_FILE_OFF + sblobs_len),
        (CM_MARKER_FILE_OFF, CM_MARKER_FILE_OFF + (n_chars + 1) * CM_MARKER_STRIDE),  # + B9 off-roster
        (START_ICON_FILE_OFF, START_ICON_FILE_END),
        (GIVEMON_VENEER_FILE_OFF, GIVEMON_VENEER_FILE_OFF + 8),
        (FT_TEXT_ADDR - ROM_BASE, 0x01FE9980),   # free-tutor text and what follows it (ends 0x01FE994C)
        (0x01FF0000, 0x02000000),                # the Legacy learnset lists (cfru-kit cfru_legacy.HACKS)
    ]


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def run(cmd, **kw):
    print("  $", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def roster_icon_tiles():
    """32x32 4bpp, 16 tiles in 4x4 row-major order (the sheet's frame layout)."""
    with open(ROSTER_ICON_TXT) as f:
        rows = [l.rstrip("\n") for l in f]
    assert len(rows) == 32 and all(len(r) == 32 for r in rows), "roster icon must be 32x32"
    px = [[0 if c == "." else int(c, 16) for c in r] for r in rows]
    out = bytearray()
    for t in range(16):
        ty, tx = (t // 4) * 8, (t % 4) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                out.append(px[ty + y][tx + x] | (px[ty + y][tx + x + 1] << 4))
    return bytes(out)


def roster_icon_sheet(rom):
    """The START bar's main sheet with the Roster icon appended, LZ77."""
    import lz77
    src = struct.unpack_from("<I", rom, START_ICON_SHEET_OFF)[0] - ROM_BASE
    size = rom[src + 1] | rom[src + 2] << 8 | rom[src + 3] << 16
    sheet = lz77.decompress(bytes(rom[src:src + size * 2]))
    assert len(sheet) == START_ICON_FRAMES * 0x200, hex(len(sheet))
    raw = sheet + roster_icon_tiles()
    blob = lz77.compress(raw)
    assert lz77.decompress(blob) == raw
    assert len(blob) <= START_ICON_FILE_END - START_ICON_FILE_OFF, "icon sheet overflows its gap"
    return blob


# Move best-version crit +2 (2026-11-24). Unbound's battle crit routine (the one indexing the Gen VII odds table at
# 0x08A69594 and rolling Random) takes the move's stage from bit 3 of byte 3 of its 7-byte per-move record:
# `ldrb r6,[r3,#3] ... lsls r6,r6,#28 ; lsrs r6,r6,#31` (r4 = gCurrentMove, r2 must survive). Those two instructions
# become `bl CRIT_STUB_ADDR`: the stub computes the same bit, answers 2 for a move in the slice's crit_list (the moves
# any generation gave a high crit ratio), and preserves every register but r6. CM_NO_MOVEBEST / CM_NO_CRITPLUS2: control.
CRIT_SITE = 0x089CE4CC
CRIT_OLD = bytes.fromhex("3607f60f")
CRIT_STUB_ADDR = 0x08B4FC00             # end of the verified 147 KiB injection block (its data ends ~0x08B462D0)


def crit_stub(at, ids):
    import tempfile
    asm = (".thumb\n.syntax unified\n.global _start\n_start:\n"
           "  push {r0, r1, lr}\n  lsls r6, r6, #28\n  lsrs r6, r6, #31\n  ldr r0, =L\n"
           "1: ldrh r1, [r0]\n  adds r0, #2\n  cmp r1, r4\n  beq 2f\n  adds r1, #1\n  lsls r1, r1, #16\n  bne 1b\n"
           "  b 3f\n2: movs r6, #2\n3: pop {r0, r1, pc}\n.ltorg\n.balign 2\nL: .hword %s\n"
           % ", ".join(str(i) for i in list(ids) + [0xFFFF]))
    with tempfile.TemporaryDirectory() as d:
        open(d + "/s.s", "w").write(asm)
        subprocess.run(["arm-none-eabi-as", "-mcpu=arm7tdmi", "-o", d + "/s.o", d + "/s.s"], check=True)
        subprocess.run(["arm-none-eabi-ld", "-Ttext", hex(at), "-o", d + "/s.elf", d + "/s.o"], check=True)
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", "-j", ".text", d + "/s.elf", d + "/s.bin"], check=True)
        return open(d + "/s.bin", "rb").read()


def thumb_bl(from_addr, to_addr):
    """Encode a Thumb-1 BL instruction pair at from_addr targeting to_addr."""
    offset = to_addr - (from_addr + 4)
    assert -0x400000 <= offset < 0x400000, f"BL out of range: {offset:#x}"
    imm = (offset >> 1) & 0x3FFFFF
    hi = 0xF000 | ((imm >> 11) & 0x7FF)
    lo = 0xF800 | (imm & 0x7FF)
    return struct.pack("<HH", hi, lo)


# faster stat-change battle messages -- module scope so tools/tests/
# verify_artifacts.py can import them as the single source of truth.
CM_ANIM_ARGS = 0x02023FD4
CM_BATTLE_MSG_SITES = (
    ("stat up",   0x081D6BD1, 0x083FE57C),
    ("stat down", 0x081D6C62, 0x083FE588),
)
CM_WAIT_OLD, CM_WAIT_NEW = 0x0040, 0x0020

# ---- QoL (user 2026-10-17): move tutors, relearners and the egg-move tutor are free --------------------------------
# Addresses read off Unbound v2.1.1.1 (every write asserts the bytes it replaces). CM_NO_FREETUTOR=1: the control.
#  - Heart Scale relearners: the Move Maniac (two checkitem gates + removeitem) and his older brother (one gate +
#    removeitem): each gate (checkitem 0x6F; compare; goto_if = 17 bytes) becomes a goto to the ask; after a lesson,
#    removeitem + "handed over" becomes a goto back to "which Pokemon"; the Heart Scale texts are repointed (the ask and
#    goodbye to Unbound's own level-up wording, the intros to new free texts).
#  - the egg-move teacher (the little sister, 15 BP): her BP compare and the price she subtracts become 0
#  - the BP move tutors (one shared purchase routine): its "BP < price" compare is against 0, its subtraction is gone
#  - 10 shard tutors (checkitem SHARD, N + removeitem): each op becomes setvar VAR_RESULT, 1
FT_HS_GATES = [(0x09E5B32F, 0x09E5B354), (0x09E5B344, 0x09E5B354), (0x09EA1D69, 0x09EA1D79)]   # (gate, ask)
FT_HS_PAYS = [(0x09E5B3AE, 0x09E5B367), (0x09EA1DD6, 0x09EA1D8C)]                              # (removeitem, choose mon)
FT_ASK_PTRS = [0x09E5B356, 0x09EA1D7B]          # loadword operands of "That's a Heart Scale! ... teach a move?"
FT_BYE_PTRS = [0x09E5B3BD, 0x09EA1DE8]          # loadword operands of "... I need a Heart Scale"
FT_INTRO_PTRS = [(0x09E5B326, "maniac"), (0x09EA1D60, "brother")]
FT_ASK_TEXT, FT_BYE_TEXT = 0x09EEF402, 0x09EEF4CA   # "Should I teach a level-up move?" / "... I'm your guy."
FT_SISTER = [(0x09EA1E43, bytes.fromhex("2134500f00"), bytes.fromhex("2134500000"))]   # compare BP, 15 -> 0
FT_BP_ROUTINE = [(0x09EA29F9, bytes.fromhex("2234500480"), bytes.fromhex("2134500000")),      # BP vs price -> BP vs 0
                 (0x09EA2A33, bytes.fromhex("253f00"), bytes.fromhex("000000"))]                # special 0x3F (subtract)
FT_SHARD_OPS = [0x0875B76D, 0x0875B78F, 0x087C39A3, 0x087C39C5, 0x087E7A15, 0x087E7A42, 0x09E56E23, 0x09E56E4F,
                0x09E637EE, 0x09E63830, 0x09E7A551, 0x09E7A595, 0x09E892FE, 0x09E89349, 0x09E8930E, 0x09E89344,
                0x09E94602, 0x09E94644, 0x09E9B8A9, 0x09E9B8EB]
FT_TEXT_ADDR = 0x09FE7000              # blank in base + build, no pointer into 0x09FE6F00..0x09FE7400


def _ft_enc(s):
    cm = {}
    for ln in open(os.path.join(HERE, "charmap.txt"), encoding="utf-8"):
        if ln.startswith("'") and " = " in ln:
            k, v = ln.split(" = ", 1)
            k = k.strip()
            if len(k) == 3:
                cm.setdefault(k[1], int(v.split()[0], 16))
    out = bytearray()
    for ch in s:
        out.append(0xFE if ch == "\n" else 0xFA if ch == "|" else cm[ch])
    return bytes(out) + b"\xFF"


# QoL A3 (2026-10-28): new games start with battle animations off. FireRed's SetDefaultOptions (0x08054954, run at
# boot and on a title-screen reset; a save's own options replace it) ends with Unbound's `movs r0,#0xF9 ; strb
# r0,[r2,#0x15]` (its own option bits, scene bit 2 clear). 0xFD adds optionsBattleSceneOff (+0x15 bit 2). The
# Options menu still turns animations on. CM_NO_ANIMDEFAULT=1 builds the control.
ANIM_DEFAULT_SITE = 0x0805499C


def anim_default(rom):
    if os.environ.get("CM_NO_ANIMDEFAULT") == "1":
        return {}
    o = ANIM_DEFAULT_SITE - ROM_BASE
    assert bytes(rom[o - 2:o + 4]) == bytes.fromhex("4042f9205075"), \
        "SetDefaultOptions' last +0x15 store at %08X holds %s" % (ANIM_DEFAULT_SITE, bytes(rom[o - 2:o + 4]).hex())
    rom[o] = 0xFD                                   # movs r0,#0xFD
    return {"battle_anims_off_default": 1}


# QoL A3 instant HP bar (2026-10-28, fixed 2026-11-14): Unbound has no HP-bar option (its battle options: Effects,
# Difficulty, Exp. Gain, Item Restrictions, Fast Messages, Type Icons). FireRed's MoveBattleBar (0x08049FD8) jumps at
# 0x0804A00C into CFRU's 0x089A35C4, which passes CalcNewBarValue scale 6 (`movs r4,#6`) and a toAdd from 0x089B315C
# (max HP / 48, rounded up), then returns to FireRed's own CalcNewBarValue. toAdd 255 replaces the call (`movs r4,#255;
# nop; nop`; the push/pop around it stay). The scale STAYS 6: FireRed's MoveBattleBarGraphically/CalcBarFilledPixels
# reads currValue as Q24.8 when max HP < 48, so the 10-28 "scale 0" drew every max-HP<48 bar as one red pixel at battle
# start (user report 2026-11-14). Instead CalcNewBarValue's fixed-point step Q(max)/48 is a whole bar (`bl __divsi3` ->
# two `movs r0,r0`). CM_NO_INSTANTHP=1: the control; CM_OLD_HPBAR=1: the 10-28 patch (the red-bar control).
HPBAR_SCALE_SITE = (0x089A35C4, bytes.fromhex("0624"), bytes.fromhex("0024"))     # CM_OLD_HPBAR control only
HPBAR_TOADD_SITE = (0x089A35CC, bytes.fromhex("0ff0c6fd041c"), bytes.fromhex("ff24c046c046"))
HPBAR_QSTEP_SITE = (0x0804A364, bytes.fromhex("99f158fe"), bytes.fromhex("00000000"))
HPBAR_SITES = (HPBAR_TOADD_SITE, HPBAR_QSTEP_SITE)                                 # what the shipping build writes


# EXP rate (user 2026-10-29, ../game_plans/EXP_RATE_PLAN.md; src/exp_rate.c): CFRU's atk23_getexp clamps the award
# with `MathMin(0x190640, exp)`; that BL (byte-identical to RR's 0x09094A82) -> CM_ExpRateMin. The hard-level-cap path
# (award 1) branches to 0x089E200C, past it. The rate is var 0x51FD (0 = x1).
EXPRATE_BL_OFF = 0x089E2006 - ROM_BASE
MATH_MIN = 0x08A13BF0
VAR_EXP_RATE = 0x51FD


def instant_hp(rom):
    if os.environ.get("CM_NO_INSTANTHP") == "1":
        return {}
    sites = (HPBAR_SCALE_SITE, HPBAR_TOADD_SITE) if os.environ.get("CM_OLD_HPBAR") == "1" else HPBAR_SITES
    for a, old, new in sites:
        o = a - ROM_BASE
        assert bytes(rom[o:o + len(old)]) == old, "%08X holds %s, want %s" % (a, bytes(rom[o:o + len(old)]).hex(), old.hex())
        rom[o:o + len(new)] = new
    return {"instant_hp_bar": 1}


def free_tutors(rom):
    if os.environ.get("CM_NO_FREETUTOR") == "1":
        return {}
    def w(a, old, new):
        o = a - ROM_BASE
        assert bytes(rom[o:o + len(old)]) == old, "%08X holds %s, want %s" % (a, bytes(rom[o:o + len(old)]).hex(), old.hex())
        rom[o:o + len(new)] = new
    for gate, ask in FT_HS_GATES:
        o = gate - ROM_BASE
        assert rom[o:o + 3] == b"\x47\x6f\x00" and rom[o + 5] == 0x21 and rom[o + 10] == 0x06, "Heart Scale gate %08X" % gate
        # the gate is 16 bytes; byte 17 is the next command: the ask's own loadword (0x0F; 2026-10-17..12-21 it was
        # blanked, so no lesson) or, after the Maniac's first gate, a goto (0x05)
        assert rom[o + 16] == (0x0F if gate + 16 == ask else 0x05), "Heart Scale gate %08X: not 16 bytes" % gate
        rom[o:o + 16] = b"\x05" + struct.pack("<I", ask) + b"\x00" * 11
    for pay, choose in FT_HS_PAYS:
        o = pay - ROM_BASE
        assert rom[o:o + 5] == bytes.fromhex("456f000100") and rom[o + 5] == 0x0F, "Heart Scale payment %08X" % pay
        rom[o:o + 13] = b"\x05" + struct.pack("<I", choose) + b"\x00" * 8
    for p in FT_ASK_PTRS:
        w(p, struct.pack("<I", 0x09EEF3A9), struct.pack("<I", FT_ASK_TEXT))
    for p in FT_BYE_PTRS:
        w(p, struct.pack("<I", 0x09EEF488), struct.pack("<I", FT_BYE_TEXT))
    t = FT_TEXT_ADDR
    texts = {"maniac": "I am the POKéMON MOVE MANIAC.|I know every single move that\nPOKéMON learn growing up.|I will teach one to your POKéMON\nfree of charge!",
             "brother": "I am the older brother of the\nPOKéMON MOVE MANIAC.|I will teach your POKéMON a move it\ncan learn while leveling up, for free!"}
    for p, k in FT_INTRO_PTRS:
        e = _ft_enc(texts[k])
        assert set(rom[t - ROM_BASE:t - ROM_BASE + len(e)]) == {0xFF}, "text space %08X not blank" % t
        rom[t - ROM_BASE:t - ROM_BASE + len(e)] = e
        o = p - ROM_BASE
        assert rom[o - 2] == 0x0F, "intro loadword %08X" % p
        rom[o:o + 4] = struct.pack("<I", t)
        t = (t + len(e) + 3) & ~3
    for a, old, new in FT_SISTER + FT_BP_ROUTINE:
        w(a, old, new)
    # the sister's price: `setvar 0x8000, 15` right before her call into the BP-subtract routine
    o = 0x09EA1EA2 - ROM_BASE
    pv = bytes(rom[o - 0x10:o]).rfind(bytes.fromhex("1600800f00"))
    assert pv >= 0 and bytes(rom[o:o + 5]) == b"\x04" + struct.pack("<I", 0x09EA1881), "sister price"
    rom[o - 0x10 + pv + 3:o - 0x10 + pv + 5] = b"\x00\x00"
    for a in FT_SHARD_OPS:
        o = a - ROM_BASE
        assert rom[o] in (0x45, 0x47) and rom[o + 1] in (0x30, 0x31, 0x32, 0x33) and rom[o + 2] == 0, "shard op %08X" % a
        rom[o:o + 5] = bytes.fromhex("160d800100")
    return {"heart_scale_relearners": 2, "egg_move_teacher": 1, "bp_tutors": 1, "shard_ops": len(FT_SHARD_OPS)}


def main():
    os.makedirs(BUILD, exist_ok=True)

    # 1. source ROM checksum
    with open(ROM, "rb") as f:
        rom = bytearray(f.read())
    with open(os.path.join(ROOT, "rom.sha1")) as f:
        want = f.read().split()[0]
    got = sha1(rom)
    assert got == want, f"ROM sha1 mismatch: {got} != {want}"
    print(f"ROM verified: {got}")

    # 2. compile
    obj = os.path.join(BUILD, "character_mode.o")
    # The wild-override picker collects one entry per DISTINCT non-legendary
    # family root on the roster, into a fixed-size stack array. Compute the real
    # worst case from the emitted data (same rule the shim applies: skip
    # out-of-range and legendary-flagged species, dedupe by familyRoot) and size
    # the array from it, rather than trusting a literal that silently truncates.
    _meta = open(os.path.join(CM_DIR, "wild_species_meta.bin"), "rb").read()
    _meta_count = len(_meta) // 6
    with open(os.path.join(CM_DIR, "characters_manifest.json")) as _f:
        _cm = json.load(_f)["characters"]
    _worst = 0
    for _c in _cm:
        _roots = set()
        for _sp in (_c.get("roster_species_ids") or []):
            if _sp >= _meta_count:
                continue
            _lmin, _lmax, _flags, _pad, _root = struct.unpack_from("<BBBBH", _meta, _sp * 6)
            if _flags & 1:
                continue
            _roots.add(_root)
        _worst = max(_worst, len(_roots))
    max_wild_roots = _worst + 16          # margin for roster growth
    assert max_wild_roots <= 160, (
        f"MAX_WILD_FAMILY_ROOTS {max_wild_roots} is too much stack for the "
        f"wild picker -- switch it to a static buffer instead of growing it")
    print(f"wild picker: worst-case family roots = {_worst} -> cap {max_wild_roots}")

    # Threshold-gate self-test fixtures, DERIVED. Hardcoding either id is the
    # trap this project has hit repeatedly: after a roster change a literal
    # index silently names a different character, and the check then passes for
    # the wrong reason rather than failing as a stale fixture.
    _hidden_ids = [_i + 1 for _i, _c in enumerate(_cm) if _c.get("hidden")]
    _shown_ids = [_i + 1 for _i, _c in enumerate(_cm) if not _c.get("hidden")]
    assert _shown_ids, "every character is hidden -- nothing would be selectable"
    test_hidden_id = _hidden_ids[0] if _hidden_ids else 0
    test_shown_id = _shown_ids[0]
    print(f"threshold gate: {len(_hidden_ids)} of {len(_cm)} hidden; self-test uses "
          f"hidden id {test_hidden_id or '(none)'}, selectable id {test_shown_id}")

    # Legendary-encounter self-test fixtures, also DERIVED. Split each roster
    # into legendary / non-legendary families using the SAME wild_species_meta
    # legendary bit the picker reads, so the test and the feature can never
    # disagree about what counts as a legendary.
    def _split(rec):
        legend, plain = set(), set()
        for _sp in (rec.get("roster_species_ids") or []):
            if _sp >= _meta_count:
                continue
            _lmin, _lmax, _flags, _pad, _root = struct.unpack_from("<BBBBH", _meta, _sp * 6)
            (legend if (_flags & 1) else plain).add(_root)
        return legend, plain

    test_legend_id = test_nolegend_id = test_alllegend_id = 0
    for _i, _c in enumerate(_cm):
        _legend, _plain = _split(_c)
        if _legend and _plain and not test_legend_id:
            test_legend_id = _i + 1                 # both kinds: once-each applies
        if not _legend and _plain and not test_nolegend_id:
            test_nolegend_id = _i + 1               # no legendary: must be unaffected
        if _legend and not _plain and not test_alllegend_id:
            test_alllegend_id = _i + 1              # §1.2 exemption (Cogita/Tobias)
    assert test_legend_id and test_nolegend_id, (
        "cannot derive legendary-encounter fixtures: need one character with both "
        "legendary and non-legendary families, and one with neither")
    _n_with_legend = sum(1 for _c in _cm if _split(_c)[0])
    print(f"legendary encounters: {_n_with_legend} of {len(_cm)} characters have one; "
          f"self-test uses mixed id {test_legend_id}, no-legendary id {test_nolegend_id}, "
          f"all-legendary id {test_alllegend_id or '(none)'}")

    run(["arm-none-eabi-gcc", "-c", "-g", "-mthumb", "-mcpu=arm7tdmi", "-mtune=arm7tdmi",
         "-O2", "-ffreestanding", "-fno-builtin", "-mlong-calls", "-Wall", "-Wextra",
         f"-DMARKER_ADDR={ROM_BASE + CM_MARKER_FILE_OFF:#x}",
         *(["-DCM_NO_OFFROSTER"] if os.environ.get("CM_NO_OFFROSTER") == "1" else []),
         f"-DMAX_WILD_FAMILY_ROOTS={max_wild_roots}",
         f"-DTEST_HIDDEN_ID={test_hidden_id}", f"-DTEST_SHOWN_ID={test_shown_id}",
         f"-DTEST_LEGEND_CHAR_ID={test_legend_id}",
         f"-DTEST_NOLEGEND_CHAR_ID={test_nolegend_id}",
         f"-DTEST_ALLLEGEND_CHAR_ID={test_alllegend_id}",
         "-Werror", "-o", obj, os.path.join(ROOT, "src", "character_mode.c")])

    # 2b. the roster display unit (same link; roots placed by --defsym)
    with open(os.path.join(CM_DIR, "roster_roots_manifest.json")) as f:
        roots_manifest = json.load(f)
    roster_obj = os.path.join(BUILD, "roster_display.o")
    # 2c. the EXP rate unit (src/exp_rate.c; CM_NO_EXPRATE=1 builds the control: the hook ignores the rate)
    exprate_obj = os.path.join(BUILD, "exp_rate.o")
    run(["arm-none-eabi-gcc", "-c", "-g", "-mthumb", "-mcpu=arm7tdmi", "-mtune=arm7tdmi",
         "-O2", "-ffreestanding", "-fno-builtin", "-mlong-calls", "-Wall", "-Wextra",
         *(["-DCM_NO_EXPRATE"] if os.environ.get("CM_NO_EXPRATE") == "1" else []),
         "-Werror", "-o", exprate_obj, os.path.join(ROOT, "src", "exp_rate.c")])
    run(["arm-none-eabi-gcc", "-c", "-g", "-mthumb", "-mcpu=arm7tdmi", "-mtune=arm7tdmi",
         "-O2", "-ffreestanding", "-fno-builtin", "-mlong-calls", "-Wall", "-Wextra",
         f"-DNUM_CHARACTERS={roots_manifest['characters']}",
         f"-DROSTER_ROOTS_OFF={roots_manifest['roots_offset_bytes']}",
         *(["-DCM_NO_EXTRAS"] if os.environ.get("CM_NO_EXTRAS") == "1" else []),    # control (heal + PC anywhere, 2026-11-11)
         "-Werror", "-o", roster_obj, os.path.join(ROOT, "src", "roster_display.c")])

    # 3. layout: [characters.bin][rosters.bin][names.bin][u16 count][pad]
    #            [wild_species_meta.bin][pad][code]
    with open(os.path.join(CM_DIR, "characters.bin"), "rb") as f:
        characters = f.read()
    with open(os.path.join(CM_DIR, "rosters.bin"), "rb") as f:
        rosters = f.read()
    with open(os.path.join(CM_DIR, "names.bin"), "rb") as f:
        names = f.read()
    with open(os.path.join(CM_DIR, "wild_species_meta.bin"), "rb") as f:
        wild_meta = f.read()
    with open(os.path.join(CM_DIR, "roster_roots.bin"), "rb") as f:
        roster_roots = f.read()
    assert len(roster_roots) == roots_manifest["blob_size_bytes"]
    # needed to derive the live trade test's discriminating character pair by
    # roster content rather than by hardcoded index -- see trade_debug_script
    with open(os.path.join(CM_DIR, "characters_manifest.json")) as f:
        manifest = json.load(f)
    n_chars = len(characters) // 16
    assert n_chars == len(manifest["characters"]), \
        ("characters.bin holds %d records but the manifest lists %d -- re-run "
         "emit_characters.py" % (n_chars, len(manifest["characters"])))

    def _expanded(rec):
        off, ids = rec["roster_offset"], set()
        while True:
            (sid,) = struct.unpack_from("<H", rosters, off)
            off += 2
            if sid == 0:
                return ids
            ids.add(sid)


    off_characters = 0
    off_rosters = off_characters + len(characters)
    off_names = off_rosters + len(rosters)
    off_nameptrs = (off_names + len(names) + 3) & ~3
    off_count = off_nameptrs + n_chars * 4
    off_wild_meta = (off_count + 2 + 3) & ~3
    off_roster_roots = (off_wild_meta + len(wild_meta) + 3) & ~3
    addr = lambda off: INJECT_ROM_ADDR + off

    # Mart evolution items (QoL A1): per pokemart list x distinct roster item set, the stock + missing items.
    # CM_NO_MART=1 builds the control (no data, the BL untouched).
    no_mart = os.environ.get("CM_NO_MART") == "1"
    mart_sets = mart_need_sets(rom, rosters, manifest)
    mart_distinct = [] if no_mart else sorted({x for x in mart_sets if x})
    marts = {} if no_mart else find_marts(rom)
    off_mart_ptrs = (off_roster_roots + len(roster_roots) + 3) & ~3
    off_mart_set = off_mart_ptrs + 4 * len(marts)
    off_mart_counts = (off_mart_set + n_chars + 1) & ~1
    off_mart_lists = (off_mart_counts + 4 + 3) & ~3
    off_mart_data = off_mart_lists + 4 * len(marts) * len(mart_distinct)
    mart_data, mart_list_ptrs = b"", b""
    for _mp, _stock in marts.items():
        for _st in mart_distinct:
            mart_list_ptrs += struct.pack("<I", addr(off_mart_data + len(mart_data)))
            _merged = _stock + [x for x in _st if x not in _stock] + [0]
            mart_data += struct.pack("<%dH" % len(_merged), *_merged)
    mart_blob = (b"".join(struct.pack("<I", _mp) for _mp in marts)
                 + bytes(mart_distinct.index(x) + 1 if (x and not no_mart) else 0 for x in mart_sets))
    mart_blob += b"\x00" * (off_mart_counts - off_mart_ptrs - len(mart_blob))
    mart_blob += struct.pack("<HH", len(marts), len(mart_distinct))
    mart_blob += b"\x00" * (off_mart_lists - off_mart_ptrs - len(mart_blob))
    mart_blob += mart_list_ptrs + mart_data
    print(f"mart evolution items: {len(marts)} marts x {len(mart_distinct)} item sets for "
          f"{sum(1 for x in mart_sets if x)} characters ({len(mart_blob):,} B)"
          + (" -- OFF (CM_NO_MART control)" if no_mart else ""))
    off_code = (off_mart_ptrs + len(mart_blob) + 3) & ~3

    # per-character name pointer array (for the scrolling character list):
    # record layout characters.bin: nameOffset u32 at +0 of each 16B record
    nameptrs = b"".join(
        struct.pack("<I", addr(off_names) + struct.unpack_from("<I", characters, 16 * i)[0])
        for i in range(n_chars))

    # 3b. overworld sprites: planned now (the shim needs the id table's
    # address), written last, after everything else is in place. The planner
    # scans the BASE ROM, so every range this build fills is reserved here,
    # and each write re-checks 0xFF against the ROM as built.
    ow_reserved = ow_reserved_ranges(n_chars)
    ow_writes, ow_patches, ow_table, ow_ids, ow_sources = unbound_ow_player.build(
        rom, manifest["characters"], ow_reserved)
    print(f"overworld sprites: {sum(1 for v in ow_sources.values() if v == 'sheet')} sheets + "
          f"{sum(1 for v in ow_sources.values() if v == 'costume')} native costumes, "
          f"{sum(len(b) for _, b in ow_writes):,} B in {len(ow_writes)} pieces; "
          f"id table @ {ow_table:#x}")

    # 4. link (unbound.ld as an input script augments the default one)
    elf = os.path.join(BUILD, "character_mode.elf")
    run(["arm-none-eabi-ld",
         f"-Ttext={addr(off_code):#x}",
         "--defsym", f"gCharacterTable={addr(off_characters):#x}",
         "--defsym", f"gCharacterRosters={addr(off_rosters):#x}",
         "--defsym", f"gCharacterNames={addr(off_names):#x}",
         "--defsym", f"gCharacterNamePtrs={addr(off_nameptrs):#x}",
         "--defsym", f"gCharacterCount={addr(off_count):#x}",
         "--defsym", f"gWildSpeciesMeta={addr(off_wild_meta):#x}",
         "--defsym", f"gRosterRoots={addr(off_roster_roots):#x}",
         "--defsym", f"gMartPtrs={addr(off_mart_ptrs):#x}",
         "--defsym", f"gMartSet={addr(off_mart_set):#x}",
         "--defsym", f"gMartCount={addr(off_mart_counts):#x}",
         "--defsym", f"gMartSetCount={addr(off_mart_counts + 2):#x}",
         "--defsym", f"gMartLists={addr(off_mart_lists):#x}",
         "--defsym", f"gCharacterOwGfx={ow_table:#x}",
         # The sprite pointer table lives in the SEPARATE free run (see
         # CM_SPRITE_PTRS_FILE_OFF), not in this injection block, so its
         # address is a fixed constant rather than an offset into `addr`.
         "--defsym", f"gCharacterSpritePtrs={ROM_BASE + CM_SPRITE_PTRS_FILE_OFF:#x}",
         "-o", elf, obj, roster_obj, exprate_obj, os.path.join(ROOT, "src", "unbound.ld")])
    code_bin = os.path.join(BUILD, "character_mode.bin")
    run(["arm-none-eabi-objcopy", "-O", "binary", "--only-section=.text",
         "--only-section=.rodata", elf, code_bin])
    with open(code_bin, "rb") as f:
        code = f.read()

    # symbol addresses out of the linked ELF
    nm = subprocess.run(["arm-none-eabi-nm", elf], check=True,
                        capture_output=True, text=True).stdout
    syms = {}
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    catch_hook = syms["CharacterMode_CatchFlagGet"]
    gmtp_hook = syms["CharacterMode_GiveMonToPlayer"]
    sgm_hook = syms["CharacterMode_ScriptGiveMon"]
    wild_hook = syms["CharacterMode_CreateWildMon"]
    assert roots_manifest["characters"] == n_chars, (
        "roster_roots.bin was emitted for %d characters, this build has %d -- re-run "
        "emit_roster_roots.py" % (roots_manifest["characters"], n_chars))
    roster_cb = syms["CM_StartMenuRosterCallback"] | 1
    roster_text = syms["gCMRosterMenuText"]
    exprate_min = syms["CM_ExpRateMin"]
    print(f"CM_StartMenuRosterCallback   @ {roster_cb:#010x}; label @ {roster_text:#010x}")
    print(f"CharacterMode_CatchFlagGet   @ {catch_hook:#010x}")
    print(f"CharacterMode_GiveMonToPlayer@ {gmtp_hook:#010x}")
    print(f"CharacterMode_ScriptGiveMon  @ {sgm_hook:#010x}")
    print(f"CharacterMode_CreateWildMon  @ {wild_hook:#010x}")

    # opt-in prompt script block, appended after the code
    off_optin = (off_code + len(code) + 3) & ~3
    show_mugshot = syms["CharacterMode_ShowMugshot"] | 1
    hide_mugshot = syms["CharacterMode_HideMugshot"] | 1
    check_selectable = syms["CharacterMode_CheckSelectableNative"] | 1
    # The party sweep already exists for trades/storage; the opt-in block calls
    # it once at activation too. On the intro path the party is empty and it is
    # a no-op -- it earns its place on settings-NPC / New-Game-Plus re-entry,
    # where the mode can be switched on with a party already in hand.
    sweep_party = syms["CharacterMode_SweepPartyToPC"] | 1
    print(f"CharacterMode_ShowMugshot    @ {show_mugshot:#010x}")
    print(f"CharacterMode_HideMugshot    @ {hide_mugshot:#010x}")
    print(f"CharacterMode_CheckSelectable@ {check_selectable:#010x}")
    optin_blob, optin_splice = optin_script.build(addr(off_optin), n_chars,
                                                  show_mugshot, hide_mugshot,
                                                  check_selectable,
                                                 sweep_party)
    print(f"opt-in script block          @ {addr(off_optin):#010x} ({len(optin_blob)} bytes)")

    total_len = off_optin + len(optin_blob)
    assert total_len <= INJECT_BLOCK_LEN, "injection block overflow"

    # 7a. preconditions BEFORE writing anything
    span = rom[INJECT_FILE_OFF:INJECT_FILE_OFF + total_len]
    assert all(b == 0xFF for b in span), "injection target not 0xFF-free!"
    assert rom[CATCH_BL_FILE_OFF:CATCH_BL_FILE_OFF + 4] == CATCH_BL_ORIG, \
        "catch-hook site bytes changed — wrong ROM?"
    assert rom[GMTP_FILE_OFF:GMTP_FILE_OFF + 8] == GMTP_ORIG, \
        "GiveMonToPlayer entry bytes changed — wrong ROM?"
    assert rom[optin_script.SPLICE_FILE_OFF:
               optin_script.SPLICE_FILE_OFF + len(optin_script.SPLICE_ORIG)] \
        == optin_script.SPLICE_ORIG, \
        "opt-in splice site bytes changed — wrong ROM?"
    assert rom[SPECIAL_1B6_FILE_OFF:SPECIAL_1B6_FILE_OFF + 4] == SPECIAL_1B6_ORIG, \
        "gSpecials[0x1B6] bytes changed — wrong ROM?"
    assert rom[GIVEMON_BL_FILE_OFF:GIVEMON_BL_FILE_OFF + 4] == GIVEMON_BL_ORIG, \
        "givemon-handler bl site bytes changed — wrong ROM?"
    assert all(b == 0xFF for b in
               rom[GIVEMON_VENEER_FILE_OFF:GIVEMON_VENEER_FILE_OFF + 8]), \
        "givemon veneer target not 0xFF-free!"
    assert rom[trade_hook.SPECIAL_SWEEP_FILE_OFF:
               trade_hook.SPECIAL_SWEEP_FILE_OFF + 4] == trade_hook.SPECIAL_SWEEP_ORIG, \
        "gSpecials[0x1AF] bytes changed — wrong ROM?"
    for label, off in trade_hook.SUB_SITES.items():
        assert rom[off:off + len(trade_hook.SUB_TAIL_ORIG)] == trade_hook.SUB_TAIL_ORIG, \
            f"trade junction bytes changed at {label} — wrong ROM?"
    assert rom[trade_hook.INLINE_SITE_OFF:
               trade_hook.INLINE_SITE_OFF + len(trade_hook.INLINE_ORIG)] == trade_hook.INLINE_ORIG, \
        "inline trade junction bytes changed — wrong ROM?"
    assert rom[egg_hook.SPLICE_FILE_OFF:
               egg_hook.SPLICE_FILE_OFF + len(egg_hook.SPLICE_ORIG)] == egg_hook.SPLICE_ORIG, \
        "egg-hatch script bytes changed — wrong ROM?"
    # PC-exit sweep (../game_plans/rowe_parity.md §13.24/§13.26c). Four sites,
    # two shapes; each is pinned by its own bytes AND by an independent anchor
    # (the msgbox pointer above it, or -- for the one site that is jumped to
    # rather than fallen into -- the menu's own goto_if operand).
    for _pr, _pf, _po, (_aoff, _aval), _plabel in pc_hook.SITES:
        assert rom[_pf:_pf + len(_po)] == _po, \
            f"PC script bytes changed at {_pr:#x} ({_plabel}) — wrong ROM?"
        _got = struct.unpack_from("<I", rom, _aoff)[0]
        assert _got == _aval, \
            f"PC script @{_pr:#x} anchor reads {_got:#x}, expected {_aval:#x} — it has moved"
    for label, (off, orig) in WILD_CALL_SITES.items():
        assert rom[off:off + 4] == orig, \
            f"wild-encounter call site bytes changed at {label} — wrong ROM?"
    assert rom[START_RECORD6_OFF:START_RECORD6_OFF + 16] == START_RECORD6_ORIG, \
        "START record 6 (Costume Box) changed — wrong ROM?"
    assert rom[START_ICON_SHEET_OFF:START_ICON_SHEET_OFF + 8] == START_ICON_SHEET_ORIG, \
        "START icon sheet struct changed — wrong ROM?"
    assert all(b == 0xFF for b in rom[START_ICON_FILE_OFF:START_ICON_FILE_END]), \
        "START icon sheet target not 0xFF-free!"
    assert rom[START_CASE6_OFF] == START_CASE6_ORIG, \
        "START builder case-6 byte changed — wrong ROM?"
    assert bytes(rom[EXPRATE_BL_OFF:EXPRATE_BL_OFF + 4]) == thumb_bl(ROM_BASE + EXPRATE_BL_OFF, MATH_MIN), \
        "atk23_getexp's BL MathMin is not at %#x -- re-derive" % (ROM_BASE + EXPRATE_BL_OFF)

    # 5. splice data + code
    rom[INJECT_FILE_OFF + off_characters:INJECT_FILE_OFF + off_characters + len(characters)] = characters
    rom[INJECT_FILE_OFF + off_rosters:INJECT_FILE_OFF + off_rosters + len(rosters)] = rosters
    rom[INJECT_FILE_OFF + off_names:INJECT_FILE_OFF + off_names + len(names)] = names
    rom[INJECT_FILE_OFF + off_nameptrs:INJECT_FILE_OFF + off_nameptrs + len(nameptrs)] = nameptrs
    rom[INJECT_FILE_OFF + off_count:INJECT_FILE_OFF + off_count + 2] = struct.pack("<H", n_chars)
    rom[INJECT_FILE_OFF + off_wild_meta:INJECT_FILE_OFF + off_wild_meta + len(wild_meta)] = wild_meta
    rom[INJECT_FILE_OFF + off_roster_roots:INJECT_FILE_OFF + off_roster_roots + len(roster_roots)] = roster_roots
    rom[INJECT_FILE_OFF + off_mart_ptrs:INJECT_FILE_OFF + off_mart_ptrs + len(mart_blob)] = mart_blob
    # START record 6 -> Extras (callback, label, icon), case 6 -> append
    struct.pack_into("<IIHB", rom, START_RECORD6_OFF, roster_cb, roster_text,
                     ROSTER_ICON_GFX, ROSTER_ICON_FRAME)
    icon_sheet = roster_icon_sheet(rom)
    rom[START_ICON_FILE_OFF:START_ICON_FILE_OFF + len(icon_sheet)] = icon_sheet
    struct.pack_into("<IH", rom, START_ICON_SHEET_OFF, ROM_BASE + START_ICON_FILE_OFF,
                     (START_ICON_FRAMES + 1) * 0x200)
    rom[START_CASE6_OFF] = START_CASE6_APPEND
    print(f"roster display: START record 6 -> Extras (cb {roster_cb:#010x}), case 6 -> append; "
          f"roots {len(roster_roots)} B @ {addr(off_roster_roots):#010x}")
    rom[EXPRATE_BL_OFF:EXPRATE_BL_OFF + 4] = thumb_bl(ROM_BASE + EXPRATE_BL_OFF, exprate_min & ~1)
    print(f"EXP rate: atk23_getexp BL MathMin @ {ROM_BASE + EXPRATE_BL_OFF:#x} -> CM_ExpRateMin {exprate_min:#010x}"
          + (" (CM_NO_EXPRATE control: the rate is ignored)" if os.environ.get("CM_NO_EXPRATE") == "1" else ""))
    rom[INJECT_FILE_OFF + off_code:INJECT_FILE_OFF + off_code + len(code)] = code
    rom[INJECT_FILE_OFF + off_optin:INJECT_FILE_OFF + off_optin + len(optin_blob)] = optin_blob

    # 5b. character sprites (separate free run)
    spr_b = os.path.join(CM_DIR, "cm_sprite_blobs.bin")
    spr_o = os.path.join(CM_DIR, "cm_sprite_offsets.bin")
    if os.path.isfile(spr_b) and os.path.isfile(spr_o):
        with open(spr_b, "rb") as f: sblobs = f.read()
        with open(spr_o, "rb") as f: soffs = f.read()
        assert len(soffs) == n_chars * 8, (len(soffs), n_chars)
        blobs_addr = ROM_BASE + CM_SPRITE_BLOBS_FILE_OFF
        sptrs = bytearray()
        wired = 0
        for i in range(n_chars):
            g, pl = struct.unpack_from("<II", soffs, i * 8)
            if g == 0xFFFFFFFF:
                sptrs += struct.pack("<II", 0, 0)
            else:
                sptrs += struct.pack("<II", blobs_addr + g, blobs_addr + pl)
                wired += 1
        for off, data, what in ((CM_SPRITE_BLOBS_FILE_OFF, sblobs, "sprite blobs"),
                                (CM_SPRITE_PTRS_FILE_OFF, bytes(sptrs), "sprite pointers")):
            assert all(b == 0xFF for b in rom[off:off + len(data)]), \
                f"{what}: target not 0xFF @ {off:#x}"
            rom[off:off + len(data)] = data
        print(f"character sprites: {wired}/{n_chars} wired, {len(sblobs):,} B "
              f"@ {blobs_addr:#x}, table @ {ROM_BASE + CM_SPRITE_PTRS_FILE_OFF:#x}")

    # 6a. bl retarget (thumb bit must NOT be in a bl target address)
    # --- encounter marker: strings + the pool-word hook ---
    with open(os.path.join(CM_DIR, "marker_strings.bin"), "rb") as _f:
        marker_blob = _f.read()
    # + 1: the shared off-roster line (QoL B9, 2026-11-08) is record n_chars.
    assert len(marker_blob) == (n_chars + 1) * CM_MARKER_STRIDE, (
        f"marker_strings.bin is {len(marker_blob)} B, expected "
        f"{(n_chars + 1) * CM_MARKER_STRIDE} for {n_chars} characters + 1 "
        f"-- re-run emit_marker_strings.py")
    assert all(b == 0xFF for b in
               rom[CM_MARKER_FILE_OFF:CM_MARKER_FILE_OFF + len(marker_blob)]), \
        "marker string region is not 0xFF-free"
    rom[CM_MARKER_FILE_OFF:CM_MARKER_FILE_OFF + len(marker_blob)] = marker_blob
    marker_hook = syms["CharacterMode_BattleStringHook"]
    _cur = struct.unpack_from("<I", rom, CM_MARKER_POOL_FILE_OFF)[0]
    assert _cur == CM_MARKER_ORIG_TARGET, (
        f"marker pool word {_cur:#010x} != {CM_MARKER_ORIG_TARGET:#010x} "
        "-- wrong ROM or already patched")
    struct.pack_into("<I", rom, CM_MARKER_POOL_FILE_OFF, marker_hook | 1)
    print(f"encounter marker: {len(marker_blob):,} B @ "
          f"{ROM_BASE + CM_MARKER_FILE_OFF:#x}, pool word @ "
          f"{ROM_BASE + CM_MARKER_POOL_FILE_OFF:#x} -> {marker_hook | 1:#010x}")

    bl = thumb_bl(ROM_BASE + CATCH_BL_FILE_OFF, catch_hook & ~1)
    rom[CATCH_BL_FILE_OFF:CATCH_BL_FILE_OFF + 4] = bl
    print(f"catch hook: bl @{ROM_BASE + CATCH_BL_FILE_OFF:#x} -> {catch_hook & ~1:#x}  bytes={bl.hex()}")

    sure_stub = syms["CharacterMode_CatchOddsStub"]
    _cur = bytes(rom[CATCH_ODDS_FILE_OFF:CATCH_ODDS_FILE_OFF + 4])
    assert _cur == CATCH_ODDS_ORIG, f"handleballthrow odds compare: {_cur.hex()}"
    bl = thumb_bl(ROM_BASE + CATCH_ODDS_FILE_OFF, sure_stub & ~1)
    rom[CATCH_ODDS_FILE_OFF:CATCH_ODDS_FILE_OFF + 4] = bl
    print(f"100% roster catch: bl @{ROM_BASE + CATCH_ODDS_FILE_OFF:#x} -> {sure_stub & ~1:#x}")

    # 6a'. starter grant: bl -> near veneer -> far wrapper
    veneer = struct.pack("<HHI", 0x4B00, 0x4718, sgm_hook | 1)  # ldr r3,[pc,#0]; bx r3
    rom[GIVEMON_VENEER_FILE_OFF:GIVEMON_VENEER_FILE_OFF + 8] = veneer
    bl2 = thumb_bl(ROM_BASE + GIVEMON_BL_FILE_OFF, ROM_BASE + GIVEMON_VENEER_FILE_OFF)
    rom[GIVEMON_BL_FILE_OFF:GIVEMON_BL_FILE_OFF + 4] = bl2
    print(f"starter hook: bl @{ROM_BASE + GIVEMON_BL_FILE_OFF:#x} -> veneer "
          f"@{ROM_BASE + GIVEMON_VENEER_FILE_OFF:#x} -> {sgm_hook | 1:#010x}  "
          f"bl={bl2.hex()} veneer={veneer.hex()}")

    # 6a''. PC second guard (src/character_mode.c CM_PSSLastMonGuard;
    # rowe_parity.md §13.53). Byte-identical to Radical Red's engine here.
    # Trampoline over CheckHeap -- a debug routine vanilla FireRed defines and
    # never calls; verify_artifacts [G] re-checks no BL callers / no pointer.
    # ⚠️ NOT a "0xFF run": in the Emerald ports those were sprite pixels.
    guard_hook = syms["CM_PSSLastMonGuard"] | 1
    _t = PSS_GUARD_TRAMPOLINE_FILE_OFF
    assert bytes(rom[_t:_t + 8]) == bytes.fromhex("30b508480468051c"), (
        "CheckHeap is not at %#x -- re-derive" % (ROM_BASE + _t))
    rom[_t:_t + 8] = struct.pack("<HHI", 0x4B00, 0x4718, guard_hook)
    for _site in PSS_GUARD_BL_FILE_OFFS + (PSS_CANSHIFT_BL_FILE_OFF,):
        _cur = bytes(rom[_site:_site + 4])
        _exp = thumb_bl(ROM_BASE + _site, PSS_COUNT_ALIVE_EXCEPT)
        assert _cur == _exp, f"PC guard site {_site:#x}: {_cur.hex()} != {_exp.hex()}"
        rom[_site:_site + 4] = thumb_bl(ROM_BASE + _site, ROM_BASE + _t)
    _c = PSS_CANSHIFT_TAIL_FILE_OFF
    assert bytes(rom[_c:_c + 4]) == bytes.fromhex("00060028"), f"CanShiftMon tail {rom[_c:_c+4].hex()}"
    rom[_c:_c + 4] = struct.pack("<HH", 0xE01E, 0x46C0)
    print(f"PC second guard: IsRemovingLastPartyMon + CanShiftMon -> {guard_hook:#010x} "
          f"via {ROM_BASE + _t:#x} (CheckHeap)")

    # 6a-link. Link-trade sweep (src/character_mode.c
    # CharacterMode_LinkTradeSweepThenExpand): CheckHeap+8 trampoline, one BL.
    link_hook = syms["CharacterMode_LinkTradeSweepThenExpand"] | 1
    _l = LINK_TRADE_TRAMPOLINE_FILE_OFF
    assert bytes(rom[_l:_l + 8]) == LINK_TRADE_DEAD_BYTES, (
        "CheckHeap+8 is not the dead routine's bytes -- re-derive")
    rom[_l:_l + 8] = struct.pack("<HHI", 0x4B00, 0x4718, link_hook)
    _s = LINK_TRADE_BL_FILE_OFF
    _cur, _exp = bytes(rom[_s:_s + 4]), thumb_bl(ROM_BASE + _s, STRING_EXPAND_PLACEHOLDERS)
    assert _cur == _exp, f"link-trade site {_s:#x}: {_cur.hex()} != {_exp.hex()}"
    rom[_s:_s + 4] = thumb_bl(ROM_BASE + _s, ROM_BASE + _l)
    print(f"link-trade sweep: CB2_SaveAndEndTrade's expand BL -> {link_hook:#010x} "
          f"via {ROM_BASE + _l:#x} (CheckHeap+8)")

    # 6a-field. Field moves (src/character_mode.c
    # CharacterMode_FieldMoveCanLearn): any party mon can use an HM in the bag
    # while the mode is on. The three bls to CanMonLearnTMTutor that decide
    # field-move use; the fourth party-menu caller (Dig) and the TM-teaching
    # caller (0x089C6D58) stay. Each site's current bytes are asserted first.
    field_hook = syms["CharacterMode_FieldMoveCanLearn"]
    for _site, _what in FIELD_MOVE_BL_SITES:
        _cur = bytes(rom[_site:_site + 4])
        _exp = thumb_bl(ROM_BASE + _site, CAN_MON_LEARN_TM_TUTOR)
        assert _cur == _exp, f"field-move site {_what} {_site:#x}: {_cur.hex()} != {_exp.hex()}"
        rom[_site:_site + 4] = thumb_bl(ROM_BASE + _site, field_hook & ~1)
    print(f"field moves: {len(FIELD_MOVE_BL_SITES)} bls to CanMonLearnTMTutor -> "
          f"{field_hook | 1:#010x}")

    # 6a-mart. Mart evolution items: ScrCmd_pokemart's BL CreatePokemartMenu -> CheckHeap+16 trampoline
    # (ldr r3,[pc,#0]; bx r3; .word hook|1) -> CharacterMode_CreatePokemartMenu. Off in the CM_NO_MART control.
    _ms, _mt = MART_SITE_FILE_OFF, MART_TRAMPOLINE_FILE_OFF
    assert bytes(rom[_ms:_ms + 4]) == thumb_bl(ROM_BASE + _ms, CREATE_POKEMART_MENU), \
        "ScrCmd_pokemart's BL CreatePokemartMenu is not at %#x -- re-derive" % (ROM_BASE + _ms)
    assert bytes(rom[_mt:_mt + 8]) == MART_TRAMPOLINE_ORIG and _mt % 4 == 0, \
        "CheckHeap+16 is not the dead routine's bytes -- re-derive"
    if not no_mart:
        rom[_mt:_mt + 8] = struct.pack("<HHI", 0x4B00, 0x4718, syms["CharacterMode_CreatePokemartMenu"] | 1)
        rom[_ms:_ms + 4] = thumb_bl(ROM_BASE + _ms, ROM_BASE + _mt)
        print(f"mart evolution items: ScrCmd_pokemart BL -> {ROM_BASE + _mt:#x} (CheckHeap+16) -> "
              f"{syms['CharacterMode_CreatePokemartMenu'] | 1:#010x}")

    # 6a-kit. QoL C11/C16 starter kit: NewGameInitData's last BL -> CheckHeap+24 -> CharacterMode_NewGameKit
    _ks, _kt = KIT_SITE_FILE_OFF, KIT_TRAMPOLINE_FILE_OFF
    assert bytes(rom[_ks:_ks + 4]) == thumb_bl(ROM_BASE + _ks, RESET_TRAINER_TOWER), \
        "NewGameInitData's BL ResetTrainerTowerResults is not at %#x -- re-derive" % (ROM_BASE + _ks)
    assert bytes(rom[_kt:_kt + 8]) == KIT_TRAMPOLINE_ORIG and _kt % 4 == 0, \
        "CheckHeap+24 is not the dead routine's bytes -- re-derive"
    if os.environ.get("CM_NO_STARTKIT") != "1":
        rom[_kt:_kt + 8] = struct.pack("<HHI", 0x4B00, 0x4718, syms["CharacterMode_NewGameKit"] | 1)
        rom[_ks:_ks + 4] = thumb_bl(ROM_BASE + _ks, ROM_BASE + _kt)
        print(f"starter kit: NewGameInitData BL -> {ROM_BASE + _kt:#x} (CheckHeap+24) -> "
              f"{syms['CharacterMode_NewGameKit'] | 1:#010x}")

    # 6b. entry trampoline: ldr r1,[pc,#0]; bx r1; .word hook|1
    tramp = struct.pack("<HHI", 0x4900, 0x4708, gmtp_hook | 1)
    rom[GMTP_FILE_OFF:GMTP_FILE_OFF + 8] = tramp
    print(f"gift hook: trampoline @{ROM_BASE + GMTP_FILE_OFF:#x} -> {gmtp_hook | 1:#x}  bytes={tramp.hex()}")

    # 6b'. overworld sprite: GetCustomGraphicsIdByState entry trampoline
    # (ldr r3,[pc,#0]; bx r3; .word hook|1). The original's first instruction
    # is `movs r3, r0`, so r3 is free; r0 (the state) reaches the hook intact.
    avatar_hook = syms["CharacterMode_CustomAvatarGfx"] | 1
    assert bytes(rom[AVATAR_FN_FILE_OFF:AVATAR_FN_FILE_OFF + 8]) == unbound_ow_player.AVATAR_FN_ORIG, \
        "GetCustomGraphicsIdByState entry bytes changed -- wrong ROM?"
    assert AVATAR_FN_FILE_OFF % 4 == 0      # the ldr reads the word at +4
    rom[AVATAR_FN_FILE_OFF:AVATAR_FN_FILE_OFF + 8] = struct.pack("<HHI", 0x4B00, 0x4718, avatar_hook)
    print(f"overworld hook: trampoline @{ROM_BASE + AVATAR_FN_FILE_OFF:#x} -> {avatar_hook:#010x}")

    # 6c. opt-in prompt splice (call <block>; nop nop nop)
    rom[optin_script.SPLICE_FILE_OFF:
        optin_script.SPLICE_FILE_OFF + len(optin_splice)] = optin_splice
    print(f"opt-in splice @{ROM_BASE + optin_script.SPLICE_FILE_OFF:#x}  bytes={optin_splice.hex()}")

    # 6c'. test-harness debug scripts, baked into ROM so live tests never
    # stage bytecode in volatile EWRAM. Two wild-battle setups: enable
    # Character Mode as Red, grant Pikachu L30 + 10 Master Balls, force a
    # wild battle vs Mewtwo (block case) / Charizard (catch case).
    def battle_debug_script(species):
        s = bytearray()
        for v in range(0x8000, 0x8008):
            s += bytes([0x16]) + struct.pack("<HH", v, 0)
        s += bytes([0x29]) + struct.pack("<H", 0x18F8)
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, 1)
        s += bytes([0x44]) + struct.pack("<HH", 1, 10)
        s += bytes([0x79]) + struct.pack("<HBH", 25, 30, 0) + b"\x00" * 9
        s += bytes([0xB6]) + struct.pack("<HBH", species, 30, 0)
        s += bytes([0xB7, 0x27, 0x02])
        return bytes(s)

    # starter-grant live test: enable Character Mode as Red on an empty
    # party, then run the exact shape of Unbound's own starter scripts
    # (givemon Larvitar). The wrapper must deliver Pikachu (Red roster[0]).
    # A second Larvitar give must pass through untouched and get PC-routed
    # by the gift rule (party stays at 1).
    def starter_debug_script():
        s = bytearray()
        for v in range(0x8000, 0x8008):
            s += bytes([0x16]) + struct.pack("<HH", v, 0)
        s += bytes([0x29]) + struct.pack("<H", 0x18F8)          # setflag CM
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, 1)      # Red
        s += bytes([0x79]) + struct.pack("<HBH", 246, 5, 0) + b"\x00" * 9   # Larvitar -> Pikachu
        s += bytes([0x79]) + struct.pack("<HBH", 246, 5, 0) + b"\x00" * 9   # Larvitar -> PC
        s += bytes([0x02])
        return bytes(s)

    # in-game trade sweep live test: party is set up with Character Mode OFF
    # (Pikachu + Lickitung — no starter substitution, no gift PC-routing),
    # then mode is enabled for char_id and trade 2 (The Top the Hitmontop
    # for Lickitung) is executed through the real patched shared junction.
    #
    # The two characters are DERIVED from the roster blob, not hardcoded. They
    # used to be Red (1, off-roster) and Bruno (6, on-roster); the 2026-07-25
    # roster audit put the Tyrogue line on Red, so Hitmontop became on-roster for
    # BOTH and the test silently stopped discriminating anything. Pikachu must
    # also be on-roster for each, because the script grants one to set the party
    # up -- otherwise the shim PC-routes it and the fixture collapses.
    def trade_debug_script(char_id):
        s = bytearray()
        s += bytes([0x2A]) + struct.pack("<H", 0x18F8)               # clearflag CM
        for v in range(0x8000, 0x8008):
            s += bytes([0x16]) + struct.pack("<HH", v, 0)
        s += bytes([0x79]) + struct.pack("<HBH", 25, 20, 0) + b"\x00" * 9   # Pikachu
        s += bytes([0x79]) + struct.pack("<HBH", 108, 20, 0) + b"\x00" * 9  # Lickitung
        s += bytes([0x29]) + struct.pack("<H", 0x18F8)               # setflag CM
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, char_id)
        s += bytes([0x16]) + struct.pack("<HH", 0x8008, 2)           # trade index 2
        s += bytes([0x16]) + struct.pack("<HH", 0x800A, 1)           # party slot 1
        s += bytes([0x04]) + struct.pack("<I", 0x09E9459C)           # patched junction
        s += bytes([0x02])
        return bytes(s)

    off_dbg_block = (off_optin + len(optin_blob) + 3) & ~3
    # The blocked-catch case needs a species genuinely OFF character 1's roster.
    # It was Mewtwo (150) until the 2026-07-25 audit, whose wave 5 explicitly kept
    # Mewtwo for Red (Pokemon Origins). Derived from the roster blob so it cannot
    # go stale again; Sandshrew's whole family is absent from Red's roster.
    blocked_species = None
    for cand in (27, 63, 74, 95, 109, 88, 100, 104, 108, 106):
        if cand not in _expanded(manifest["characters"][0]):
            blocked_species = cand
            break
    assert blocked_species, "no off-roster species left for the catch-block test"
    print(f"battle-catch blocked species (derived): {blocked_species}")
    dbg_block = battle_debug_script(blocked_species)
    off_dbg_catch = off_dbg_block + len(dbg_block)
    dbg_catch = battle_debug_script(6)
    off_dbg_starter = off_dbg_catch + len(dbg_catch)
    dbg_starter = starter_debug_script()
    off_trade_tails = off_dbg_starter + len(dbg_starter)
    trade_blob, trade_patches = trade_hook.build(addr(off_trade_tails))
    TRADE_SPECIES, SETUP_SPECIES = 237, 25     # Hitmontop traded in, Pikachu granted

    def _pick(wants_trade_species):
        for i, rec in enumerate(manifest["characters"]):
            ids = _expanded(rec)
            if SETUP_SPECIES not in ids:
                continue
            if (TRADE_SPECIES in ids) == wants_trade_species:
                return i + 1, rec["character"]
        raise SystemExit("no character can serve as the trade fixture "
                         "(wants_trade_species=%r) -- re-pick by hand"
                         % wants_trade_species)

    swept_id, swept_name = _pick(False)   # Hitmontop off-roster -> swept to PC
    stays_id, stays_name = _pick(True)    # Hitmontop on-roster  -> stays in party
    print(f"trade fixtures (derived): swept={swept_name} (id {swept_id}), "
          f"stays={stays_name} (id {stays_id})")
    # PC-exit sweep live test (../game_plans/rowe_parity.md §13.33 item 1).
    # Same fixture shape as the trade test, and deliberately the SAME derived
    # character pair and species: with Character Mode OFF, grant Pikachu (the
    # keeper -- on-roster for both, so the gate leaves it in the party) and
    # Hitmontop (the mon under test); THEN enable the mode for char_id and fall
    # into the real, shipped PC access script. Everything from that goto onward
    # is the shipped hook: the overlay, the replayed special 0x3C + waitstate
    # that opens the storage system and waits for it to close, and the sweep.
    #
    # ⚠️ The keeper is not decoration. CharacterMode_SweepPartyToPC never empties
    # the party, so with Hitmontop alone it would be kept for EVERY character and
    # the swept/stays runs would be identical -- green, discriminating nothing.
    #
    # ⚠️ And the mode must be OFF for the two givemons: an off-roster gift is
    # PC-routed on the way in by the gift gate, so with the mode already on,
    # Hitmontop would never reach the party and there would be nothing to sweep.
    def pc_debug_script(char_id):
        s = bytearray()
        s += bytes([0x2A]) + struct.pack("<H", 0x18F8)               # clearflag CM
        for v in range(0x8000, 0x8008):
            s += bytes([0x16]) + struct.pack("<HH", v, 0)
        s += bytes([0x79]) + struct.pack("<HBH", 25, 20, 0) + b"\x00" * 9   # Pikachu
        s += bytes([0x79]) + struct.pack("<HBH", 237, 20, 0) + b"\x00" * 9  # Hitmontop
        s += bytes([0x29]) + struct.pack("<H", 0x18F8)               # setflag CM
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, char_id)
        s += bytes([0x05]) + struct.pack("<I", pc_hook.SPLICE_ROM_ADDR)
        s += bytes([0x02])                                           # unreachable
        return bytes(s)

    off_dbg_trade_swept = off_trade_tails + len(trade_blob)
    dbg_trade_swept = trade_debug_script(swept_id)
    off_dbg_trade_stays = off_dbg_trade_swept + len(dbg_trade_swept)
    dbg_trade_stays = trade_debug_script(stays_id)
    off_dbg_pc_swept = off_dbg_trade_stays + len(dbg_trade_stays)
    dbg_pc_swept = pc_debug_script(swept_id)
    off_dbg_pc_stays = off_dbg_pc_swept + len(dbg_pc_swept)
    dbg_pc_stays = pc_debug_script(stays_id)

    # Threshold-gate live test. The number screen (sp0B3) is a naming screen in
    # number mode and is hostile to automation -- it drops and reorders
    # synthetic presses, so driving it to a two-digit id is unreliable. Instead
    # these preset VAR_RESULT and `goto` straight into the REAL gate bytes in
    # the REAL opt-in block, so the shipped callnative, compare and branch all
    # execute; only the player's typing is replaced.
    gate_off = optin_script.label_offsets()["GATE"]
    gate_addr = addr(off_optin) + gate_off

    def gate_debug_script(char_id):
        s = bytearray()
        s += bytes([0x16]) + struct.pack("<HH", 0x800D, char_id)  # setvar VAR_RESULT
        s += bytes([0x05]) + struct.pack("<I", gate_addr)         # goto the gate
        return bytes(s)

    hidden_ids = [i + 1 for i, c in enumerate(manifest["characters"]) if c.get("hidden")]
    shown_ids = [i + 1 for i, c in enumerate(manifest["characters"]) if not c.get("hidden")]
    gate_hidden_id = hidden_ids[0] if hidden_ids else 0
    gate_shown_id = shown_ids[0]
    off_dbg_gate_hidden = off_dbg_pc_stays + len(dbg_pc_stays)
    dbg_gate_hidden = gate_debug_script(gate_hidden_id)
    off_dbg_gate_shown = off_dbg_gate_hidden + len(dbg_gate_hidden)
    dbg_gate_shown = gate_debug_script(gate_shown_id)
    print(f"gate fixtures (derived): hidden id {gate_hidden_id}, shown id "
          f"{gate_shown_id}; gate @ {gate_addr:#010x} (block+{gate_off})")

    off_egg_tail = off_dbg_gate_shown + len(dbg_gate_shown)
    egg_blob, egg_patches = egg_hook.build(addr(off_egg_tail))

    # PC-exit sweep: four replayed tails, 0x20 apart, one per PC access script.
    # They are NOT all the same length -- the two high-ROM scripts replay
    # `special; waitstate; releaseall` where the low-ROM pair replays
    # `special; waitstate; setvar` -- so each tail's rejoin is derived from its
    # own site rather than shared. tools/character_mode/pc_hook.py has the RE.
    off_pc_tails = off_egg_tail + len(egg_blob)
    pc_blob, pc_patches, pc_addrs = pc_hook.build(addr(off_pc_tails))

    # Field-move live test (run_field_move_test.sh): set the mode, then
    # callnative the probe. ON plays as Brandon (no Surf, Waterfall or Dive
    # learner on his roster: the case that started this); OFF is the control.
    field_probe = syms["CharacterMode_FieldMoveProbe"] | 1
    field_char = next(i + 1 for i, c in enumerate(manifest["characters"])
                      if c["character"] == "Brandon")

    def field_debug_script(on):
        s = bytearray()
        s += bytes([0x29 if on else 0x2A]) + struct.pack("<H", 0x18F8)  # set/clearflag CM
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, field_char if on else 0)
        s += bytes([0x23]) + struct.pack("<I", field_probe)            # callnative
        s += bytes([0x02])                                             # end
        return bytes(s)

    off_dbg_field_on = off_pc_tails + len(pc_blob)
    dbg_field_on = field_debug_script(True)
    off_dbg_field_off = off_dbg_field_on + len(dbg_field_on)
    dbg_field_off = field_debug_script(False)

    # Lava Surf: the shipped tail, then its live-test scripts. Each test script
    # sets the mode, picks the fixture in 0x8005 (bit0 HM03, bit1 Charmander),
    # callasms the setup and jumps into the REAL magma script.
    off_lava_tail = off_dbg_field_off + len(dbg_field_off)
    lava_blob = lava_tail(addr(off_lava_tail), syms["CharacterMode_LavaSurfSlot"])
    lava_setup = syms["CharacterMode_LavaSurfSetup"] | 1

    def lava_debug_script(on, mode):
        s = bytearray()
        s += bytes([0x29 if on else 0x2A]) + struct.pack("<H", 0x18F8)
        s += bytes([0x16]) + struct.pack("<HH", 0x51FC, field_char if on else 0)
        s += bytes([0x16]) + struct.pack("<HH", 0x8005, mode)
        s += bytes([0x23]) + struct.pack("<I", lava_setup)
        s += bytes([0x05]) + struct.pack("<I", LAVA_SCRIPT_ROM_ADDR)
        return bytes(s)

    lava_cases = {"on_hm": (True, 1), "on_nohm": (True, 0), "off_hm": (False, 1),
                  "off_fire": (False, 2), "on_fire_nohm": (True, 2)}
    lava_dbg = {}
    _o = off_lava_tail + len(lava_blob)
    for _k, (_on, _mode) in lava_cases.items():
        _b = lava_debug_script(_on, _mode)
        lava_dbg[_k] = (_o, _b)
        _o += len(_b)

    total_len = _o
    assert total_len <= INJECT_BLOCK_LEN, "injection block overflow (debug scripts)"
    span2 = rom[INJECT_FILE_OFF + off_dbg_block:INJECT_FILE_OFF + total_len]
    assert all(b == 0xFF for b in span2), "debug-script target not 0xFF-free!"
    rom[INJECT_FILE_OFF + off_dbg_block:INJECT_FILE_OFF + off_dbg_block + len(dbg_block)] = dbg_block
    rom[INJECT_FILE_OFF + off_dbg_catch:INJECT_FILE_OFF + off_dbg_catch + len(dbg_catch)] = dbg_catch
    rom[INJECT_FILE_OFF + off_dbg_starter:INJECT_FILE_OFF + off_dbg_starter + len(dbg_starter)] = dbg_starter
    rom[INJECT_FILE_OFF + off_trade_tails:INJECT_FILE_OFF + off_trade_tails + len(trade_blob)] = trade_blob
    rom[INJECT_FILE_OFF + off_dbg_trade_swept:INJECT_FILE_OFF + off_dbg_trade_swept + len(dbg_trade_swept)] = dbg_trade_swept
    rom[INJECT_FILE_OFF + off_dbg_trade_stays:INJECT_FILE_OFF + off_dbg_trade_stays + len(dbg_trade_stays)] = dbg_trade_stays
    rom[INJECT_FILE_OFF + off_dbg_pc_swept:INJECT_FILE_OFF + off_dbg_pc_swept + len(dbg_pc_swept)] = dbg_pc_swept
    rom[INJECT_FILE_OFF + off_dbg_pc_stays:INJECT_FILE_OFF + off_dbg_pc_stays + len(dbg_pc_stays)] = dbg_pc_stays
    rom[INJECT_FILE_OFF + off_dbg_gate_hidden:INJECT_FILE_OFF + off_dbg_gate_hidden + len(dbg_gate_hidden)] = dbg_gate_hidden
    rom[INJECT_FILE_OFF + off_dbg_gate_shown:INJECT_FILE_OFF + off_dbg_gate_shown + len(dbg_gate_shown)] = dbg_gate_shown
    rom[INJECT_FILE_OFF + off_egg_tail:INJECT_FILE_OFF + off_egg_tail + len(egg_blob)] = egg_blob
    rom[INJECT_FILE_OFF + off_pc_tails:INJECT_FILE_OFF + off_pc_tails + len(pc_blob)] = pc_blob
    rom[INJECT_FILE_OFF + off_dbg_field_on:INJECT_FILE_OFF + off_dbg_field_on + len(dbg_field_on)] = dbg_field_on
    rom[INJECT_FILE_OFF + off_dbg_field_off:INJECT_FILE_OFF + off_dbg_field_off + len(dbg_field_off)] = dbg_field_off
    rom[INJECT_FILE_OFF + off_lava_tail:INJECT_FILE_OFF + off_lava_tail + len(lava_blob)] = lava_blob
    for _o, _b in lava_dbg.values():
        rom[INJECT_FILE_OFF + _o:INJECT_FILE_OFF + _o + len(_b)] = _b
    _l = LAVA_SPLICE_FILE_OFF
    assert bytes(rom[_l:_l + 8]) == LAVA_SPLICE_ORIG, f"lava splice {_l:#x}: {bytes(rom[_l:_l + 8]).hex()}"
    _r = LAVA_REJOIN_ROM_ADDR - ROM_BASE
    assert bytes(rom[_r:_r + 5]) == LAVA_REJOIN_ORIG, "lava rejoin moved -- wrong ROM?"
    rom[_l:_l + 8] = bytes([0x05]) + struct.pack("<I", addr(off_lava_tail)) + b"\x00\x00\x00"
    print(f"lava surf: magma script's Fire search @ {ROM_BASE + _l:#x} -> tail "
          f"{addr(off_lava_tail):#010x} ({len(lava_blob)} bytes)")
    # json is imported at module scope (a second local import here made json
    # function-local, so the manifest load above raised UnboundLocalError)
    with open(os.path.join(BUILD, "debug_addrs.json"), "w") as f:
        json.dump({"battle_block_script": addr(off_dbg_block),
                   "battle_catch_script": addr(off_dbg_catch),
                   "starter_test_script": addr(off_dbg_starter),
                   "trade_test_script_swept": addr(off_dbg_trade_swept),
                   "trade_test_script_stays": addr(off_dbg_trade_stays),
                   "pc_test_script_swept": addr(off_dbg_pc_swept),
                   "pc_test_script_stays": addr(off_dbg_pc_stays),
                   "gate_test_script_hidden": addr(off_dbg_gate_hidden),
                   "gate_test_script_shown": addr(off_dbg_gate_shown),
                   "gate_hidden_id": gate_hidden_id,
                   "gate_shown_id": gate_shown_id,
                   "optin_block": addr(off_optin),
                   "optin_offsets": optin_script.label_offsets(),
                   "trade_test_swept_char": swept_name,
                   "trade_test_stays_char": stays_name,
                   "pc_test_swept_char": swept_name,
                   "pc_test_stays_char": stays_name,
                   "field_test_script_on": addr(off_dbg_field_on),
                   "field_test_script_off": addr(off_dbg_field_off),
                   "field_test_char": field_char,
                   "lava_tail": addr(off_lava_tail),
                   "lava_test_scripts": {k: addr(o) for k, (o, _) in lava_dbg.items()}}, f)
    print(f"debug scripts: block @ {addr(off_dbg_block):#010x}, catch @ {addr(off_dbg_catch):#010x}, "
          f"starter @ {addr(off_dbg_starter):#010x}")
    print(f"trade tails @ {addr(off_trade_tails):#010x}, trade tests red/bruno @ "
          f"{addr(off_dbg_trade_swept):#010x}/{addr(off_dbg_trade_stays):#010x}")
    print(f"PC-exit tests swept/stays @ {addr(off_dbg_pc_swept):#010x}/"
          f"{addr(off_dbg_pc_stays):#010x}")

    # 6c''. trade-junction overlays + sweep special (gSpecials[0x1AF])
    sweep_fn = syms["CharacterMode_SweepPartyToPC"]
    rom[trade_hook.SPECIAL_SWEEP_FILE_OFF:trade_hook.SPECIAL_SWEEP_FILE_OFF + 4] = \
        struct.pack("<I", sweep_fn | 1)
    print(f"gSpecials[0x1AF] -> CharacterMode_SweepPartyToPC {sweep_fn | 1:#010x}")
    for label, off, orig, new in trade_patches:
        assert rom[off:off + len(orig)] == orig  # rechecked against pre-write state above
        rom[off:off + len(new)] = new
        print(f"trade hook: {label} @{ROM_BASE + off:#x}  {orig.hex()} -> {new.hex()}")

    # egg-hatch overlay: an off-roster GIFT egg used to hatch into a permanent
    # off-roster party member, because eggs are exempt from the gift routing AND
    # from the sweep, and nothing ever looked at what they became. Hatching is
    # script-driven, so the same sweep special the trade hook uses is appended to
    # the hatch script's tail -- after its waitstate, so it sees the finished
    # Pokemon rather than the egg.
    for off, orig, new in egg_patches:
        assert rom[off:off + len(orig)] == orig  # rechecked against pre-write state above
        rom[off:off + len(new)] = new
        print(f"egg hook: hatch script @{ROM_BASE + off:#x}  {orig.hex()} -> {new.hex()}")
    print(f"egg hatch tail @ {addr(off_egg_tail):#010x} ({len(egg_blob)} bytes)")

    # Decode the egg hook back out of the PATCHED image, the same way the bl
    # hooks are round-trip verified. A script overlay that merely "looks right"
    # in the source is exactly the class of thing that has shipped broken here
    # before (the opt-in Yes path once fell through into the No branch and
    # cleared the flag it had just set; only a live run caught it).
    _egg_site = rom[egg_hook.SPLICE_FILE_OFF:egg_hook.SPLICE_FILE_OFF + 6]
    assert _egg_site[0] == 0x05, "egg splice is not a goto"
    _egg_dest = struct.unpack_from("<I", _egg_site, 1)[0]
    assert _egg_dest == addr(off_egg_tail), (
        "egg splice targets %#010x, tail is at %#010x" % (_egg_dest, addr(off_egg_tail)))
    _tail = rom[INJECT_FILE_OFF + off_egg_tail:
                INJECT_FILE_OFF + off_egg_tail + len(egg_blob)]
    assert _tail == egg_blob, "egg tail in the image differs from what was assembled"
    # ...and it must still perform the hatch, wait for it, and only THEN sweep:
    # sweeping before the waitstate would see an egg, not a Pokemon.
    assert _tail[0] == 0x25 and struct.unpack_from("<H", _tail, 1)[0] == egg_hook.SPECIAL_HATCH, \
        "egg tail does not replay the hatch special first"
    assert _tail[3] == 0x27, "egg tail does not waitstate after the hatch"
    assert _tail[5] == 0x25 and struct.unpack_from("<H", _tail, 6)[0] == egg_hook.SPECIAL_SWEEP, \
        "egg tail does not run the sweep special after the hatch"
    assert _tail[8] == 0x02, "egg tail does not end"
    print("  verified egg hook: goto -> [special %#x; waitstate; %#04x; special %#x; end]"
          % (egg_hook.SPECIAL_HATCH, egg_hook.OPCODE_RELEASE, egg_hook.SPECIAL_SWEEP))

    # PC-exit overlay: enforcement deliberately routes off-roster mons INTO the
    # PC and, until 2026-09-10, nothing re-enforced the roster afterwards -- so
    # a mon the catch gate had just boxed could be withdrawn straight back and
    # kept, no exploit required (rowe_parity.md §13.24). The PC is opened from a
    # SCRIPT whose special carries a waitstate, exactly like the egg hatch, so
    # this is the same splice pointed at four different tails, reusing the same
    # sweep special. ⚠️ UNDO ON EXIT, not prevention, and it deliberately does
    # NOT reproduce ROWE's IsRemovingLastAllowedPartyMon. See pc_hook.py.
    for off, orig, new in pc_patches:
        assert rom[off:off + len(orig)] == orig  # rechecked against pre-write state above
        rom[off:off + len(new)] = new
        print(f"PC hook: script @{ROM_BASE + off:#x}  {orig.hex()} -> {new.hex()}")
    print(f"PC-exit tails @ {addr(off_pc_tails):#010x} ({len(pc_blob)} bytes, "
          f"{len(pc_addrs)} sites)")

    # Decode all four back out of the PATCHED image, the same way the egg hook
    # is. Each is checked in BOTH directions and, crucially, for its OWN rejoin:
    # a tail that rejoined a DIFFERENT site's caller would still be perfectly
    # well-formed -- right special, right waitstate, right sweep -- and would
    # silently send the player to the wrong script on exit.
    for _i, (_pr, _pf, _po, _anchor, _plabel) in enumerate(pc_hook.SITES):
        _site = rom[_pf:_pf + len(_po)]
        assert _site[0] == 0x05, f"PC splice {_i} is not a goto"
        _dest = struct.unpack_from("<I", _site, 1)[0]
        assert _dest == pc_addrs[_i], (
            "PC splice %d targets %#010x, its tail is at %#010x"
            % (_i, _dest, pc_addrs[_i]))
        _n = len(_po) + 8
        _toff = INJECT_FILE_OFF + off_pc_tails + _i * pc_hook.SPACING
        _pt = rom[_toff:_toff + _n]
        assert (_pt[0] == 0x25
                and struct.unpack_from("<H", _pt, 1)[0] == pc_hook.SPECIAL_PC), \
            f"PC tail {_i} does not replay the storage special first"
        assert _pt[3] == 0x27, f"PC tail {_i} does not waitstate after it"
        assert (_pt[4] == 0x25
                and struct.unpack_from("<H", _pt, 5)[0] == pc_hook.SPECIAL_SWEEP), \
            f"PC tail {_i} does not run the sweep special after the waitstate"
        assert _pt[len(_po) + 3] == 0x05, f"PC tail {_i} does not end in a goto"
        _ret = struct.unpack_from("<I", _pt, len(_po) + 4)[0]
        assert _ret == _pr + len(_po), (
            "PC tail %d rejoins %#010x, its own caller resumes at %#010x"
            % (_i, _ret, _pr + len(_po)))
    print("  verified PC hook: %d goto -> [special %#x; waitstate; special %#x; "
          "replay; goto own caller]"
          % (len(pc_addrs), pc_hook.SPECIAL_PC, pc_hook.SPECIAL_SWEEP))

    # 6d. character-select: wire the name-buffering special into slot 0x1B6
    buf_special = syms["CharacterMode_BufferNameSpecial"]
    rom[SPECIAL_1B6_FILE_OFF:SPECIAL_1B6_FILE_OFF + 4] = struct.pack("<I", buf_special | 1)
    print(f"gSpecials[0x1B6] -> CharacterMode_BufferNameSpecial {buf_special | 1:#010x}")

    # 6e. wild-encounter roster override: retarget all 7 real call sites
    for label, (off, orig) in WILD_CALL_SITES.items():
        bl_wild = thumb_bl(ROM_BASE + off, wild_hook & ~1)
        rom[off:off + 4] = bl_wild
        print(f"wild hook: {label} bl @{ROM_BASE + off:#x}  {orig.hex()} -> {bl_wild.hex()}")

    # 7b. disassemble both patched sites back and check shape
    verify_disasm(bytes(rom[CATCH_BL_FILE_OFF:CATCH_BL_FILE_OFF + 4]),
                  ROM_BASE + CATCH_BL_FILE_OFF, ["bl"])
    verify_disasm(bytes(rom[GMTP_FILE_OFF:GMTP_FILE_OFF + 4]),
                  ROM_BASE + GMTP_FILE_OFF, ["ldr", "bx"])
    verify_disasm(bytes(rom[GIVEMON_BL_FILE_OFF:GIVEMON_BL_FILE_OFF + 4]),
                  ROM_BASE + GIVEMON_BL_FILE_OFF, ["bl"])
    verify_disasm(bytes(rom[GIVEMON_VENEER_FILE_OFF:GIVEMON_VENEER_FILE_OFF + 4]),
                  ROM_BASE + GIVEMON_VENEER_FILE_OFF, ["ldr", "bx"])
    for label, (off, _orig) in WILD_CALL_SITES.items():
        verify_disasm(bytes(rom[off:off + 4]), ROM_BASE + off, ["bl"])


    # --- faster stat-change battle messages (user-approved 2026-09-01) ---
    #
    # Vanilla plays the stat-change animation, THEN prints the message, THEN
    # waits 64 frames. Printing first lets message and animation overlap, and
    # halving the wait removes the dead time after it. This is a pure battle
    # script DATA edit: the 15-byte window is rewritten IN PLACE, same length,
    # so every pointer into it still lands on the same command.
    #
    # Safety, measured 2026-09-02 (game_plans/rowe_parity.md 12.8 item 3):
    #   * `45 02 01 <gBattleAnimArgs>` occurs EXACTLY TWICE in this ROM -- these
    #     two sites -- so the byte pattern identifies them uniquely. The
    #     surrounding idiom `printfromtable <ptr>; waitmessage 0x0040` occurs
    #     298 times, which is what confirms the opcode decode: 0x13 is
    #     printfromtable, 0x12 is waitmessage <u16>, 0x45 is playanimation.
    #   * an UNALIGNED u32 scan of the whole ROM finds every reference to either
    #     window pointing at its FIRST byte. Nothing branches into the middle of
    #     what is being reordered.
    #   * the PRE-CHANGE bytes are asserted below -- against the real binary,
    #     not a synthetic tamper -- so a wrong ROM, a re-run over an already
    #     patched ROM, or a future ROM revision fails loudly instead of
    #     executing wrong opcodes mid-battle.
    #
    # Deliberately only these two sites. The same idiom appears hundreds of
    # times; widening it was never analysed and is not what was approved.
    for _label, _rom_addr, _table in CM_BATTLE_MSG_SITES:
        _o = _rom_addr - 0x08000000
        _play = bytes([0x45, 0x02, 0x01]) + struct.pack("<I", CM_ANIM_ARGS)
        _prnt = bytes([0x13]) + struct.pack("<I", _table)
        _before = _play + _prnt + bytes([0x12]) + struct.pack("<H", CM_WAIT_OLD)
        _after = _prnt + _play + bytes([0x12]) + struct.pack("<H", CM_WAIT_NEW)
        assert len(_after) == len(_before) == 15
        _found = bytes(rom[_o:_o + 15])
        assert _found == _before, (
            "battle message '%s' site %#010x: expected %s, found %s -- wrong "
            "ROM or already patched" % (_label, _rom_addr, _before.hex(),
                                        _found.hex()))
        rom[_o:_o + 15] = _after
    print("faster battle messages: %d sites reordered, wait %d -> %d frames"
          % (len(CM_BATTLE_MSG_SITES), CM_WAIT_OLD, CM_WAIT_NEW))

    # 7b. overworld sprite data, last: every byte must still be 0xFF in the
    # ROM as built (an overlap with anything above fails here), and every word
    # patch must still hold its base-ROM value.
    for _off, _data in ow_writes:
        assert all(b == 0xFF for b in rom[_off:_off + len(_data)]), \
            f"overworld data target {_off:#x} is not 0xFF in the built ROM"
        rom[_off:_off + len(_data)] = _data
    for _off, _old, _new in ow_patches:
        _cur = struct.unpack_from("<I", rom, _off)[0]
        assert _cur == _old, f"overworld patch @{_off:#x}: {_cur:#x} != {_old:#x}"
        struct.pack_into("<I", rom, _off, _new)
    print(f"overworld sprites written: {len(ow_writes)} pieces, {len(ow_patches)} word patches")

    print("free tutors:", free_tutors(rom))
    print("battle animations off on new games:", anim_default(rom))
    print("instant HP bar:", instant_hp(rom))

    # Move "best version" (user 2026-11-23: raise every move to its best value), cheap tier: numbers + type + priority +
    # never-miss (CFRU: accuracy 0 always hits). Edits from tools/character_mode/move_changes.json; each asserts the byte
    # it replaces. CM_NO_MOVEBEST=1 builds the control (the hack's own move table).
    if os.environ.get("CM_NO_MOVEBEST") != "1":
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import movepatch
        _refs = bytes(rom).count(struct.pack("<I", 0x08a769af))
        assert _refs >= 400, f"move table has only {_refs} literal refs"   # live gBattleMoves (445 refs, 2026-11-23)
        _mb = movepatch.apply(rom, json.load(open(os.path.join(os.path.join(ROOT, "tools"), "character_mode", "move_changes.json"))),
                              0xa769af, "cfru")
        print(f"move best-version: {_mb['applied']} applied, {_mb['deferred']} deferred")

    if os.environ.get("CM_NO_MOVEBEST") != "1" and os.environ.get("CM_NO_CRITPLUS2") != "1":
        _ids = json.load(open(os.path.join(ROOT, "tools", "character_mode", "move_changes.json")))["crit_list"]["ids"]
        _stub = crit_stub(CRIT_STUB_ADDR, _ids)
        _so = CRIT_STUB_ADDR - ROM_BASE
        assert _so + len(_stub) <= INJECT_FILE_OFF + INJECT_BLOCK_LEN and set(rom[_so:_so + len(_stub)]) == {0xFF}, \
            "crit stub area not blank"
        rom[_so:_so + len(_stub)] = _stub
        _co = CRIT_SITE - ROM_BASE
        assert bytes(rom[_co:_co + 4]) == CRIT_OLD, f"crit site {CRIT_SITE:#x} differs: {rom[_co:_co + 4].hex()}"
        assert bytes(rom[0x9CE598:0x9CE59A]) == bytes.fromhex("2b4a"), "not the crit routine (odds-table load)"
        rom[_co:_co + 4] = thumb_bl(CRIT_SITE, CRIT_STUB_ADDR)
        print(f"crit +2: {len(_ids)} moves, stub {len(_stub)} B @ {CRIT_STUB_ADDR:#x}, site {CRIT_SITE:#x}")

    # Move/ability behaviour cards (item 1, 2026-11-26): tools/character_mode/behaviour_cards.json, written by the workspace
    # generator game_plans/move_ability_best_2026-11-22/behaviour_all/gba/make_cfru.py from the base ROM. Every edit asserts
    # the bytes it replaces (tools/bpatch.py). After move best-version + crit +2, so the two never overlap unnoticed.
    # CM_NO_BEHAVIOUR=1 builds the control (build/unbound-cm_nobeh.gba; the shipped .sha1 and BPS are left alone).
    nobeh = os.environ.get("CM_NO_BEHAVIOUR") == "1"
    if nobeh:
        out = os.path.join(BUILD, "unbound-cm_nobeh.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_BEHAVIOUR control)")
        return
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import bpatch
    _cards = bpatch.load(os.path.join(ROOT, "tools", "character_mode", "behaviour_cards.json"))
    if BEH3_OFF:    # round 3 (2026-12-10, cfru-kit leftovers) left out: CM_NO_BEH3 -> unbound-cm_nobeh3.gba = the previous release
        _cards = dict(_cards, edits=[e for e in _cards["edits"] if e.get("round") != 3])
    if BEH4_OFF:    # round 4 (2026-12-11) left out: CM_NO_BEH4 -> unbound-cm_nobeh4.gba = the previous release
        _cards = dict(_cards, edits=[e for e in _cards["edits"] if e.get("round") != 4])
    if BEH5_OFF:    # round 5 (2026-12-21, CFRU leftovers) left out: CM_NO_BEH5 -> unbound-cm_nobeh5.gba = the round-4 release
        _cards = dict(_cards, edits=[e for e in _cards["edits"] if e.get("round") != 5])
    _bc = bpatch.apply(rom, _cards)
    print(f"behaviour cards: {sum(_bc.values())} edits, {len(_bc)} cards")

    # Pokemon Legacy balance pass (2026-11-28): ../cfru-kit/tools/cfru_legacy.py, rows tools/character_mode/legacy_changes.json
    # (= game_plans/legacy_balance_2026-11-26/slices/legacy_unbound.json). Last writer: its move rows stack on the
    # best-version values, its learnset lists go to the blob in cfru_legacy.HACKS (0x09FF0000-0x0A000000, past FT_TEXT_ADDR).
    # CM_NO_LEGACY=1 builds the control (build/unbound-cm_nolegacy.gba = the previous release; .sha1 and BPS left alone).
    if os.environ.get("CM_NO_LEGACY") == "1" or os.environ.get("CM_NO_MOVEBEST") == "1":
        if os.environ.get("CM_NO_LEGACY") == "1":
            out = os.path.join(BUILD, "unbound-cm_nolegacy.gba")
            with open(out, "wb") as f:
                f.write(rom)
            print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_LEGACY control)")
            return
    else:
        sys.path.insert(0, os.path.join(ROOT, "..", "cfru-kit", "tools"))
        import cfru_legacy
        with open(ROM, "rb") as f:
            _base = f.read()
        _lg = cfru_legacy.apply(rom, "unbound", os.path.join(ROOT, "tools", "character_mode", "legacy_changes.json"), movepatch,
                                json.load(open(os.path.join(ROOT, "tools", "character_mode", "move_changes.json")))["type_map"], _base)
        print("legacy: moves %(moves)d stats %(stats)d abilities %(abilities)d (unslottable %(abilities_unslottable)s) "
              "evo %(evo)s learnsets %(learn_species)d species + %(shared_forms)d forms, blob %(blob)s, longest %(longest)s" % _lg)
        # Legacy TM / tutor compat + egg moves (user rulings 2026-11-28): ../cfru-kit/tools/cfru_compat.py, rows
        # tools/character_mode/legacy_compat.json (= LEGACY_COMPAT_MANIFEST.json "unbound"); egg table into the Legacy blob
        # after the learnset lists. CM_NO_COMPAT=1 builds the control (build/unbound-cm_nocompat.gba = the previous release
        # 5f73de0c; .sha1 and BPS left alone).
        if os.environ.get("CM_NO_COMPAT") == "1":
            out = os.path.join(BUILD, "unbound-cm_nocompat.gba")
            with open(out, "wb") as f:
                f.write(rom)
            print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_COMPAT control)")
            return
        import cfru_compat
        _cp = cfru_compat.apply(rom, "unbound", json.load(open(os.path.join(ROOT, "tools", "character_mode", "legacy_compat.json"))),
                                _base, cfru_compat.blob_tail(_lg), cfru_legacy.HACKS["unbound"]["blob"][1])
        print("compat: TM/tutor bits set %(teach_set)d (present %(teach_present)d, untaught %(teach_untaught)d), egg moves "
              "+%(egg_add)d (present %(egg_present)d, new lists %(egg_new_species)d, capped %(egg_capped)d), table "
              "%(egg_table)s, longest %(egg_longest)d" % _cp)
        # Legacy FORM / Mega stat tier (2026-11-29): cfru_legacy.apply_forms(), rows tools/character_mode/legacy_forms.json
        # (= LEGACY_FORMS_MANIFEST.json "unbound"). CM_NO_LEGACY_FORMS=1 builds the control (build/unbound-cm_noforms.gba =
        # the previous release 7c263967; .sha1 and BPS left alone).
        if os.environ.get("CM_NO_LEGACY_FORMS") == "1":
            out = os.path.join(BUILD, "unbound-cm_noforms.gba")
            with open(out, "wb") as f:
                f.write(rom)
            print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_LEGACY_FORMS control)")
            return
        _fm = cfru_legacy.apply_forms_root(rom, "unbound", ROOT)
        print("legacy forms: %(form_stats)d form-tier stats on %(form_slots)d slots" % _fm)
        # Legacy MOVE EFFECTS tier (2026-11-30, user ruling: the recommended verdicts): cfru_legacy.apply_effects(), rows
        # tools/character_mode/legacy_effects.json. CM_NO_LEGACY_EFFECTS=1 builds the control (build/unbound-cm_noeffects.gba
        # = the previous release ebcd9ddd; .sha1 and BPS left alone). Older controls return before this point.
        if os.environ.get("CM_NO_LEGACY_EFFECTS") == "1":
            out = os.path.join(BUILD, "unbound-cm_noeffects.gba")
            with open(out, "wb") as f:
                f.write(rom)
            print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_LEGACY_EFFECTS control)")
            return
        _ef = cfru_legacy.apply_effects_root(rom, "unbound", ROOT)
        print("legacy effects: %(effect_rows)d values on %(effect_moves)d moves" % _ef)

    # Solo Mode (2026-12-05), the newest tier: CM_NO_SOLO=1 builds the control (build/unbound-cm_nosolo.gba = the previous
    # release; .sha1 and BPS left alone). The older controls returned above.
    if os.environ.get("CM_NO_SOLO") == "1":
        out = os.path.join(BUILD, "unbound-cm_nosolo.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_SOLO control)")
        return
    if SOLO_ON:
        global SOLO_TRADE_TAIL
        SOLO_TRADE_TAIL = (addr(off_trade_tails), len(trade_blob))
        solo_mode(rom, syms, addr(off_optin))

    if os.environ.get("CM_NO_BEH3") == "1":
        out = os.path.join(BUILD, "unbound-cm_nobeh3.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_BEH3 control)")
        return
    if os.environ.get("CM_NO_BEH5") == "1":
        out = os.path.join(BUILD, "unbound-cm_nobeh5.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_BEH5 control)")
        return
    if os.environ.get("CM_NO_BEH4") == "1":
        out = os.path.join(BUILD, "unbound-cm_nobeh4.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_BEH4 control)")
        return

    # The chosen character on every screen (2026-12-26), the newest tier and the last step. CM_NO_PLAYERART=1 builds the control
    # (build/unbound-cm_noplayerart.gba = the previous release byte for byte; .sha1 and BPS left alone).
    if os.environ.get("CM_NO_PLAYERART") == "1":
        out = os.path.join(BUILD, "unbound-cm_noplayerart.gba")
        with open(out, "wb") as f:
            f.write(rom)
        print(f"wrote {out} sha1 {sha1(rom)} (CM_NO_PLAYERART control)")
        return
    if PLAYERART_ON:
        player_art(rom, manifest["characters"], ow_ids, ow_sources, syms, [(o, o + len(b)) for o, b in ow_writes])

    # 8. outputs
    out = os.path.join(BUILD, "unbound-cm.gba")
    with open(out, "wb") as f:
        f.write(rom)
    out_sha = sha1(rom)
    with open(out + ".sha1", "w") as f:
        f.write(f"{out_sha}  unbound-cm.gba\n")

    # changed-byte accounting
    with open(ROM, "rb") as f:
        orig = f.read()
    changed = sum(1 for a, b in zip(orig, rom) if a != b)
    print(f"\nwrote {out}")
    print(f"  sha1 {out_sha}")
    print(f"  changed bytes: {changed} "
          f"(data+code {total_len}, hooks 12 + specials 8 + trade overlays 19 "
          f"+ wild-encounter call sites {4 * len(WILD_CALL_SITES)}"
          f" + battle messages 24)")

    flips = os.path.join(HERE, "bin", "flips")
    if os.path.exists(flips):
        bps = os.path.join(BUILD, "unbound-cm.bps")
        run([flips, "--create", "--bps-delta", ROM, out, bps])
        assert os.path.exists(bps), "flips reported success but wrote no patch"
        print(f"  patch: {bps}")


# Solo Mode (2026-12-05; rulings ../game_plans/SOLO_MODE_PLAN.md section 0), ported from Radical Red's (2026-11-30).
# src/solo_mode.c at SOLO_ADDR, its tables / texts / script from SOLO_DATA_ADDR, all in the injection block's unused tail
# below the crit stub (0x08B462D0..0x08B4FC00 is 0xFF in base and build; asserted blank before the write). In BL reach of
# the catch-odds site (0x089C8D58). Applied LAST, as the newest tier: CM_NO_SOLO=1 writes build/unbound-cm_nosolo.gba
# = the previous release byte for byte, and every older control (which returns earlier) leaves Solo out too.
SOLO_ADDR, SOLO_DATA_ADDR, SOLO_END = 0x08B47000, 0x08B48400, 0x08B4E800  # END lowered 2026-12-09 (was 0x08B4FC00): behaviour cards round 3 code at 0x08B4E800
SOLO_VARS = (0x51E2, 0x51E5, 0x51E9)    # species, battle-copy pointer hi / lo. No setvar / addvar / subvar / copyvar /
                                        # compare operand and no u32 literal in the base ROM (2026-12-05 scan: the one byte
                                        # match each is inside graphics). NOT 0x51F8 / 0x51F9: the live harness's script-queue
                                        # slot (CharacterMode_QueueScriptCb1 reads 0x0203B764); 0x51FA breadcrumb,
                                        # 0x51FC character id, 0x51FD EXP rate.
SOLO_RESET_BL_SITE = 0x0800FD9E         # CB2_InitBattle (vanilla, as RR): bl MoveSaveBlocks_ResetHeap 0x0804C0A4
SOLO_TRAMPOLINE = 0x08002C0C            # CheckHeap+32 (+0 PSS guard, +8 link trade, +16 Mart, +24 starter kit)
SOLO_TRAMPOLINE_DEAD = bytes.fromhex("03e00000380a0003")
# CFRU's end-of-battle tails: `ldr r1,=gBattleMainFunc; ldr r0,=FreeResetData_ReturnToOvOrDoEvolutions; str r0,[r1];
# ldr r1,=..; ldr r0,=0x080159E5; bx r0`. RR has one (0x09002748). Unbound has three copies; a wild battle ends through
# 0x08966CCA (after `bl 0x089DD704`, seen live 2026-12-05); 0x0882F696 (cfru_retarget's match) and 0x088B6014 are the same
# tail elsewhere. All three pool words -> CM_SoloFinishBattle, so the merge runs whichever ends the battle.
SOLO_FINISH_POOLS = (0x08966CD4, 0x0882F6A4, 0x088B6030)
SOLO_FIRST_TURN_POOL = 0x08013860      # TryDoEventsBeforeFirstTurn's pool word = CFRU BattleBeginFirstTurn 0x089BB82D
SOLO_SPECIAL = 0x3D                    # gSpecials[0x3D] = HasEnoughMonsForDoubleBattle 0x080A01F5 (table 0x0815FD60)
SOLO_DOUBLE_SCRIPTS = (0x081A4F00, 0x081A4F83)   # FireRed double-trainer scripts: `special 0x3D` (same as RR)
SOLO_TWO_SCRIPTS = (0x089A5405, 0x089A544E)      # CFRU two-opponent scripts (RR 0x09059D9D / 0x09059DE6, same bytes)
SOLO_EGG_MEMCPY_POOL = 0x089D42A0      # GiveEggFromDaycare's Memcpy literal (the egg -> gPlayerParty[5] copy), 0x081E5E79
SOLO_SWEEP_SPECIAL = 0x1AF             # gSpecials[0x1AF] = CharacterMode_SweepPartyToPC (trade / hatch / PC-exit tails)
SOLO_TRADE_TAIL = (0, 0)               # (address, length) of the trade tails blob; set by main()
SOLO_OPTIN_NO = bytes.fromhex("2af818" "16fc510000")   # the opt-in's No branch: clearflag 0x18F8; setvar 0x51FC, 0
SOLO_ON = os.environ.get("CM_NO_SOLO") != "1" and not any(os.environ.get(v) == "1" for v in (
    "CM_NO_BEHAVIOUR", "CM_NO_LEGACY", "CM_NO_COMPAT", "CM_NO_LEGACY_FORMS", "CM_NO_LEGACY_EFFECTS", "CM_NO_MOVEBEST",
    "CM_NO_CRITPLUS2"))
# Behaviour cards round 3 (2026-12-10; edits tagged "round": 3) is the newest tier: CM_NO_BEH3=1 drops only it (control =
# the previous release) and every older tier's control drops it too, so each still equals its own previous release.
BEH3_OFF = any(os.environ.get(v) == "1" for v in (
    "CM_NO_BEH3", "CM_NO_SOLO", "CM_NO_LEGACY", "CM_NO_COMPAT", "CM_NO_LEGACY_FORMS", "CM_NO_LEGACY_EFFECTS", "CM_NO_MOVEBEST",
    "CM_NO_CRITPLUS2"))
# Behaviour cards round 4 (2026-12-11: Sticky Hold, Anger Point, Explosion / Self-Destruct; "round": 4) is now the newest
# tier: CM_NO_BEH4=1 drops only it (control = the round-3 release); every older control (BEH3_OFF) drops it too.
BEH4_OFF = os.environ.get("CM_NO_BEH4") == "1" or BEH3_OFF
# Behaviour cards round 5 (2026-12-21; "round": 5) is the newest tier: CM_NO_BEH5=1 drops only it (control = the round-4
# release); every older control (BEH4_OFF) drops it too.
BEH5_OFF = os.environ.get("CM_NO_BEH5") == "1" or BEH4_OFF
SOLO_OLD_EVO = os.environ.get("CM_SOLO_OLD_EVO") == "1"   # negative control: no gLeveledUpInBattle remap
SOLO_OLD_TWO = os.environ.get("CM_SOLO_OLD_TWO") == "1"   # control: the shipped two-opponent early return (whole party)


def solo_mode(rom, syms, optin_addr):
    """Solo Mode: src/solo_mode.c + tables + the opt-in prompt + the hooks. Every write asserts what it replaces."""
    sys.path.insert(0, os.path.join(ROOT, "..", "cfru-kit", "tools"))
    sys.path.insert(0, os.path.join(HERE, "character_mode"))
    import cfru_solo
    import solo_dex
    from emit_characters import CHARMAP_PATH, load_charmap
    cm = load_charmap(CHARMAP_PATH)
    cm["'"] = 0xB4
    enc = lambda t: optin_script.encode_msg(t, cm)
    with open(ROM, "rb") as f:
        _base = f.read()
    dx, nsp = solo_dex.donor(_base)
    assert nsp == 1294, nsp
    st = cfru_solo.tables(dx, nsp, enc)
    # labels only for the entries of a number with several forms; the others print gSpeciesNames (ROM space)
    labidx, labels, k = [], b"", 0
    for no in sorted(st["by_no"]):
        lst = st["by_no"][no]
        for r in lst:
            if len(lst) > 1:
                b = enc(r["label"][:cfru_solo.LABEL_STRIDE - 1])
                labels += b + b"\xff" * (cfru_solo.LABEL_STRIDE - len(b))
                labidx.append(k)
                k += 1
            else:
                labidx.append(0xFFFF)
    assert len(labidx) == st["entries"]
    d, a = bytearray(), {}

    def put(name, b, align=4):
        while len(d) % align:
            d.append(0xFF)
        a[name] = SOLO_DATA_ADDR + len(d)
        d.extend(b)
    for k_, b_ in (("family", st["family"]), ("nums", st["nums"]), ("first", st["first"]), ("species", st["species"]),
                   ("labidx", b"".join(x.to_bytes(2, "little") for x in labidx)), ("labels", labels)):
        put(k_, b_, 2)
    put("t_no", enc("No. "))
    put("t_head", enc("SOLO MODE: pick a Pokemon by No."))
    put("t_forms", enc("A: choose a form"))
    put("t_help", enc("Up/Down 1  Lt/Rt 10\nL/R 100  B cancel"))
    put("t_prompt", enc("Play Solo Mode instead? Pick one\nPokemon by its No.; only its family\nbattles."))
    put("t_on", enc("Solo Mode is on! Only this Pokemon's\nfamily can battle."))
    put("t_refused", enc("Solo Mode can only be chosen before\nyou have any Pokemon."))
    defs = dict(VAR_SOLO=SOLO_VARS[0], VAR_SOLO_HI=SOLO_VARS[1], VAR_SOLO_LO=SOLO_VARS[2],
                CM_SWEEP_ADDR=syms["CharacterMode_SweepPartyToPC"] | 1,
                SOLO_TRADE_TAIL_ADDR=SOLO_TRADE_TAIL[0], SOLO_TRADE_TAIL_LEN=SOLO_TRADE_TAIL[1],
                CM_GIVE_ADDR=syms["CharacterMode_GiveMonToPlayer"] | 1, CM_ODDS_ADDR=syms["CharacterMode_CatchOdds"] | 1,
                SOLO_FAMILY_ADDR=a["family"], SOLO_NUMS_ADDR=a["nums"], SOLO_FIRST_ADDR=a["first"],
                SOLO_SPECIES_ADDR=a["species"], SOLO_LABELS_ADDR=a["labels"], SOLO_LABIDX_ADDR=a["labidx"],
                SOLO_COUNT=st["count"], TEXT_SOLO_NO_ADDR=a["t_no"], TEXT_SOLO_HEAD_ADDR=a["t_head"],
                TEXT_SOLO_FORMS_ADDR=a["t_forms"], TEXT_SOLO_HELP_ADDR=a["t_help"], TEXT_X_CHAR=cm["X"],
                SOLO_DOUBLE_A=SOLO_DOUBLE_SCRIPTS[0] + 3, SOLO_DOUBLE_B=SOLO_DOUBLE_SCRIPTS[1] + 3,
                SOLO_TWO_A=SOLO_TWO_SCRIPTS[0] + 3, SOLO_TWO_B=SOLO_TWO_SCRIPTS[1] + 3)
    obj, elf, binf = (os.path.join(BUILD, "solo_mode" + e) for e in (".o", ".elf", ".bin"))
    run(["arm-none-eabi-gcc", "-c", "-mthumb", "-mcpu=arm7tdmi", "-mtune=arm7tdmi", "-O2", "-ffreestanding",
         "-fno-builtin", "-Wall", "-Wextra", "-Wno-unused-parameter", *["-D%s=%#x" % kv for kv in defs.items()],
         *(["-DCM_SOLO_OLD_EVO"] if SOLO_OLD_EVO else []), *(["-DCM_SOLO_OLD_TWO"] if SOLO_OLD_TWO else []), "-o", obj, os.path.join(ROOT, "src", "solo_mode.c")])
    run(["arm-none-eabi-ld", "-Ttext", "%#x" % SOLO_ADDR, "--entry", "CM_SoloResetHeap", "-o", elf, obj])
    sec = subprocess.run(["arm-none-eabi-objdump", "-h", elf], check=True, capture_output=True, text=True).stdout
    for _s in (".rodata", ".data", ".bss"):
        assert not re.search(r"^\s*\d+\s+%s\S*\s+0*[1-9a-f]" % re.escape(_s), sec, re.M), "solo_mode.elf has a non-empty " + _s
    run(["arm-none-eabi-objcopy", "-O", "binary", "--only-section=.text", elf, binf])
    code = open(binf, "rb").read()
    assert SOLO_ADDR + len(code) <= SOLO_DATA_ADDR, "solo code %d B runs into its data" % len(code)
    sym = {m.group(2): int(m.group(1), 16) | 1 for m in re.finditer(
        r"^([0-9a-f]+) T (CM_\w+)$", subprocess.run(["arm-none-eabi-nm", elf], check=True, capture_output=True,
                                                      text=True).stdout, re.M)}
    # the prompt, called from the opt-in's No / cancel branch (whose two commands it replays first):
    #   clearflag CM; setvar id 0; VAR_SOLO != 0 -> return (a re-entered intro keeps the choice);
    #   "Play Solo Mode instead?" yes/no; No -> return; closemessage; callnative CM_SoloPickerOpen; waitstate;
    #   1 -> givemon VAR_SOLO, 5 + "Solo Mode is on!"; 2 -> the refusal; return
    sc = bytearray(SOLO_OPTIN_NO)
    j = []
    sc += bytes([0x21]) + struct.pack("<HH", SOLO_VARS[0], 0) + bytes([0x06, 0x05]); j.append(("ret", len(sc))); sc += bytes(4)
    sc += bytes([0x0F, 0x00]) + struct.pack("<I", a["t_prompt"]) + bytes([0x09, 0x05])
    sc += bytes([0x21]) + struct.pack("<HH", 0x800D, 1) + bytes([0x06, 0x05]); j.append(("ret", len(sc))); sc += bytes(4)
    sc += bytes([0x68, 0x23]) + struct.pack("<I", sym["CM_SoloPickerOpen"]) + bytes([0x27])
    sc += bytes([0x21]) + struct.pack("<HH", 0x800D, 1) + bytes([0x06, 0x01]); j.append(("picked", len(sc))); sc += bytes(4)
    sc += bytes([0x21]) + struct.pack("<HH", 0x800D, 2) + bytes([0x06, 0x01]); j.append(("refused", len(sc))); sc += bytes(4)
    lab = {"ret": len(sc)}
    sc += bytes([0x03])
    lab["picked"] = len(sc)
    sc += bytes([0x79]) + struct.pack("<HBH", SOLO_VARS[0], 5, 0) + bytes(9)      # givemon VAR_SOLO, Lv5, no item (15 B,
    # as RR's op_givepokemon and the live tests: unused1, customGivePokemon = 0 (no 0x8000.. overrides), ball)
    sc += bytes([0x0F, 0x00]) + struct.pack("<I", a["t_on"]) + bytes([0x09, 0x04, 0x03])
    lab["refused"] = len(sc)
    sc += bytes([0x0F, 0x00]) + struct.pack("<I", a["t_refused"]) + bytes([0x09, 0x04, 0x03])
    while len(d) % 4:
        d.append(0xFF)
    a["prompt"] = SOLO_DATA_ADDR + len(d)
    for name, at in j:
        struct.pack_into("<I", sc, at, a["prompt"] + lab[name])
    d += sc
    assert SOLO_DATA_ADDR + len(d) <= SOLO_END, "solo data %d B past %#x" % (len(d), SOLO_END)
    so, eo = SOLO_ADDR - ROM_BASE, SOLO_END - ROM_BASE
    assert set(rom[so:eo]) == {0xFF} and set(_base[so:eo]) == {0xFF}, "Solo region not blank"
    rom[so:so + len(code)] = code
    rom[SOLO_DATA_ADDR - ROM_BASE:SOLO_DATA_ADDR - ROM_BASE + len(d)] = d

    def bl_patch(site, old, new):
        o = site - ROM_BASE
        assert bytes(rom[o:o + 4]) == thumb_bl(site, old), "Solo BL %#x: %s" % (site, rom[o:o + 4].hex())
        rom[o:o + 4] = thumb_bl(site, new)
    t = SOLO_TRAMPOLINE - ROM_BASE
    assert bytes(rom[t:t + 8]) == SOLO_TRAMPOLINE_DEAD, "CheckHeap+32 is not the dead tail"
    rom[t:t + 8] = struct.pack("<HHI", 0x4B00, 0x4718, sym["CM_SoloResetHeap"])
    bl_patch(SOLO_RESET_BL_SITE, 0x0804C0A4, SOLO_TRAMPOLINE)
    for fp in SOLO_FINISH_POOLS:
        fo = fp - ROM_BASE
        assert struct.unpack_from("<I", rom, fo)[0] == 0x08015A31, "CFRU end-of-battle pool word %#x moved" % fp
        struct.pack_into("<I", rom, fo, sym["CM_SoloFinishBattle"])
    # CFRU's first-turn hook (TryDoEventsBeforeFirstTurn 0x0801385C: ldr r0,=BattleBeginFirstTurn; bx r0) -> the 1-vs-2
    # fix-up for a two-opponent double with one family member, which then calls CFRU's routine (2026-12-08)
    fo = SOLO_FIRST_TURN_POOL - ROM_BASE
    assert struct.unpack_from("<I", rom, fo)[0] == 0x089BB82D, "CFRU first-turn pool word moved"
    struct.pack_into("<I", rom, fo, sym["CM_SoloBeginFirstTurn"])
    go = GMTP_FILE_OFF + 4
    assert struct.unpack_from("<I", rom, go)[0] == syms["CharacterMode_GiveMonToPlayer"] | 1, "gift trampoline word"
    struct.pack_into("<I", rom, go, sym["CM_SoloGiveGate"])
    bl_patch(ROM_BASE + CATCH_ODDS_FILE_OFF, syms["CharacterMode_CatchOddsStub"] & ~1, sym["CM_SoloCatchOddsStub"] & ~1)
    fo = SOLO_EGG_MEMCPY_POOL - ROM_BASE
    assert struct.unpack_from("<I", rom, fo)[0] == 0x081E5E79, "GiveEggFromDaycare Memcpy literal moved"
    struct.pack_into("<I", rom, fo, sym["CM_SoloEggCopy"])
    fo = 0x0815FD60 + 4 * SOLO_SWEEP_SPECIAL - ROM_BASE
    assert struct.unpack_from("<I", rom, fo)[0] == syms["CharacterMode_SweepPartyToPC"] | 1, "gSpecials[0x1AF] is not the CM sweep"
    struct.pack_into("<I", rom, fo, sym["CM_SoloSweep"])
    sp = 0x0815FD60 + 4 * SOLO_SPECIAL - ROM_BASE
    assert struct.unpack_from("<I", rom, sp)[0] == 0x080A01F5, "gSpecials[0x3D] moved"
    struct.pack_into("<I", rom, sp, sym["CM_SoloHasEnoughMons"])
    for s_ in SOLO_DOUBLE_SCRIPTS + SOLO_TWO_SCRIPTS:
        assert bytes(rom[s_ - ROM_BASE:s_ - ROM_BASE + 3]) == b"\x25\x3D\x00", "special 0x3D site %#x moved" % s_
    no = optin_addr + optin_script.label_offsets()["NO"] - ROM_BASE
    assert bytes(rom[no:no + 8]) == SOLO_OPTIN_NO, "opt-in No branch: %s" % rom[no:no + 8].hex()
    rom[no:no + 8] = bytes([0x04]) + struct.pack("<I", a["prompt"]) + bytes(3)        # call prompt; nop x3
    cfru_solo.write_doc(os.path.join(ROOT, "docs", "SOLO_DEX.md"), "Pokemon Unbound", st)
    rep = dict(syms={k_: hex(v) for k_, v in sym.items()}, data={k_: hex(v) for k_, v in a.items()},
               defs={k_: hex(v) for k_, v in defs.items()}, numbers=st["count"], entries=st["entries"],
               labelled=k, code_bytes=len(code), data_bytes=len(d), optin_no=hex(no + ROM_BASE),
               prompt_offsets={k_: v for k_, v in lab.items()})
    with open(os.path.join(BUILD, "solo_report.json"), "w") as f:
        json.dump(rep, f, indent=1)
    print("solo mode: %d numbers / %d entries (%d labelled), code %d B @ %#x, data %d B @ %#x; opt-in No @ %#x -> %#x"
          % (st["count"], st["entries"], k, len(code), SOLO_ADDR, len(d), SOLO_DATA_ADDR, no + ROM_BASE, a["prompt"]))


# The chosen character on every screen (2026-12-26; ../RadicalRed-Character-Mode/tools/player_art/, shared by every GBA hack): bike,
# surf, fishing, field move, Vs. Seeker, battle back + throw, trainer card, town map, Elite Four picture, Hall of Fame, end
# credits. Unbound is out of room, so the overworld people and the battle backs are packed first (character_mode/unbound_room.py).
# Every other CM_NO_* / CM_OLD_* / CM_SOLO_OLD_* control leaves it out, so none of their pins move.
PLAYERART_ON = not any(v == "1" and k != "CM_NO_PKILL" and k.startswith(("CM_NO_", "CM_OLD_", "CM_SOLO_OLD_")) for k, v in os.environ.items())
PLAYERART_ROOM = 960_000            # bytes to make: the feature takes about 640 KB, 140 KB lie in pieces only small things fit in (up to 975_000 is there)
PLAYERART_HOMES = [0x080BA16C + 8 * k for k in range(5)]        # AnimTask_TintPalettes: vanilla code nothing calls or points at
CFRU_INFO, CFRU_CUSTOM_WORD = 0x089C9CB4, 0x089C9AA8            # GetEventObjectGraphicsInfo; our own trampoline's word in GetCustomGraphicsIdByState
CFRU_VARGET_WORDS = dict(CMA_BackVar=0x089CA09C, CMA_FrontVar=0x089C9F4C)       # GetBackspriteId's and PlayerGenderToFrontTrainerPicId's own VarGet
CFRU_DYEPICTURE, CFRU_DYE, CFRU_DYE_PERSON_SITE = 0x089CA12C, 0x089C9B00, 0x089CA112    # ChangeTrainerPicPal, ChangePlayerPaletteBy.., its call for people
MUG_GFX_POOL, MUG_LZ_POOL = 0x089BED5C, 0x089BED84              # CreateMugshotTrainerSprite: LoadCompressedSpriteSheetOverrideBuffer, LZ77UnCompWram
CARD_PAL_SITE, CARD_PAL = 0x0810BD2A, 0x0800EC28                # the trainer card's picture is a sprite: its LoadCompressedObjectPalette
CREDITS_WORD, CREDITS_DETOUR, CREDITS_BACK = 0x080F4A40, 0x089A26F5, 0x080F4A6D
SET_GRAPHICS_SKIP, SET_GRAPHICS_LOAD, PATCH_PALETTE, DYE_TAG = 0x0805F08E, 0x0805F09A, 0x0805F538, 0x089CA0E4   # ObjectEventSetGraphicsId: CFRU steps over the colours of palette 0
SUBMARINE = 0x08EC5144                  # the image table of the hero's submarine: whatever id shows it stays the submarine
SCENES = (0xBC, 0x293, 0x294)           # nobody (the camera walks alone), the hero asleep (boy, girl)
COSTUME_STATES = (1, 2, 4, 3, 5, 6)     # a costume's ids: walk + bike, surf, field move, fishing, Vs. Seeker, the same on the bike


def player_art(rom, chars, walk_ids, sources, syms, written):
    import unbound_room
    import player_art as pa
    import packpic
    u32 = lambda a: struct.unpack_from("<I", rom, a - ROM_BASE)[0]
    info = lambda gid: u32(unbound_ow_player.OW_TABLES[gid >> 8] + 4 * (gid & 0xFF))
    names = [c["character"] for c in chars]
    with open(ROM, "rb") as f:
        base = f.read()
    # what is overwritten there has to be the ORIGINAL hack's: an older step of this build may have used the same place
    for a, n in ((PLAYERART_HOMES[0], 8 * len(PLAYERART_HOMES)), (CARD_PAL_SITE, 4), (CFRU_DYE_PERSON_SITE, 4), (CFRU_DYEPICTURE, 8), (CFRU_INFO, 8), (MUG_GFX_POOL, 4),
                 (MUG_LZ_POOL, 4), (CREDITS_WORD, 4), (0x08007610, 8), (0x0803F864, 8), (0x080703A8, 8), (0x0800EC8C, 8), *((x, 4) for x in (*CFRU_VARGET_WORDS.values(), 0x080C42AC, 0x080C42B2, 0x0808B934))):
        assert rom[a - ROM_BASE:a - ROM_BASE + n] == base[a - ROM_BASE:a - ROM_BASE + n], f"{a:#x} already belongs to an older part of this build"
    repack = unbound_room.make(rom, base, ow_reserved_ranges(len(chars)), written, PLAYERART_ROOM, pa)
    pal_table = u32(unbound_ow_player.PAL_TABLE_REFS[0])
    bike = info(1) - ROM_BASE
    assert struct.unpack_from("<hh", rom, bike + 8) == (32, 32)
    assert u32(0x0803F8A0) == 0x08A6DBF0 and u32(0x08034774) == 0x08A6E514, "trainer back templates or colours moved"
    # Unbound's own costumes are complete sets: Red, Leaf, Ethan and Lyra stay as Unbound draws them
    own = {n: dict(infos=[info(walk_ids[names.index(n)] + k) for k in COSTUME_STATES], back=None, fronts=[None, None])
           for n, s in sources.items() if s == "costume"}
    assert len(own) == 4
    keep = sorted({*SCENES, *(t << 8 | k for t in range(3) for k in range(256)
                              if ROM_BASE <= info(t << 8 | k) < 0x09FFFFDC and u32(info(t << 8 | k) + 0x1C) == SUBMARINE)})
    home = repack.home(CFRU_DYE_PERSON_SITE)
    hooks = [h for h in pa.fr_hooks([PLAYERART_HOMES[k] for k in (0, 1, 3, 3, 2)], lambda a: bytes(rom[a - ROM_BASE:a - ROM_BASE + 8]))
             if h[2] not in ("CMA_MugPal", "CMA_MugGfx")]
    varget = pa.FR["CMA_VARGET"] | 1
    defs = dict(pa.FR, CMA_FLAG=0x18F8, CMA_VAR=0x51FC, CMA_FRONTS=ROM_BASE + CM_SPRITE_PTRS_FILE_OFF, CMA_GFXID_T="u16", CMA_BACKPALS_OLD=0x08A6E514,
                CMA_INFO_OLD="@info", CMA_CUSTOM_OLD=syms["CharacterMode_CustomAvatarGfx"] & ~1, CMA_BACK_OLD="@back", CMA_LCP_OLD="@lcp", CMA_DPT_OLD="@dpt",
                CMA_DYEPICTURE_OLD="@dye", CMA_DYE_OLD=CFRU_DYE, CMA_PICPAL=CARD_PAL, CMA_PLTT=0x020371F8, CMA_PALTABLE=pal_table, CMA_WORN_WALK=0x4054,
                CMA_SETCOLOURS=PATCH_PALETTE, CMA_DYETAG=DYE_TAG, CMA_OBJECTS=0x02036E38, CMA_AVATAR=0x02037078,
                CMA_WORN_KEEP=",".join(map(hex, keep)), CMA_CREDITS_JUMP=CREDITS_DETOUR, CMA_CREDITS_BACK=CREDITS_BACK,
                **dict(pa.fr_credits(unbound_ow_player.FRAME_MAP), CMA_CREDPAL_M=0x08EF1848, CMA_CREDPAL_F=0x08EF0850))
    unit = pa.Unit(rom, dict(
        fam="fr", names=names, offered=[c["character"] for c in chars if not c.get("hidden")], windows=repack.sorted_windows(), out=BUILD, stem="unbound-cm",
        defs=defs, states=pa.fr_states(vsbike=True), labels=pa.FR_LABELS + ["vsbike"], gfx_info=info, own=own, packed=dict(repack=repack), code_room=0x1C00,
        walk=[info(g) if g else 0 for g in walk_ids], walk_ids=walk_ids, walk_frames=unbound_ow_player.FRAME_MAP, pal_table=pal_table,
        shape32=struct.unpack_from("<II", rom, bike + 0x10), backs="tiles", call_original=dict(pa.FR_CALLS, info=CFRU_INFO, dye=CFRU_DYEPICTURE),
        hooks=hooks + [("jump", CFRU_INFO, "CMA_GetObjectEventGraphicsInfo", None), ("word", CFRU_CUSTOM_WORD, syms["CharacterMode_CustomAvatarGfx"] | 1, "CMA_CustomGraphicsId"),
                       ("jump", CFRU_DYEPICTURE, "CMA_DyePicture", None), ("call", home, "CMA_DyePerson", [(CFRU_DYE_PERSON_SITE, CFRU_DYE)], b"\xFF" * 8, 4),
                       ("call", PLAYERART_HOMES[4], "CMA_PicPal", [(CARD_PAL_SITE, CARD_PAL)], bytes(base[PLAYERART_HOMES[4] - ROM_BASE:][:8])),
                       ("call", SET_GRAPHICS_SKIP + 2, "CMA_PlayerColours", [(SET_GRAPHICS_LOAD, PATCH_PALETTE)], bytes(base[SET_GRAPHICS_SKIP + 2 - ROM_BASE:][:8])),
                       ("word", MUG_GFX_POOL, pa.FR["CMA_MUGGFX"] | 1, "CMA_MugGfx"), ("word", MUG_LZ_POOL, pa.FR["CMA_LZWRAM"] | 1, "CMA_MugPalRaw"),
                       ("word", CREDITS_WORD, CREDITS_DETOUR, "CMA_CreditsDetour")]
              + [("word", a, varget, sym) for sym, a in CFRU_VARGET_WORDS.items()]))
    # ObjectEventSetGraphicsId, 0x0805F08E-0x0805F09D: "palette 0? then load its colours", made dead by CFRU (a branch over it). Now: go to the
    # call, which goes to us through a stub in the dead bytes between (test: run_ow_sprite_test.sh, the hero gets out of his bed)
    assert rom[0x5F092:0x5F094] == bytes.fromhex("04e0"), "the colours of palette 0 are loaded again"
    unit.patch(SET_GRAPHICS_SKIP, bytes.fromhex("0840"), bytes.fromhex("04e0"), "to the call of CMA_PlayerColours")
    rep = unit.install()
    with open(os.path.join(BUILD, "unbound-cm.json"), "w") as f:
        json.dump(dict(player_art=rep), f, indent=1)
    left = [s - b for _, s, b in rep["windows"]]
    print(f"player art: {rep['characters']} characters, {len(own)} of them in Unbound's own costumes; code {rep['code_size']} B; "
          f"{repack.report['pictures']} pictures packed, {sum(b for _, _, b in rep['windows'])} B used, {sum(left)} B left (largest piece {max(left)})")


def verify_disasm(raw, vma, expect_mnemonics):
    """Round-trip the patched bytes through objdump and check mnemonics."""
    tmp = os.path.join(BUILD, "_verify.bin")
    with open(tmp, "wb") as f:
        f.write(raw)
    out = subprocess.run(
        ["arm-none-eabi-objdump", "-D", "-b", "binary", "-m", "armv4t",
         "-M", "force-thumb", f"--adjust-vma={vma:#x}", tmp],
        check=True, capture_output=True, text=True).stdout
    lines = [l for l in out.splitlines() if ":\t" in l]
    for want, line in zip(expect_mnemonics, lines):
        assert f"\t{want}" in line, f"patched site mismatch: wanted {want} in {line!r}"
    print(f"  verified disasm @{vma:#x}:")
    for line in lines[:len(expect_mnemonics)]:
        print(f"    {line.strip()}")
    os.remove(tmp)


if __name__ == "__main__":
    main()
