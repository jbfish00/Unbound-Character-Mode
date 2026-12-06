#!/usr/bin/env python3
"""Pokemon Legacy MOVE EFFECTS tier (user ruling 2026-11-30) in the shipping ROM: ../cfru-kit/tools/cfru_check_effects.py
(control = the CM_NO_LEGACY_EFFECTS build = the previous release, read-back of every row, 4 negative controls).
usage: python3 tools/tests/check_effects.py [rom]"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "cfru-kit" / "tools"))
import cfru_check_effects
a = [x for x in sys.argv[1:] if not x.startswith("--")]
# Solo Mode (2026-12-05) is the newest tier: this tier is checked on the CM_NO_SOLO build (= the shipping ROM minus
# Solo); tools/tests/check_solo.py pins that the shipping ROM differs from it only in Solo's own bytes.
_ns = ROOT / "build" / "unbound-cm_nosolo.gba"
if not a and (ROOT / "build" / "solo_report.json").exists() and _ns.exists():
    a = [str(_ns)]
sys.exit(cfru_check_effects.run("unbound", ROOT, a[0] if a else None))
