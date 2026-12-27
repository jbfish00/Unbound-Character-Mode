#!/usr/bin/env python3
"""Solo Mode static checks for the built Unbound ROM (2026-12-05; src/solo_mode.c, tools/build_patch.py solo_mode()).

usage: python3 tools/tests/check_solo.py [--rom PATH] [--tamper] [--control PATH]
Reads the BUILT ROM (never the source), build/solo_report.json (Solo symbol / table addresses) and
build/character_mode.elf (the CM shim's own symbols). Exit 0 iff every check passes and their number equals
EXPECT_CHECKS. --tamper corrupts a copy per negative control and needs at least one check to fail for each.
--control PATH: the CM_NO_SOLO build must carry none of the Solo patches.

solo_off_view(patched, orig) is what verify_artifacts.py checks the rest of the build against: the Solo bytes put back
the way the build was before Solo (the gift trampoline word and the catch-odds BL to the CM shim, the opt-in's No
branch, the vanilla words).
"""
import json, re, struct, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROM_IN = ROOT / "rom" / "Pokemon Unbound (v2.1.1.1).gba"
EXPECT_CHECKS = 14
SOLO_ADDR, SOLO_DATA, SOLO_END = 0x08B47000, 0x08B48400, 0x08B4E800
TRAMP, TRAMP_DEAD = 0x08002C0C, bytes.fromhex("03e00000380a0003")
RESET_BL, RESET_HEAP = 0x0800FD9E, 0x0804C0A4
FINISH_POOLS, FREE_RESET = (0x08966CD4, 0x0882F6A4, 0x088B6030), 0x08015A31   # Unbound's three end-of-battle tails
GMTP, GMTP_WORD = 0x089C905C, 0x089C9060
ODDS_BL, ODDS_ORIG = 0x089C8D58, bytes.fromhex("FE2D63D9")
SPECIAL, HAS_ENOUGH = 0x0815FD60 + 4 * 0x3D, 0x080A01F5
DOUBLE_SCRIPTS = (0x081A4F00, 0x081A4F83, 0x089A5405, 0x089A544E)
SEND_TO_PC = 0x08A04CB1
EGG_POOL, EGG_MEMCPY = 0x089D42A0, 0x081E5E79   # GiveEggFromDaycare's Memcpy literal (2026-12-08, eggs to the PC)
SWEEP_SPECIAL = 0x0815FD60 + 4 * 0x1AF            # gSpecials[0x1AF] = the CM sweep (trade / hatch / PC-exit tails)
FIRST_TURN_POOL, BEGIN_FIRST_TURN = 0x08013860, 0x089BB82D   # TryDoEventsBeforeFirstTurn's pool word -> CFRU (2026-12-08)
TWO_FIXUP_LITS = (0x02023BC8, 0x02023BCE, 0x02023BD6, 0x02023D70, 0x08048189)   # exec flags, party ids, positions, absent, SetHealthboxSpriteInvisible
OPTIN_NO = bytes.fromhex("2af818" "16fc510000")
GATE_REPLAY = bytes.fromhex("2b0100" "06019d01e709" "03")
VARS = (0x51E2, 0x51E5, 0x51E9)


def o(a):
    return a - 0x08000000


def u32(b, a):
    return struct.unpack_from("<I", b, o(a))[0]


def bl_target(b, site):
    h, l = struct.unpack_from("<HH", b, o(site))
    if h >> 11 != 0x1E or l >> 11 != 0x1F:
        return None
    off = ((h & 0x7FF) << 12) | ((l & 0x7FF) << 1)
    if off & 0x400000:
        off -= 0x800000
    return site + 4 + off


def bl(site, target):
    off = (target - (site + 4)) >> 1
    return struct.pack("<HH", 0xF000 | ((off >> 11) & 0x7FF), 0xF800 | (off & 0x7FF))


def report():
    return json.loads((ROOT / "build" / "solo_report.json").read_text())


def cm_syms():
    nm = subprocess.run(["arm-none-eabi-nm", str(ROOT / "build" / "character_mode.elf")], check=True,
                        capture_output=True, text=True).stdout
    return {m.group(2): int(m.group(1), 16) for m in re.finditer(r"^([0-9a-f]+) \w (\w+)$", nm, re.M)}


