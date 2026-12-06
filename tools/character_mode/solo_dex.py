#!/usr/bin/env python3
"""Solo Mode dex source for Unbound (2026-12-05): the donor dict ../cfru-kit/tools/cfru_solo.tables() expects
({species id: {dexID, ancestor, key, name}}), built from the DPE Unbound donor instead of Radical Red's data.js.

- species ids: include/species.h (SPECIES_X = id; position = id, verified against the ROM's name table, ROUTINE_MAP).
- national number: src/Species_To_Pokdex_Table.c (base species only); a form constant SPECIES_<BASE>_<SUFFIX> takes
  its base's number (the longest SPECIES_ prefix that is itself a species with a number).
- ancestor: map_species.first_stage_map() (gEvolutionTable walked backwards); forms also join their base's family
  through cfru_solo's same-number union.
- name: the ROM's live species-name table (gSpeciesNames 0x0966A98C, stride 11), decoded with tools/charmap.txt;
  key = name, or "name-Suffix" for a form (suffix spelled like the RR donor's keys: Alola, Galar, Hisui, Mega, Gmax,
  Primal, ...), so cfru_solo.BATTLE_ONLY matches the same forms in both games.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DONOR = os.path.join(REPO, "tools", "dpe_unbound_donor")
ROM = os.path.join(REPO, "rom", "Pokemon Unbound (v2.1.1.1).gba")
NAMES_ADDR, NAME_STRIDE = 0x0966A98C, 11
sys.path.insert(0, HERE)
import map_species  # noqa: E402

SUFFIX = {"A": "Alola", "G": "Galar", "H": "Hisui", "MEGA": "Mega", "MEGA_X": "Mega-X", "MEGA_Y": "Mega-Y",
          "GIGA": "Gmax", "RAPID_GIGA": "Rapid-Strike-Gmax", "PRIMAL": "Primal", "F": "F", "M": "M", "FEMALE": "F",
          "ZEN": "Zen", "G_ZEN": "Galar-Zen", "BLADE": "Blade", "SCHOOL": "School", "BUSTED": "Busted",
          "GULPING": "Gulping", "GORGING": "Gorging", "NOICE": "Noice", "HANGRY": "Hangry", "METEOR": "Meteor",
          "ULTRA": "Ultra", "COMPLETE": "Complete", "SUN": "Sunshine", "SUNNY": "Sunny", "RAINY": "Rainy",
          "SNOWY": "Snowy", "PIROUETTE": "Pirouette", "ASH": "Ash", "CROWNED": "Crowned", "ETERNAMAX": "Eternamax"}


CONST_SUFFIX = {"SPECIES_WISHIWASHI_S": "School"}   # a one-letter suffix that would read as another form


def charmap_decode():
    inv = {}
    pat = re.compile(r"^'(.)'\s*=\s*([0-9A-Fa-f]{2})\s*$")
    for line in open(os.path.join(REPO, "tools", "charmap.txt"), encoding="utf-8"):
        m = pat.match(line.rstrip("\n"))
        if m:
            inv.setdefault(int(m.group(2), 16), m.group(1))
    inv[0xB4] = "'"
    return inv


def rom_names(nsp, rom=None):
    b = rom if rom is not None else open(ROM, "rb").read()
    inv = charmap_decode()
    out = {}
    for s in range(nsp):
        o = NAMES_ADDR - 0x08000000 + s * NAME_STRIDE
        raw = b[o:o + NAME_STRIDE].split(b"\xff")[0]
        out[s] = "".join(inv.get(c, "?") for c in raw)
    return out


def donor(rom=None):
    ids = map_species.species_ids()
    nsp = ids["NUM_SPECIES"] if "NUM_SPECIES" in ids else max(v for k, v in ids.items() if k != "NUM_SPECIES") + 1
    const = {v: k for k, v in sorted(ids.items(), key=lambda kv: kv[0]) if k.startswith("SPECIES_") and k != "NUM_SPECIES"}
    nat = {}
    nd = {}
    for m in re.finditer(r"#define\s+(NATIONAL_DEX_\w+)\s+(\d+)", open(os.path.join(DONOR, "include", "pokedex.h")).read()):
        nd[m.group(1)] = int(m.group(2))
    for m in re.finditer(r"\[(SPECIES_\w+)\s*-\s*1\]\s*=\s*(NATIONAL_DEX_\w+)",
                         open(os.path.join(DONOR, "src", "Species_To_Pokdex_Table.c")).read()):
        if m.group(1) in ids and nd.get(m.group(2), 0) > 0:
            nat[m.group(1)] = nd[m.group(2)]
    base_of = map_species.first_stage_map()
    names = rom_names(nsp, rom)
    d = {}
    for sid in range(1, nsp):
        c = const.get(sid)
        if c is None or c in ("SPECIES_EGG",):
            continue
        if c.endswith("_EGG"):
            continue                             # Manaphy's egg placeholder slot
        key, base_c = None, c
        parts = c[len("SPECIES_"):].split("_")
        for k in range(len(parts) - 1, 0, -1):
            b = "SPECIES_" + "_".join(parts[:k])
            if b in nat and (c not in nat or nat[c] == nat[b]):
                base_c, suf = b, "_".join(parts[k:])
                key = "%s-%s" % (names[ids[b]], CONST_SUFFIX.get(c) or SUFFIX.get(suf, suf.replace("_", " ").title()))
                break
        if base_c not in nat:
            continue                             # no national number: not pickable (padding, unused slots)
        anc = base_of.get(base_c, base_c)
        d[sid] = dict(dexID=nat[base_c], ancestor=ids.get(anc, ids[base_c]), name=names[sid], key=key or names[sid],
                      const=c)
    return d, nsp


if __name__ == "__main__":
    d, nsp = donor()
    print("NUM_SPECIES", nsp, "pickable rows", len(d))
    for sid in sorted(d):
        if d[sid]["key"] != d[sid]["name"]:
            print(sid, d[sid]["const"], d[sid]["dexID"], d[sid]["key"], "anc", d[sid]["ancestor"])
