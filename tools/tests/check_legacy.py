#!/usr/bin/env python3
"""Pokemon Legacy pass (2026-11-28) in build/unbound-cm.gba: ../cfru-kit/tools/cfru_check_legacy.py (control = the
CM_NO_LEGACY build, read-back of every slice row, 9 negative controls). usage: python3 tools/tests/check_legacy.py [rom]"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "cfru-kit" / "tools"))
import cfru_check_legacy
a = [x for x in sys.argv[1:] if not x.startswith("--")]
# The Legacy move-effects tier (2026-11-30) is the newest: this tier is checked on the CM_NO_LEGACY_EFFECTS build (= the
# shipping ROM minus the effect rows); tools/tests/check_effects.py pins that the shipping ROM differs from it only there.
_ne = ROOT / "build" / "unbound-cm_noeffects.gba"
if not a and _ne.exists():
    a = [str(_ne)]
sys.exit(cfru_check_legacy.run("unbound", ROOT, a[0] if a else None))