def optin_no(rom):
    blk = struct.unpack_from("<I", rom, 0x1E6FF2E)[0]           # the opt-in splice's call target
    for k in range(100, 221):
        a = o(blk) + k
        if rom[a] == 0x04 and bytes(rom[a + 8:a + 8 + len(GATE_REPLAY)]) == GATE_REPLAY:
            return blk + k
        if bytes(rom[a:a + 8]) == OPTIN_NO and bytes(rom[a + 8:a + 8 + len(GATE_REPLAY)]) == GATE_REPLAY:
            return blk + k
    return None


def playerart_off(rom, report="unbound-cm.json"):
    """`rom` without the character on every screen (2026-12-26, newer than everything else: every older control leaves it
    out). Its own checks: tools/tests/check_playerart.sh. Another build, or one tampered with there, comes back as it is."""
    path = ROOT / "build" / report
    if not path.exists():
        return bytearray(rom)
    r = json.loads(path.read_text())["player_art"]
    if any(bytes(rom[o(int(q["at"], 16)):][:len(q["new"]) // 2]).hex() != q["new"] for q in r["patches"]):
        return bytearray(rom)
    sys.path.insert(0, str(ROOT.parent / "RadicalRed-Character-Mode" / "tools" / "player_art"))
    import player_art as pa
    try:
        return bytearray(pa.off_view(bytes(rom), r))
    except (AssertionError, IndexError, struct.error):
        return bytearray(rom)


def solo_off_view(patched, orig):
    """The Solo patches undone (bytes the CM checkers pin). Each site is put back only while it holds Solo's own value, so
    a tamper the older checkers' negative tests plant at a shared site (the catch-odds BL, the gift trampoline word) is
    left for them to catch."""
    b = bytearray(patched)
    if bl_target(b, RESET_BL) != TRAMP or not (ROOT / "build" / "solo_report.json").exists():
        return b                                 # not a Solo build
    s = {k: int(v, 16) for k, v in report()["syms"].items()}
    cs = cm_syms()
    b[o(TRAMP):o(TRAMP) + 8] = orig[o(TRAMP):o(TRAMP) + 8]
    b[o(RESET_BL):o(RESET_BL) + 4] = orig[o(RESET_BL):o(RESET_BL) + 4]
    for fp in FINISH_POOLS:
        if u32(b, fp) == s["CM_SoloFinishBattle"]:
            b[o(fp):o(fp) + 4] = orig[o(fp):o(fp) + 4]
    if "CM_SoloBeginFirstTurn" in s and u32(b, FIRST_TURN_POOL) == s["CM_SoloBeginFirstTurn"]:
        b[o(FIRST_TURN_POOL):o(FIRST_TURN_POOL) + 4] = orig[o(FIRST_TURN_POOL):o(FIRST_TURN_POOL) + 4]
    if u32(b, SPECIAL) == s["CM_SoloHasEnoughMons"]:
        b[o(SPECIAL):o(SPECIAL) + 4] = orig[o(SPECIAL):o(SPECIAL) + 4]
    b[o(SOLO_ADDR):o(SOLO_END)] = orig[o(SOLO_ADDR):o(SOLO_END)]
    if u32(b, EGG_POOL) == s["CM_SoloEggCopy"]:
        b[o(EGG_POOL):o(EGG_POOL) + 4] = orig[o(EGG_POOL):o(EGG_POOL) + 4]
    if u32(b, SWEEP_SPECIAL) == s["CM_SoloSweep"]:
        struct.pack_into("<I", b, o(SWEEP_SPECIAL), cs["CharacterMode_SweepPartyToPC"] | 1)
    if u32(b, GMTP_WORD) == s["CM_SoloGiveGate"]:
        struct.pack_into("<I", b, o(GMTP_WORD), cs["CharacterMode_GiveMonToPlayer"] | 1)
    if bl_target(b, ODDS_BL) == s["CM_SoloCatchOddsStub"] & ~1:
        b[o(ODDS_BL):o(ODDS_BL) + 4] = bl(ODDS_BL, cs["CharacterMode_CatchOddsStub"] & ~1)
    no = optin_no(b)
    if no is not None and b[o(no)] == 0x04:
        b[o(no):o(no) + 8] = OPTIN_NO
    return b


def checks(rom, orig, rep, cs):
    out = []
    ok = lambda n, c: out.append((n, bool(c)))
    s = {k: int(v, 16) for k, v in rep["syms"].items()}
    d = {k: int(v, 16) for k, v in rep["data"].items()}
    df = {k: int(v, 16) for k, v in rep["defs"].items()}
    code = lambda f, n=0x200: bytes(rom[o(s[f] & ~1):o(s[f] & ~1) + n])
    lit = lambda v: struct.pack("<I", v & 0xFFFFFFFF)
    ok("battle start: CB2_InitBattle's ResetHeap BL -> CheckHeap+32 (base: the dead tail) = ldr r3,[pc]; bx r3 -> "
       "CM_SoloResetHeap, which calls MoveSaveBlocks_ResetHeap",
       bl_target(orig, RESET_BL) == RESET_HEAP and bytes(orig[o(TRAMP):o(TRAMP) + 8]) == TRAMP_DEAD
       and bl_target(rom, RESET_BL) == TRAMP and bytes(rom[o(TRAMP):o(TRAMP) + 4]) == bytes.fromhex("004b1847")
       and u32(rom, TRAMP + 4) == s["CM_SoloResetHeap"] and lit(RESET_HEAP | 1) in code("CM_SoloResetHeap"))
    ok("battle end: CFRU's three end-of-battle pool words (base FreeResetData_ReturnToOvOrDoEvolutions) -> "
       "CM_SoloFinishBattle, which stores and calls the original and remaps gLeveledUpInBattle",
       all(u32(orig, fp) == FREE_RESET and u32(rom, fp) == s["CM_SoloFinishBattle"] for fp in FINISH_POOLS)
       and lit(FREE_RESET) in code("CM_SoloFinishBattle", 0x220) and lit(0x03004FD4) in code("CM_SoloFinishBattle", 0x220))
    gg = code("CM_SoloGiveGate", 0x100)
    ok("gift / catch: GiveMonToPlayer's entry trampoline word -> CM_SoloGiveGate (SendMonToPC out of battle with a party, "
       "else CharacterMode_GiveMonToPlayer); base: GiveMonToPlayer's own first bytes",
       bytes(orig[o(GMTP):o(GMTP) + 8]) == bytes.fromhex("70B504001CF0CEFE")
       and bytes(rom[o(GMTP):o(GMTP) + 4]) == bytes.fromhex("00490847") and u32(rom, GMTP_WORD) == s["CM_SoloGiveGate"]
       and lit(SEND_TO_PC) in gg and lit(cs["CharacterMode_GiveMonToPlayer"] | 1) in gg)
    ok("catch odds: the odds compare (base cmp r5,#254; bls) is a BL to CM_SoloCatchOddsStub; CM_SoloCatchOdds falls back "
       "to CharacterMode_CatchOdds",
       bytes(orig[o(ODDS_BL):o(ODDS_BL) + 4]) == ODDS_ORIG and bl_target(rom, ODDS_BL) == s["CM_SoloCatchOddsStub"] & ~1
       and bl_target(rom, (s["CM_SoloCatchOddsStub"] & ~1) + 4) == s["CM_SoloCatchOdds"] & ~1
       and lit(cs["CharacterMode_CatchOdds"] | 1) in code("CM_SoloCatchOdds", 0x60))
    ft = code("CM_SoloBeginFirstTurn", 0x100)
    ok("1-vs-2: CFRU's first-turn pool word (base BattleBeginFirstTurn) -> CM_SoloBeginFirstTurn, which calls it and holds "
       "the absent-battler fix-up's addresses", u32(orig, FIRST_TURN_POOL) == BEGIN_FIRST_TURN
       and u32(rom, FIRST_TURN_POOL) == s["CM_SoloBeginFirstTurn"] and lit(BEGIN_FIRST_TURN) in ft
       and all(lit(v) in ft for v in TWO_FIXUP_LITS))
    ec = code("CM_SoloEggCopy", 0x80)
    sw = code("CM_SoloSweep", 0x400)
    ok("gifts (2026-12-08): GiveEggFromDaycare's Memcpy literal -> CM_SoloEggCopy; gSpecials[0x1AF] (base CharacterMode_SweepPartyToPC) "
       "-> CM_SoloSweep, which knows the trade tails' blob and falls back to CM_SweepPartyToPC",
       u32(orig, EGG_POOL) == EGG_MEMCPY and u32(rom, EGG_POOL) == s["CM_SoloEggCopy"] and lit(EGG_MEMCPY) in ec
       and u32(rom, SWEEP_SPECIAL) == s["CM_SoloSweep"] and u32(orig, SWEEP_SPECIAL) != s["CM_SoloSweep"]
       and (lit(df["SOLO_TRADE_TAIL_ADDR"]) in sw or lit(-df["SOLO_TRADE_TAIL_ADDR"]) in sw) and lit(df["CM_SWEEP_ADDR"]) in sw and df["SOLO_TRADE_TAIL_LEN"] > 0)
    hc = code("CM_SoloHasEnoughMons", 0x100)
    ok("gSpecials[0x3D] -> CM_SoloHasEnoughMons (calls the original; knows all four `special 0x3D` script sites, "
       "which are intact)", u32(orig, SPECIAL) == HAS_ENOUGH and u32(rom, SPECIAL) == s["CM_SoloHasEnoughMons"]
       and lit(HAS_ENOUGH) in hc and all(lit(a + 3) in hc or lit(-(a + 3)) in hc for a in DOUBLE_SCRIPTS)
       and all(bytes(rom[o(a):o(a) + 3]) == b"\x25\x3D\x00" for a in DOUBLE_SCRIPTS))
    no = optin_no(rom)
    p = d["prompt"]
    ok("opt-in: the No / cancel branch is `call <Solo prompt>; nop x3` before the replayed gate (base build: clearflag CM; "
       "setvar id 0)", no is not None and rom[o(no)] == 0x04 and u32(rom, no + 1) == p and bytes(rom[o(no) + 5:o(no) + 8]) == bytes(3))
    pb = bytes(rom[o(p):o(p) + 80])
    j = lambda pat: pb.find(pat)
    ok("Solo prompt: replays clearflag CM / setvar id 0; VAR_SOLO set -> return; yes/no on the prompt text; "
       "closemessage; callnative CM_SoloPickerOpen; waitstate",
       pb[:8] == OPTIN_NO and pb[8:13] == b"\x21" + struct.pack("<HH", VARS[0], 0) and pb[13:15] == b"\x06\x05"
       and j(b"\x0f\x00" + struct.pack("<I", d["t_prompt"]) + b"\x09\x05") >= 0
       and j(b"\x68\x23" + struct.pack("<I", s["CM_SoloPickerOpen"]) + b"\x27") >= 0)
    j1, j2 = j(b"\x21\x0d\x80\x01\x00\x06\x01"), pb.rfind(b"\x21\x0d\x80\x02\x00\x06\x01")
    t1 = struct.unpack_from("<I", pb, j1 + 7)[0] if j1 >= 0 else 0
    t2 = struct.unpack_from("<I", pb, j2 + 7)[0] if j2 >= 0 else 0
    ok("Solo prompt branches: result 1 -> givemon VAR_SOLO, Lv5, no item (15 bytes) + 'Solo Mode is on!'; result 2 -> "
       "the refusal message",
       j1 >= 0 and j2 >= 0 and p < t1 < p + 200 and p < t2 < p + 200
       and bytes(rom[o(t1):o(t1) + 15]) == b"\x79" + struct.pack("<HBH", VARS[0], 5, 0) + bytes(9)
       and rom[o(t1) + 15] == 0x0F and u32(rom, t1 + 17) == d["t_on"]
       and rom[o(t2)] == 0x0F and u32(rom, t2 + 2) == d["t_refused"])
    fam = lambda sp: struct.unpack_from("<H", rom, o(df["SOLO_FAMILY_ADDR"]) + 2 * sp)[0]
    n = df["SOLO_COUNT"]
    nums = struct.unpack_from("<%dH" % n, rom, o(df["SOLO_NUMS_ADDR"]))
    first = struct.unpack_from("<%dH" % (n + 1), rom, o(df["SOLO_FIRST_ADDR"]))
    ents = struct.unpack_from("<%dH" % first[-1], rom, o(df["SOLO_SPECIES_ADDR"]))
    li = struct.unpack_from("<%dH" % first[-1], rom, o(df["SOLO_LABIDX_ADDR"]))
    i26 = nums.index(26)
    ok("tables: families (Bulbasaur line, Pidgey apart, Raichu-Alola with Pichu, Charizard-Mega-X with Charmander), numbers "
       "1..905 in order, No. 026 = [Raichu, Raichu-Alola] (labelled), Megas not pickable, single-form numbers unlabelled",
       fam(1) == fam(2) == fam(3) != fam(16) and fam(0x3FE) == fam(172) and fam(0x366) == fam(4)
       and list(nums) == list(range(1, 906)) and ents[first[i26]:first[i26 + 1]] == (26, 0x3FE)
       and 0x366 not in ents and li[first[i26]] != 0xFFFF and li[first[0]] == 0xFFFF)
    ok("state vars: VAR_SOLO 0x51E2 + copy pointer 0x51E5 / 0x51E9 in the defines and as literals in the code",
       (df["VAR_SOLO"], df["VAR_SOLO_HI"], df["VAR_SOLO_LO"]) == VARS
       and all(lit(v) in bytes(rom[o(SOLO_ADDR):o(SOLO_ADDR) + rep["code_bytes"]]) for v in VARS))
    ok("the Solo window holds only the code + data (the rest of 0x08B47000..0x08B4E800 still blank)",
       all(x == 0xFF for x in rom[o(SOLO_ADDR) + rep["code_bytes"]:o(SOLO_DATA)])
       and all(x == 0xFF for x in rom[o(SOLO_DATA) + rep["data_bytes"]:o(SOLO_END)]))
    ns = ROOT / "build" / "unbound-cm_nosolo.gba"
    if ns.exists():
        c = ns.read_bytes()
        allowed = [(o(SOLO_ADDR), o(SOLO_END)), (o(TRAMP), o(TRAMP) + 8), (o(RESET_BL), o(RESET_BL) + 4),
                   (o(SPECIAL), o(SPECIAL) + 4), (o(FIRST_TURN_POOL), o(FIRST_TURN_POOL) + 4),
                   (o(EGG_POOL), o(EGG_POOL) + 4), (o(SWEEP_SPECIAL), o(SWEEP_SPECIAL) + 4)] + [(o(fp), o(fp) + 4) for fp in FINISH_POOLS] + [ (o(GMTP_WORD), o(GMTP_WORD) + 4),
                   (o(ODDS_BL), o(ODDS_BL) + 4)] + ([(o(no), o(no) + 8)] if no else [])
        # behaviour cards round 3 (2026-12-10) is newer than Solo: CM_NO_SOLO drops it (check_behaviour pins its edits as
        # shipping vs CM_NO_BEH3)
        import json as _j
        for _e in _j.loads((ROOT / "tools" / "character_mode" / "behaviour_cards.json").read_text())["edits"]:
            if _e.get("round") in (3, 4, 5):   # rounds 4 (2026-12-11) and 5 (2026-12-21) too
                allowed.append((o(int(_e["addr"], 16)), o(int(_e["addr"], 16)) + len(_e["to"]) // 2))
        stray = [i for i in range(len(c)) if c[i] != rom[i] and not any(x <= i < y for x, y in allowed)][:5]
        ok("the shipping ROM differs from the CM_NO_SOLO build only in Solo's bytes (window, trampoline, 2 BLs, pool word, "
           "special, gift trampoline word, the opt-in's No branch)", not stray and len(c) == len(rom))
    else:
        ok("the CM_NO_SOLO build exists (build it: CM_NO_SOLO=1 python3 tools/build_patch.py)", False)
    return out


def main():
    a = sys.argv[1:]
    rom_path = Path(a[a.index("--rom") + 1]) if "--rom" in a else ROOT / "build" / "unbound-cm.gba"
    orig = ROM_IN.read_bytes()
    if "--control" in a:
        c = Path(a[a.index("--control") + 1]).read_bytes()
        same = all(c[o(x):o(x) + 4] == orig[o(x):o(x) + 4] for x in (RESET_BL, SPECIAL, FIRST_TURN_POOL, EGG_POOL) + FINISH_POOLS) \
            and all(v == 0xFF for v in c[o(SOLO_ADDR):o(SOLO_END)]) and optin_no(c) is not None \
            and bytes(c[o(optin_no(c)):o(optin_no(c)) + 8]) == OPTIN_NO
        print(("PASS" if same else "FAIL") + " control build carries no Solo patch")
        return 0 if same else 1
    rom = playerart_off(rom_path.read_bytes())
    rep = report()
    cs = cm_syms()
    if "--tamper" not in a:
        res = checks(rom, orig, rep, cs)
        for n, k in res:
            print(("PASS " if k else "FAIL ") + n)
        bad = [n for n, k in res if not k]
        print(f"{len(res) - len(bad)}/{len(res)} checks (want {EXPECT_CHECKS})")
        return 0 if not bad and len(res) == EXPECT_CHECKS else 1
    s = {k: int(v, 16) for k, v in rep["syms"].items()}
    d = {k: int(v, 16) for k, v in rep["data"].items()}
    df = {k: int(v, 16) for k, v in rep["defs"].items()}
    rev = lambda adr, n=4: (lambda r: r.__setitem__(slice(o(adr), o(adr) + n), orig[o(adr):o(adr) + n]))
    no = optin_no(rom)
    pb = bytes(rom[o(d["prompt"]):o(d["prompt"]) + 80])
    t1 = struct.unpack_from("<I", pb, pb.find(b"\x21\x0d\x80\x01\x00\x06\x01") + 7)[0]
    tampers = {
        "ResetHeap BL restored": rev(RESET_BL),
        "trampoline target off by 4": lambda r: struct.pack_into("<I", r, o(TRAMP) + 4, s["CM_SoloResetHeap"] + 4),
        "the live battle-end pool word (0x08966CD4) restored": rev(FINISH_POOLS[0]),
        "gift trampoline word back to the CM gate": lambda r: struct.pack_into("<I", r, o(GMTP_WORD), cs["CharacterMode_GiveMonToPlayer"] | 1),
        "catch-odds BL back to the CM stub": lambda r: r.__setitem__(slice(o(ODDS_BL), o(ODDS_BL) + 4), bl(ODDS_BL, cs["CharacterMode_CatchOddsStub"] & ~1)),
        "gSpecials[0x3D] restored": rev(SPECIAL),
        "first-turn pool word restored (no 1-vs-2 fix-up)": rev(FIRST_TURN_POOL),
        "Daycare egg Memcpy literal restored (egg goes to the party)": rev(EGG_POOL),
        "gSpecials[0x1AF] back to the CM sweep (a traded-for Pokemon stays in the party)": rev(SWEEP_SPECIAL),
        "opt-in No branch restored": lambda r: r.__setitem__(slice(o(no), o(no) + 8), OPTIN_NO),
        "prompt: VAR_SOLO guard compares the wrong var": lambda r: struct.pack_into("<H", r, o(d["prompt"]) + 9, 0x51FC),
        "Raichu-Alola cut off Pichu's family": lambda r: struct.pack_into("<H", r, o(df["SOLO_FAMILY_ADDR"]) + 2 * 0x3FE, 0x3FE),
        "two numbers swapped": lambda r: r.__setitem__(slice(o(df["SOLO_NUMS_ADDR"]), o(df["SOLO_NUMS_ADDR"]) + 4),
                                                       bytes(r[o(df["SOLO_NUMS_ADDR"]) + 2:o(df["SOLO_NUMS_ADDR"]) + 4]) + bytes(r[o(df["SOLO_NUMS_ADDR"]):o(df["SOLO_NUMS_ADDR"]) + 2])),
        "givemon level 50": lambda r: r.__setitem__(o(t1) + 3, 50),
        "a stray byte in the window": lambda r: r.__setitem__(o(SOLO_END) - 16, 0),
    }
    missed = 0
    for n, f in tampers.items():
        r = bytearray(rom)
        f(r)
        try:
            caught = any(not k for _, k in checks(r, orig, rep, cs))
        except Exception:
            caught = True
        print(("caught " if caught else "MISSED ") + n)
        missed += not caught
    print(f"negative controls: {len(tampers) - missed}/{len(tampers)}")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
