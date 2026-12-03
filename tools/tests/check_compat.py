#!/usr/bin/env python3
"""Legacy TM / tutor compat + egg moves (2026-11-28) in the shipping ROM: ../cfru-kit/tools/cfru_check_compat.py (control =
the CM_NO_COMPAT build, read-back of every row, 8 negative controls). usage: python3 tools/tests/check_compat.py [rom]"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "cfru-kit" / "tools"))
import cfru_check_compat
a = [x for x in sys.argv[1:] if not x.startswith("--")]
# The Legacy move-effects tier (2026-11-30) is the newest: this tier is checked on the CM_NO_LEGACY_EFFECTS build (= the
# shipping ROM minus the effect rows); tools/tests/check_effects.py pins that the shipping ROM differs from it only there.
_ne = ROOT / "build" / "unbound-cm_noeffects.gba"
if not a and _ne.exists():
    a = [str(_ne)]
sys.exit(cfru_check_compat.run("unbound", ROOT, a[0] if a else None))
