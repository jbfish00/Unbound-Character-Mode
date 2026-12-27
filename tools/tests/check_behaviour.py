#!/usr/bin/env python3
"""Behaviour cards, CFRU binaries (Radical Red, Unbound): compiled-ROM checker, 2026-11-26.

Master copy: game_plans/move_ability_best_2026-11-22/behaviour_all/gba/check_behaviour_cfru.py; each repo keeps a copy as
tools/tests/check_behaviour.py. It reads the built ROM (not the card file) and decodes what each card does:
  1. bpatch.verify: every card edit reads "to" in the shipped ROM and "from" in the CM_NO_BEHAVIOUR control, and the two
     ROMs differ nowhere else;
  2. one decoder per card, written against the instructions/data themselves (a move list parsed through its literals, a
     script followed through its goto, a branch target computed from its encoding);
  3. controls: the control ROM must fail every decoder; one tamper per decoder must fail that decoder; a pass with zero
     decoders is a failure (pinned count).
usage: check_behaviour.py [shipped.gba] [control.gba]   (defaults: this repo's build/ outputs)
"""
import sys, os, json, struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import bpatch  # noqa: E402

GBA = 0x08000000
CARDS = bpatch.load(ROOT / "tools" / "character_mode" / "behaviour_cards.json")
HACK = CARDS["hack"]
OUT = {"radicalred": ("radicalred_cm.gba", "radicalred_cm_nobeh.gba"), "unbound": ("unbound-cm.gba", "unbound-cm_nobeh.gba")}
EXPECT = {"radicalred": 21, "unbound": 31}
G_BATTLE_MOVE_DAMAGE = 0x02023D50


def u8(r, a): return r[a - GBA]
def u16(r, a): return struct.unpack_from("<H", r, a - GBA)[0]
def u32(r, a): return struct.unpack_from("<I", r, a - GBA)[0]


def b_target(r, a):
    h = u16(r, a)
    assert (h & 0xF800) == 0xE000, "not a b.n at %#x" % a
    off = (h & 0x7FF) << 1
    if off & 0x800:
        off -= 0x1000
    return a + 4 + off


def movelist(r, a, limit=64):
    out = []
    while len(out) < limit:
        v = u16(r, a + 2 * len(out))
        if v == 0xFEFE:
            return out
        out.append(v)
    raise AssertionError("no 0xFEFE terminator at %#x" % a)


# ---------------------------------------------------------------- Unbound -------------------------------------------
UB_FLAGS = 0x08A7E266


