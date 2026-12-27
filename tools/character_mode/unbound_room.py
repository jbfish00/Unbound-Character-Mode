"""Room for the character's pictures on every screen (2026-12-26). Unbound fills its 32 MiB: about 160 KB are left, in small
pieces. So pictures that are named by image tables only (the overworld people, the players' battle backs) are stored packed
(RadicalRed-Character-Mode/tools/player_art/packpic.py: tile lists, and a context code for the 64x64 ones); the copy routine
CMA_ProcessSpriteCopyRequests unpacks them. Nothing is lost: packpic.undo() gives the old ROM back.

A picture is packed only when every word of the ROM that points into it is an entry of a known image table. Any other word
that could be a pointer to it keeps it as it is, noise included; a word that looks like a real pointer (it names a whole picture
and has a pointer or "size, tag" beside it, or an ldr loads it) keeps what follows in the same sheet too."""
import bisect
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT.parent / "RadicalRed-Character-Mode/tools/player_art"), str(Path(__file__).resolve().parent)]
import packpic  # noqa: E402
import unbound_ow_player as ow  # noqa: E402

BASE = 0x08000000
OW_IDS = 256
BACK_TABLES = (0x08A6DF38, 0x08A6E3D8)      # image tables of the players' and partners' battle backs, 8 bytes per picture
FOLLOW = 0x1000                             # a stray word keeps this much of the sheet behind it


def u32(b, a):
    return struct.unpack_from("<I", b, a - BASE)[0]


def tables(b):
    """{(address, size): {entry addresses}} of every image table an overworld info names, and of the battle backs"""
    out, infos = {}, 0
    entry = lambda a: struct.unpack_from("<IHH", b, a - BASE)
    for t in ow.OW_TABLES:
        for k in range(OW_IDS):
            p = u32(b, t + 4 * k)
            if not BASE <= p < BASE + len(b) - 36 or p % 4:
                continue
            size, w, h = struct.unpack_from("<Hhh", b, p - BASE + 6)
            a = u32(b, p + 0x1C)
            if not BASE <= a < BASE + len(b) - 8 or a % 4 or size not in (128, 256, 512, 1024, 2048) or size != w * h // 2:
                continue
            infos += 1
            while True:
                q, n, z = entry(a)
                if not BASE <= q < BASE + len(b) - n or q % 4 or n != size or z:
                    break
                out.setdefault((q, n), set()).add(a)
                a += 8
    lo, hi = BACK_TABLES
    for a in range(lo, hi, 8):
        q, n, z = entry(a)
        assert n == 2048 and not z and BASE <= q < BASE + len(b), hex(a)
        out.setdefault((q, n), set()).add(a)
    return out, infos


def packable(b):
    """(pictures as Repack wants them, how many there were, how many stray words)"""
    import array
    pics, infos = tables(b)
    starts = sorted(pics)
    ends = packpic.ranges((a, a + n) for a, n in pics)
    s0 = [s for s, _ in ends]
    entries = {e for v in pics.values() for e in v}
    w = array.array("I")
    w.frombytes(bytes(b))
    lo, hi = ends[0][0], ends[-1][1]
    keep, stray, real = [], 0, 0            # what a stray word may name: from it on, to the end of the run
    h = array.array("H")
    h.frombytes(bytes(b))

    def pointer(i):
        if any((w[i], n) in pics for n in (128, 256, 512, 1024, 2048)):
            for j in (i - 2, i - 1, i + 1, i + 2):
                if 0 <= j < len(w) and BASE <= w[j] < BASE + len(b):
                    return True
            if i + 1 < len(w) and 0 < w[i + 1] & 0xFFFF <= 0x8000 and not w[i + 1] & 31:
                return True
        for k in range(max(0, 2 * i - 512), 2 * i):          # ldr rX, [pc, #n]
            if h[k] >> 11 == 9 and ((k + 2) & ~1) + 2 * (h[k] & 0xFF) == 2 * i:
                return True
        return False
    for i, v in enumerate(w):
        if lo <= v < hi and not v & 3:
            r = bisect.bisect_right(s0, v) - 1
            if r < 0 or v >= ends[r][1] or BASE + 4 * i in entries:
                continue
            r2 = bisect.bisect_right(s0, BASE + 4 * i) - 1
            if r2 >= 0 and BASE + 4 * i < ends[r2][1]:
                continue                    # pixels
            stray += 1
            c = pointer(i)
            real += c
            keep.append((v, min(v + FOLLOW, ends[r][1]) if c else v + 1))
    keep = packpic.ranges(keep)
    k0 = [s for s, _ in keep]
    good, sizes = {}, {}
    bad = set()
    for a, n in starts:
        i = bisect.bisect_left(k0, a + n) - 1
        if i >= 0 and keep[i][1] > a:
            bad.add((a, n))
    # pictures that overlap a kept one stay too (shared blank rows)
    kept = packpic.ranges((a, a + n) for a, n in bad)
    while True:
        k0 = [s for s, _ in kept]
        more = set()
        for a, n in starts:
            if (a, n) in bad:
                continue
            i = bisect.bisect_left(k0, a + n) - 1
            if i >= 0 and kept[i][1] > a:
                more.add((a, n))
        if not more:
            break
        bad |= more
        kept = packpic.ranges([*kept, *((a, a + n) for a, n in more)])
    good = {k: sorted(pics[k]) for k in starts if k not in bad}
    return good, dict(infos=infos, pictures=len(pics), stray=stray, real=real, kept=len(bad))


