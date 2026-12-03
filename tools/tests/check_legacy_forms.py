#!/usr/bin/env python3
"""Pokemon Legacy FORM / Mega stat tier (2026-11-29) in the shipping ROM: ../cfru-kit/tools/cfru_check_forms.py (control =
the CM_NO_LEGACY_FORMS build, read-back of every form row, 4 negative controls). usage: python3 tools/tests/check_legacy_forms.py [rom]"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "cfru-kit" / "tools"))
import cfru_check_forms
a = [x for x in sys.argv[1:] if not x.startswith("--")]
# The Legacy move-effects tier (2026-11-30) is the newest: this tier is checked on the CM_NO_LEGACY_EFFECTS build (= the
# shipping ROM minus the effect rows); tools/tests/check_effects.py pins that the shipping ROM differs from it only there.
_ne = ROOT / "build" / "unbound-cm_noeffects.gba"
if not a and _ne.exists():
    a = [str(_ne)]
sys.exit(cfru_check_forms.run("unbound", ROOT, a[0] if a else None))