def ub_bit(r, move, bit):
    return (u8(r, UB_FLAGS + 7 * move + bit // 8) >> (bit % 8)) & 1


def ub_checks():
    c = {}
    c["Double-Edge (Gen I)"] = lambda r: ub_bit(r, 0x26, 39) == 1 and ub_bit(r, 0x26, 40) == 0 and ub_bit(r, 0x26, 41) == 0
    for n, m in (("Astonish (Gen III)", 0x136), ("Extrasensory (Gen III)", 0x146), ("Needle Arm (Gen III)", 0x12E),
                 ("Phantom Force (Gen VI)", 0x1E9)):
        c[n] = (lambda m: lambda r: ub_bit(r, m, 30) == 1)(m)
    # MoveIgnoresSubstitutes: the sound-bit test's bmi is gone, the Infiltrator compare still follows
    c["Substitute (Gen II-V)"] = lambda r: u16(r, 0x089C044E) == 0x06A0 and u16(r, 0x089C0450) == 0x46C0 \
        and u16(r, 0x089C0452) == 0x2966
    c["Protect / Detect / Endure (Gen IV)"] = lambda r: u16(r, 0x089ED314) == 0x2B03 and u16(r, 0x089ED3A6) == 0x2202 \
        and u16(r, 0x089ED3AA) == 0x4351
    c["Parental Bond (Gen VI)"] = lambda r: u16(r, 0x089D27EA) == 0x2B20 and u16(r, 0x089D27EE) == 0x086D
    c["High Jump Kick / Jump Kick (Gen I)"] = lambda r: crash_ok(r, 0x089684EA)
    c["Intimidate (Gen VII)"] = lambda r: u32(r, 0x089A96C8) == 0x47702000
    round2(c, "unbound")
    round3(c, "unbound")
    round4(c, "unbound")
    round5(c, "unbound")
    return c


# ---------------------------------------------------------------- Radical Red ---------------------------------------
def rr_checks():
    c = {}
    lits33 = (0x09073BF8, 0x09081058, 0x090CB5B8)

    def double_edge(r):
        ok = True
        for l in lits33:
            r25, r33 = movelist(r, u32(r, l - 4)), movelist(r, u32(r, l))
            ok &= 0x26 in r25 and 0x26 not in r33 and 0x24 in r25 and 0x169 in r33
        return ok
    c["Double-Edge (Gen I)"] = double_edge

    def minimize(r):
        want = {0x136, 0x146, 0x12E, 0x1E9, 0x17, 0x22}
        return all(want <= set(movelist(r, u32(r, l))) for l in (0x09060C14, 0x090866E0))
    c["Astonish (Gen III)"] = minimize
    c["Substitute (Gen II-V)"] = lambda r: u16(r, 0x09074678) == 0x2800 and u16(r, 0x0907467A) == 0x46C0 \
        and u16(r, 0x0907467C) == 0x2D66
    c["Protect / Detect / Endure (Gen IV)"] = lambda r: u16(r, 0x0909F9BC) == 0x2B03 and u16(r, 0x0909FA66) == 0x2202 \
        and u16(r, 0x0909FA6A) == 0x4351

    def ate(r):
        t = b_target(r, 0x0908558A)              # after `bl AbilityCanChangeTypeAndBoost`
        if not (u16(r, t) == 0x2800 and (u16(r, t + 2) & 0xFF00) == 0xD100):
            return False
        hit = t + 2 + 4 + (((u16(r, t + 2) & 0xFF) ^ 0x80) - 0x80) * 2  # bne target (the bne is at t+2)
        return u16(r, hit) == 0x230D                                  # movs r3,#13 -> x13/10
    c["Aerilate / Pixilate / Refrigerate (Gen VI)"] = ate
    c["Parental Bond (Gen VI)"] = lambda r: u16(r, 0x09086A80) == 0x2B20 and u16(r, 0x09086AC8) == 0x085B
    c["High Jump Kick / Jump Kick (Gen I)"] = lambda r: crash_ok(r, 0x09004429)
    c["Gale Wings (Gen VI)"] = lambda r: u16(r, 0x0906F084) == 0x429A and u16(r, 0x0906F086) == 0x46C0 \
        and u16(r, 0x0906F122) == 0x4287 and u16(r, 0x0906F124) == 0x46C0
    round2(c, "radicalred")
    round3(c, "radicalred")
    round4(c, "radicalred")
    return c


# ---------------------------------------------------------------- round 2 (both) -----------------------------------
R2 = {"unbound": dict(heal=(0x089EFBBC, 0x089EFC0E, 0x089EFC5E), leaf=0x089EDB42, ps=0x0896964D, db=0x089EF96A,
                      dis=0x089EAFBC),
      "radicalred": dict(heal=(0x090A20C2, 0x090A2116, 0x090A2166), leaf=0x090A0284, ps=0x090056FD, db=0x090A1E8A,
                         dis=0x0909D8E4)}


def round2(c, h):
    a = R2[h]
    # healpartystatus: each `cmp rX,#43 (Soundproof)` is followed by a nop instead of the beq that skips the cure
    c["Heal Bell / Soundproof (Gen V)"] = lambda r: all((u16(r, x) & 0xF8FF) == 0x282B and u16(r, x + 2) == 0x46C0
                                                        for x in a["heal"])
    # trysetrest: `cmp #203` no longer branches; the next compare (#231) and its default arm follow
    c["Leaf Guard (Gen IV)"] = lambda r: (u16(r, a["leaf"]) & 0xF8FF) == 0x28CB and u16(r, a["leaf"] + 2) == 0x46C0 \
        and (u16(r, a["leaf"] + 4) & 0xF8FF) == 0x28E7
    # CheckPartingShotFail: jumpifbyte EQUALS ANIM_TARGETS_HIT <v> BS_MOVE_END with v outside {0, 1}
    c["Parting Shot (Gen VI)"] = lambda r: r[a["ps"] - GBA:a["ps"] + 6 - GBA] == bytes.fromhex("2900dd3f0202") \
        and u8(r, a["ps"] + 6) not in (0, 1) and u8(r, a["ps"] + 11) == 0x2E
    # setdestinybond: after `cmp r3,#0` an unconditional branch to the arm that sets the counter (movs r3,#2)
    c["Destiny Bond (Gen III-VI)"] = lambda r: u16(r, a["db"]) == 0x2B00 and (u16(r, a["db"] + 2) & 0xF800) == 0xE000 \
        and u16(r, b_target(r, a["db"] + 2)) == 0x2302
    # datahpupdate Disguise arm: the HP/8 shift is a movs rD,#0
    c["Disguise (Gen VII)"] = lambda r: (u16(r, a["dis"]) & 0xF8FF) == 0x2014 and u16(r, a["dis"] + 2) in (0x2000, 0x2300)


# ---------------------------------------------------------------- round 3 (both, 2026-12-09) ----------------------
RANDOM = 0x08044EC9
R3 = {"unbound": dict(dis=0x089EF316, enc=0x089EF466, tau=0x089F1368, sw=(0x08969E18, 0x08969DDF), sun=(0x089F0BF4, 0x089F0BCE),
                      maxhp=0x089BF6B9, flail=(0x089D1278, (0x089D129A, 0x089D12A2, 0x089D12AA, 0x089D12B0)),
                      moody=(0x089A7106, 0x089A7124, 0x089A7154, 0x089A7172, 0x089A71B0)),
      "radicalred": dict(dis=0x090A18A4, enc=0x090A196E, tau=0x090A38F8, sw=(0x09005F2B, 0x09005EF2), sun=(0x090A3182, 0x090A315C),
                         maxhp=0x090739F9, flail=(0x09084DD2, (0x09084DF2, 0x09084DF8, 0x09084DFC, 0x09084E00)), moody=None)}


def bl_target(r, a):
    h1, h2 = u16(r, a), u16(r, a + 2)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xF800) != 0xF800:
        return None
    off = ((h1 & 0x7FF) << 12) | ((h2 & 0x7FF) << 1)
    if off & 0x400000:
        off -= 0x800000
    return a + 4 + off


def ldr_lit(r, a):
    h = u16(r, a)
    if (h & 0xF800) != 0x4800:
        return None
    return u32(r, ((a + 4) & ~3) + (h & 0xFF) * 4)


def timer_ok(r, site, n, lo, store):
    """site is `bl H`; H calls Random (its literal), scales to 0..n-1 (movs r1,#n; muls; lsrs #16), adds lo, packs both
    nibbles, and either stores [r3,#3] or (Encore) leaves the byte in r3 for the caller's own strb."""
    h = bl_target(r, site)
    if h is None or not (GBA <= h < GBA + len(r)):
        return False
    body = [u16(r, h + 2 * k) for k in range(14)]
    return ldr_lit(r, h + 2) == RANDOM and 0x2100 | n in body and 0x3000 | lo in body and 0x0C00 in body \
        and (0x70DA in body if store else 0x3405 in body)


def round3(c, h):
    a = R3[h]
    c["Disable (Gen IV)"] = lambda r: timer_ok(r, a["dis"], 4, 4, True)
    c["Encore (Gen IV)"] = lambda r: timer_ok(r, a["enc"], 5, 4, False) and u16(r, a["enc"] + 8) == 0x718B
    c["Taunt (Gen IV)"] = lambda r: timer_ok(r, a["tau"], 3, 4, True)
    # Swallow's last goto lands on StockpileWearOff (callasm RemoveStockpileBoosts), not on the stat-lowering compare
    c["Swallow (Gen III)"] = lambda r: u8(r, a["sw"][0]) == 0x28 and u32(r, a["sw"][0] + 1) == a["sw"][1] \
        and u8(r, a["sw"][1]) == 0xF8

    def sun(r):
        s = bl_target(r, a["sun"][0])
        return s is not None and u16(r, s) == 0x7830 and ldr_lit(r, s + 2) == a["maxhp"] and ldr_lit(r, s + 8) == a["sun"][1] | 1
    c["Moonlight / Morning Sun / Synthesis (Gen II)"] = sun

    if a["moody"]:
        c["Moody (Gen V-VII)"] = lambda r: all(u16(r, x) == 0x2108 for x in a["moody"])


# ---------------------------------------------------------------- round 4 (both, 2026-12-11, Server Admin) ------------
# Natives (no edit, read 2026-12-11): Rapid Spin +1 Speed (rapidspinfree else-arm sets MOVE_EFFECT 0x51), Teleport (trainer
# battle -> switch), Healing Wish / Lunar Dance (switch-in tests hp != maxHP || status1 before using the wish), and in
# Radical Red Explosion / Self-Destruct (OLD_EXPLOSION_BOOST: 0x09085DAC halves Defense for moves 120 / 153).
R4 = {"unbound": dict(sh=(0x08A0A846, 0x08A0A78C, 0x08A0A918), ap=(0x089A84C0, 0x089A58A0, 7), ex=0x089D21BA),
      "radicalred": dict(sh=(0x090BD0FE, 0x090BD06A, 0x090BD1B4), ap=(0x0905E8C2, 0x0905BFAC, 6), ex=None)}


def flail_native(r, h):
    """Flail / Reversal keep the hack's own HP bands (user 2026-12-21: the Gen IV bands card was undone, it was a slight
    nerf): power index = 48 * HP / max HP, bands <= 4 / 9 / 16 / 32."""
    mul, cmps = R3[h]["flail"]
    return u16(r, mul) == 0x2230 and [u16(r, x) for x in cmps] == [0x2804, 0x2809, 0x2810, 0x2820]


def round4(c, h):
    a = R4[h]
    # SetMoveEffect item-steal arms: arm 1's `bne fail` after the hp test is an unconditional b to the fail label; arm 2's
    # `beq ok` after the hp test is a nop (falls into `b fail`) -> a fainted Sticky Hold holder keeps its item (Gen III-IV)
    c["Sticky Hold (Gen III-IV)"] = lambda r: (u16(r, a["sh"][0]) & 0xF800) == 0xE000 and b_target(r, a["sh"][0]) == a["sh"][1] \
        and u16(r, a["sh"][2]) == 0x46C0 and u16(r, a["sh"][2] - 2) == 0x2B00 and u16(r, a["sh"][2] + 2) & 0xF800 == 0xE000

    def anger(r):
        # ON-HIT arm: the TOOK_DAMAGE fail is `bl S`, S = gBattleMons[bank].status2 & STATUS2_SUBSTITUTE ? return : break
        site, brk, bank = a["ap"]
        s = bl_target(r, site)
        if s is None or not (GBA <= s < GBA + len(r)):
            return False
        body = [u16(r, s + 2 * k) for k in range(10)]
        return ldr_lit(r, s) == 0x02023BE4 and body[1] == 0x2158 and body[2] == (0x4340 | bank << 3 | 1) \
            and 0x6D00 in body and 0x01C0 in body and any(ldr_lit(r, s + 2 * k) == brk | 1 for k in range(10)) \
            and 0x4700 in body and 0x4770 in body
    c["Anger Point (Gen IV)"] = anger
    if a["ex"]:
        def explosion(r):
            # CalculateBaseDamage join after the weather boosts: `bl S`; S halves Defense [sp,#28] (min 1) for moves 120 / 153,
            # then redoes the replaced `ldrb r3,[r4,#17]; cmp r3,#141` and returns with the flags for the caller's beq
            s = bl_target(r, a["ex"])
            if s is None or not (GBA <= s < GBA + len(r)):
                return False
            body = [u16(r, s + 2 * k) for k in range(13)]
            return body[0] == 0x9B04 and body[1] == 0x2B78 and body[3] == 0x2B99 and body[5] == 0x9B07 and body[6] == 0x085B \
                and body[9] == 0x9307 and body[10:13] == [0x7C63, 0x2B8D, 0x4770] and u16(r, a["ex"] + 4) == 0xD029
        c["Explosion / Self-Destruct (Gen IV)"] = explosion


# ---------------------------------------------------------------- round 5 (2026-12-21) -------------------------------------
# Magic Guard, Gen IV (design GEN5.md:126): never fully paralysed, Toxic Spikes do not poison it. Poison / burn moves still do.
R5 = {"unbound": dict(para=0x089ABA88, tspk=0x08A0EB1A, ptail=0x089ACE55, ttail=0x089C2335, thrash=0x089CC0BC, expl_tbl=0x089A0608, brick=0x08A0A67A,
                illum_calls=(0x08A0C6A8, 0x08A0CB54, 0x08A332A2, 0x08A33332, 0x08A333B0, 0x08A3341C, 0x08A33490, 0x08A33504, 0x08A33594), illum_acc=0x089A9DC0)}


def _magic_guard_stub(r, site, tail, para):
    """site is `bl S`; S reads gBattleMons[bank].ability (0x02023BE4 + 0x58*bank + 0x20), cmp #98 (Magic Guard), returns
    0 / 1 for a Magic Guard bank, else bx's to the original callee `tail`."""
    s = bl_target(r, site)
    if s is None or not (GBA <= s < GBA + len(r)):
        return False
    lits = [u32(r, s + 2 * k) for k in range(0, 30)]
    body = [u16(r, s + 2 * k) for k in range(0, 18)]
    return (0x2B62 in body or 0x2862 in body) and 0x02023C04 in lits and tail in lits and (0x2001 in body if para else 0x2000 in body)


def round5(c, h):
    a = R5[h]

    def thrash(r):
        # atk49 FATIGUE: `lsls r1,r3,#19; bpl` -> `bl S`; S: tests MULTIPLETURNS, gCurrentMove == 37 (Thrash), a failed move
        # (gMoveResultFlags & 0x29 / hitmarker bit 19) and falls back to the original arms 0x089CC0C1 (confuse) / 0x089CC131
        s = bl_target(r, a["thrash"])
        if s is None or not (GBA <= s < GBA + len(r)):
            return False
        body = [u16(r, s + 2 * k) for k in range(20)]
        lits = [u32(r, s + 2 * k) for k in range(20, 40)]
        return body[0] == 0xB410 and body[1] == 0x04D9 and 0x2925 in body and 0x2429 in body and 0x0309 in body \
            and 0x02023D4A in lits and 0x02023DCC in lits and 0x02023DD0 in lits and 0x089CC0C1 in lits and 0x089CC131 in lits
    c["Thrash (Gen III)"] = thrash

    def brick(r):
        # seteffectwithchance chance-path gate: `movs r3,#41; ands r0,r3` -> `bl S`; S reloads the effect byte, picks mask 0x21 for 0x3F
        s = bl_target(r, a["brick"])
        if s is None or not (GBA <= s < GBA + len(r)):
            return False
        return [u16(r, s + 2 * k) for k in range(8)] == [0x78E3, 0x2B3F, 0xD001, 0x2329, 0xE000, 0x2321, 0x4018, 0x4770] \
            and u16(r, a["brick"] + 4) == 0xD101
    c["Brick Break (Gen III)"] = brick

    def illuminate(r):
        # (a) every caller of the ability-protects-this-stat helper 0x089A96FC now calls ONE wrapper: Illuminate (35) blocks only
        # stat 6 (accuracy), else bx to the helper; (b) the accuracy calc's Keen Eye `cmp r1,#51; bne` -> a stub that also accepts 35
        stubs = {bl_target(r, c) for c in a["illum_calls"]}
        if len(stubs) != 1 or None in stubs:
            return False
        sa = stubs.pop()
        if [u16(r, sa + 2 * k) for k in range(8)] != [0x2823, 0xD103, 0x3906, 0x4248, 0x4148, 0x4770, 0x4A00, 0x4710] \
                or u32(r, sa + 16) != 0x089A96FD:
            return False
        sb = bl_target(r, a["illum_acc"])
        if sb is None or not (GBA <= sb < GBA + len(r)):
            return False
        return [u16(r, sb + 2 * k) for k in range(7)] == [0x2933, 0xD003, 0x2923, 0xD001, 0x4901, 0x4708, 0x4770] \
            and u32(r, sb + 16) == 0x089A9DC9
    c["Illuminate (Gen IX)"] = illuminate

    def explsub(r):
        # move-effect table [7] -> script: attackcanceler attackstring ppreduce faintifabilitynotdamp; jumpifsecondarystatus TARGET
        # SUBSTITUTE SUB; the ORIGINAL tail (setuserhptozero..goto hit); SUB: accuracycheck, the copied hit body, a surviving
        # Substitute -> setuserhptozero then the shared tail 0x081D694A, a broken one -> the tail directly
        t = u32(r, a["expl_tbl"])
        if not (GBA <= t < GBA + len(r)) or r[t - GBA:t - GBA + 10] != bytes.fromhex("000203781d000000000 1".replace(" ", "")):
            return False
        sub = u32(r, t + 10)
        orig = r[t + 14 - GBA:t + 34 - GBA]
        hit = r[0x081D6930 - GBA:0x081D694A - GBA]
        ok = orig.hex() == "793ae3002a7b9608015e691d08000028 30691d08".replace(" ", "")
        ok = ok and sub == t + 34 and r[sub - GBA] == 0x01 and r[sub + 7 - GBA:sub + 33 - GBA] == hit
        faint = u32(r, sub + 33 + 6)
        ok = ok and r[sub + 33 - GBA] == 0x1D and r[sub + 43 - GBA] == 0x28 and u32(r, sub + 44) == 0x081D694A
        return ok and r[faint - GBA:faint - GBA + 3] == b"\x79\x3a\x28" and u32(r, faint + 3) == 0x081D694A
    c["Explosion / Self-Destruct (Gen I): Substitute"] = explsub
    def trap(r):
        # one shared IsTrappedByAbility 0x089A97C4 (no Ghost / Shed Shell exit, no Shadow Tag self test); the party menu, the AI
        # escape check and RUN each still reach their ability checks for a Ghost, then free it of everything else
        want = {0x08A0E098: ([0x2800, 0xD000, 0x4770, 0x2300], 0x08A0E0C1), 0x08A2E0F2: ([0x2800, 0xD112, 0x2E00, 0xD10C, 0xB500], 0x08A2E13F),
                0x08A2E172: ([0xB500, 0x0020], None), 0x089DD2EE: ([0xB500, 0x7828, 0x2107], 0x089DD2A1)}
        for site, (head, lit) in want.items():
            s_ = bl_target(r, site)
            if s_ is None or not (GBA <= s_ < GBA + len(r) - 64) or [u16(r, s_ + 2 * k) for k in range(len(head))] != head:
                return False
            if lit and lit not in [u32(r, s_ + 2 * k) for k in range(30)]:
                return False
        f_ = bl_target(r, 0x08A2E172)
        return u32(r, 0x089A97CA) == 0x46C02001 and u16(r, 0x089A97EE) == 0x2001 and u32(r, 0x089DD2D8) == 0x46C02400 \
            and bl_target(r, f_ + 4) == 0x089C113C and bl_target(r, f_ + 12) == 0x089C1394
    c["Arena Trap / Magnet Pull / Shadow Tag (Gen III)"] = trap
    c["Magic Guard (Gen IV): no full paralysis"] = lambda r: _magic_guard_stub(r, a["para"], a["ptail"], True) \
        and u16(r, a["para"] - 2) == 0x4b3f  # the ldr r3,[pc] feeding the Random thunk is untouched
    c["Magic Guard (Gen IV): Toxic Spikes do not poison"] = lambda r: _magic_guard_stub(r, a["tspk"], a["ttail"], False) \
        and u16(r, a["tspk"] - 2) == 0x21ff


def crash_ok(r, site):
    """HighJumpKickMiss: `goto S` where S = setword gBattleMoveDamage 1; goto site+5 (graphicalhpupdate attacker)."""
    if u8(r, site) != 0x28:
        return False
    s = u32(r, site + 1)
    if not (GBA <= s < GBA + len(r)):
        return False
    return u8(r, s) == 0xFA and u32(r, s + 1) == G_BATTLE_MOVE_DAMAGE and u32(r, s + 5) == 1 \
        and u8(r, s + 9) == 0x28 and u32(r, s + 10) == site + 5 and r[site + 5 - GBA:site + 7 - GBA] == b"\x0b\x01"


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    ship_n, ctl_n = OUT[HACK]
    nosolo = {"radicalred": "radicalred_cm_nosolo.gba", "unbound": "unbound-cm_nosolo.gba"}[HACK]
    if not a and (ROOT / "build" / "solo_report.json").exists() and (ROOT / "build" / nosolo).exists():
        ship_n = nosolo     # Solo Mode is the newest tier; check_solo.py pins shipping vs this build
    import check_solo                       # the character on every screen (2026-12-26) is newer than every card: off
    shipped = check_solo.playerart_off(Path(a[0] if a else ROOT / "build" / ship_n).read_bytes())
    r3 = dict(CARDS, edits=[e for e in CARDS["edits"] if e.get("round") in (3, 4, 5)])   # rounds 3-5 are newer than Solo
    r4 = dict(CARDS, edits=[e for e in CARDS["edits"] if e.get("round") in (4, 5)])   # CM_NO_BEH4 also drops round 5
    fails = []
    if not a and ship_n == nosolo:
        # round 3 (2026-12-10) is newer than Solo: the CM_NO_SOLO build drops it. Check it as shipping vs CM_NO_BEH3 (the
        # previous release): the two differ in exactly the round-3 bytes. Then put round 3 on the Solo-off view.
        full = bytes(check_solo.playerart_off((ROOT / "build" / OUT[HACK][0]).read_bytes()))
        nb3 = (ROOT / "build" / OUT[HACK][0].replace(".gba", "_nobeh3.gba")).read_bytes()
        bad3 = bpatch.verify(full, nb3, r3)
        print(("PASS" if not bad3 else "FAIL"), "rounds 3+4: shipping vs CM_NO_BEH3 differ in exactly their %d edits" % len(r3["edits"]))
        fails += bad3[:5]
        # round 4 (2026-12-11): shipping vs CM_NO_BEH4 (the round-3 release) differ in exactly the round-4 edits
        nb4 = (ROOT / "build" / OUT[HACK][0].replace(".gba", "_nobeh4.gba")).read_bytes()
        bad4 = bpatch.verify(full, nb4, r4)
        print(("PASS" if not bad4 else "FAIL"), "round 4: shipping vs CM_NO_BEH4 differ in exactly its %d edits" % len(r4["edits"]))
        fails += bad4[:5]
        if not r4["edits"]:
            fails.append("round 4 has no edits")
        # round 5 (2026-12-21): shipping vs CM_NO_BEH5 (the round-4 release) differ in exactly the round-5 edits
        r5 = dict(CARDS, edits=[e for e in CARDS["edits"] if e.get("round") == 5])
        nb5 = (ROOT / "build" / OUT[HACK][0].replace(".gba", "_nobeh5.gba")).read_bytes()
        bad5 = bpatch.verify(full, nb5, r5)
        print(("PASS" if not bad5 else "FAIL"), "round 5: shipping vs CM_NO_BEH5 differ in exactly its %d edits" % len(r5["edits"]))
        fails += bad5[:5]
        if not r5["edits"]:
            fails.append("round 5 has no edits")
        bpatch.apply(shipped, r3)
    sys.path.insert(0, str(ROOT.parent / "cfru-kit" / "tools"))   # Pokemon Legacy (2026-11-28): check the Legacy-off view
    import cfru_legacy
    shipped = cfru_legacy.legacy_off_view(shipped, HACK, ROOT)
    control = bytearray(Path(a[1] if len(a) > 1 else ROOT / "build" / ctl_n).read_bytes())
    checks = ub_checks() if HACK == "unbound" else rr_checks()
    bad = bpatch.verify(shipped, control, CARDS)
    print(("PASS" if not bad else "FAIL"), "bpatch.verify: %d edits, shipped vs control" % len(CARDS["edits"]))
    fails += bad[:5]
    card_names = []
    for e in CARDS["edits"]:
        if e["card"] not in card_names:
            card_names.append(e["card"])
    for n in card_names:
        if n not in checks:
            fails.append("card %s has no decoder" % n)
    for n, f in checks.items():
        ok = bool(f(shipped))
        print(("PASS" if ok else "FAIL"), n)
        if not ok:
            fails.append(n)
    # controls
    ctl_bad = [n for n, f in checks.items() if f(control)]
    print("control (CM_NO_BEHAVIOUR) fails every decoder: %d/%d" % (len(checks) - len(ctl_bad), len(checks)))
    if ctl_bad:
        fails.append("control passes " + ", ".join(ctl_bad))
    tam = 0
    for n, f in checks.items():
        edits = [e for e in CARDS["edits"] if e["card"] == n] or [e for e in CARDS["edits"] if n.split(" (")[0] in e["card"]]
        caught = False
        for e in edits:                                   # tamper: restore one edit's first CHANGED byte from the control
            f_, t_ = bytes.fromhex(e["from"]), bytes.fromhex(e["to"])
            o = int(e["addr"], 16) - GBA + next(k for k in range(len(f_)) if f_[k] != t_[k])
            t = bytearray(shipped)
            t[o] = control[o]
            if not f(t):
                caught = True
                break
        tam += caught
        if not caught:
            fails.append("tamper of %s not caught" % n)
    print("tampers caught: %d/%d" % (tam, len(checks)))
    if len(checks) != EXPECT[HACK]:
        fails.append("decoder count %d, want %d" % (len(checks), EXPECT[HACK]))
    print("decoders %d (want %d)" % (len(checks), EXPECT[HACK]))
    # native pin, one tamper per site: the undone card's own bytes must fail it
    mul, cmps = R3[HACK]["flail"]
    old = [(mul, 0x40)] + list(zip(cmps, (5, 12, 21, 42)))
    caught = 0
    for x, v in old:
        t = bytearray(shipped); t[x - GBA] = v
        caught += not flail_native(t, HACK)
    ok = flail_native(shipped, HACK) and flail_native(control, HACK) and caught == len(old) == 5
    print(("PASS" if ok else "FAIL"), "native pin: Flail / Reversal keep the hack's own HP bands (tampers caught %d/5)" % caught)
    if not ok:
        fails.append("Flail / Reversal native pin")
    if HACK == "unbound":
        # native, no edit: Howl's Gen VIII partner boost = BS_010's `jumpifhalfword gCurrentMove == MOVE_HOWL (0x150) -> partner script
        # 0x08967C1F` at 0x08967BD8 (move-effect table[10] -> 0x08967BC4); pinned so a later edit can't drop it unseen.
        def howl(r):
            return r[0x08967BD8 - GBA:0x08967BE4 - GBA] == bytes.fromhex("2a004a3d02025001" "1f7c9608")
        t = bytearray(shipped); t[0x08967BDD - GBA] ^= 0xFF
        ok = howl(shipped) and not howl(t)
        print(("PASS" if ok else "FAIL"), "native pin: Howl (Gen VIII) partner boost, jumpifhalfword HOWL at 0x08967BD8 (tamper caught)")
        if not ok:
            fails.append("Howl native pin")
    print("ALL PASS" if not fails else "FAILURES: " + "; ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