class Room(packpic.Repack):
    def home(self, site):
        """8 blank bytes a BL at `site` reaches"""
        for p in sorted(self.pieces, key=lambda p: p[1] - p[0]):
            a = (p[0] + 3) & ~3
            if a + 8 <= p[1] and abs(a - site) < 0x3F0000:
                p[0] = a + 8
                return a
        raise SystemExit(f"no room near {site:#x}")

    def sorted_windows(self):
        """the small ones first: they fill up with small things"""
        return sorted(self.windows(), key=lambda w: w[1])


def make(rom, base, reserved, written, room, pa):
    """packs the battle backs and as many overworld pictures as `room` bytes take, the best ones first. reserved, written: file
    ranges the build uses; the rest of the blank pieces the walking pictures' planner knows is free"""
    import json
    good, st = packable(rom)
    free = [(BASE + s, BASE + e) for s, e in packpic.without(ow.free_pieces(base, reserved) + ow.text_pieces(base, reserved), written)]
    man = json.loads((pa.ART / "backs/manifest.json").read_text())
    raw = lambda k: bytes(rom[k[0] - BASE:k[0] - BASE + k[1]])
    battle = {k for k in good if all(BACK_TABLES[0] <= t < BACK_TABLES[1] for t in good[k])}       # a map's 64x64 people must be quick
    backs = [packpic.symbols(f) for f in dict.fromkeys(raw(k) for k in good if k in battle)]
    for m in man.values():
        d = (pa.ART / f"backs/{m['stem']}.4bpp").read_bytes()
        backs += [packpic.symbols(d[k:k + 2048]) for k in range(0, len(d), 2048)]
    model = packpic.Model.of([sy for _, _, sy in backs])
    gain, seen = {}, set()
    for k in good:
        f = raw(k)
        small = 0 if f in seen else 600 if k in battle else len(packpic.tiles(f))
        seen.add(f)
        gain[k] = k[1] - small
    got, take = sum(e - s for s, e in free), {}
    for k in sorted(good, key=lambda k: (k not in battle, -gain[k] / k[1], k)):
        if got >= room:
            break
        if gain[k] > 0:
            take[k] = good[k]
            got += gain[k]
    # pictures can share their blank edges (the characters' walking frames do): one whose neighbour stays has to stay too
    every = sorted(tables(rom)[0])
    while True:
        stay = [(a, a + n) for a, n in every if (a, n) not in take]
        joined, bad = packpic.ranges(stay), []
        starts = [s for s, _ in joined]
        for a, n in take:
            i = bisect.bisect_left(starts, a + n) - 1
            if i >= 0 and joined[i][1] > a:
                bad.append((a, n))
        if not bad:
            break
        for k in bad:
            del take[k]
    r = Room(rom, take, free, model, battle)
    r.report["seen"] = st
    print(f"room: {st['pictures']} pictures of {st['infos']} people, {len(take)} packed ({sum(n for _, n in take)} B), "
          f"{sum(e - s for s, e in r.pieces)} B free now")
    return r


def check(build, control, table):
    """[what is wrong]: every picture of every image table of the control build, as the build has it"""
    bad, n = [], 0
    for (a, size), entries in tables(control)[0].items():
        for t in entries:
            v, s, z = struct.unpack_from("<IHH", build, t - BASE)
            n += 1
            if (s, z) != (size, 0) or packpic.picture(build, v, size, table) != control[a - BASE:a - BASE + size]:
                bad.append(hex(t))
    return bad, n


if __name__ == "__main__" and sys.argv[1:2] == ["--check"]:         # --check build.gba build.json control.gba
    import json
    b, c = (bytearray(open(x, "rb").read()) for x in (sys.argv[2], sys.argv[4]))
    rep = json.load(open(sys.argv[3]))["player_art"]["packed"]
    bad, n = check(b, c, rep["table"])
    print(f"{n} image table entries show the picture they showed before" if not bad else f"BAD {len(bad)} of {n} entries: {bad[:8]}")
    p = next(m for m in rep["moved"] if m[1] == 512)
    b[packpic.untag(p[2])[0] - BASE + 8] ^= 0x10
    caught = bool(check(b, c, rep["table"])[0])
    print("tamper: one pixel ->", "caught" if caught else "NOT CAUGHT")
    sys.exit(bool(bad) or not caught)
elif __name__ == "__main__":
    b = Path(sys.argv[1]).read_bytes()
    g, st = packable(b)
    print(st, len(g), "packable")
    for n in (128, 256, 512, 1024, 2048):
        k = {bytes(b[a - BASE:a - BASE + z]) for a, z in g if z == n}
        raw = sum(e - s for s, e in packpic.ranges((a, a + z) for a, z in g if z == n))
        print(n, sum(z == n for _, z in g), "pictures", raw, "bytes ->", sum(len(packpic.tiles(f)) for f in k), f"({len(k)} different)")
