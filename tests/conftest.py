import math
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")

from optlab.integration import knife_edge_adapter as ka  # noqa: E402

PACKAGE_AVAILABLE = ka.package_available()
requires_package = pytest.mark.skipif(not PACKAGE_AVAILABLE, reason="knife_edge_multi_radius_F5_package not found")

# Explicit numerical tolerances used throughout the validation suite (VALIDATION_REPORT.md)
TOL_EXACT = 1e-12      # algebraically identical computations
TOL_NUM = 1e-9         # floating-point propagation through several matrices
TOL_GEOM = 1e-9        # metres, geometric ray positions
TOL_INTEGRAL = 1e-6    # numerical overlap integrals vs closed form


@pytest.fixture
def approx():
    return lambda a, b, rel=TOL_NUM, abs_=0.0: math.isclose(a, b, rel_tol=rel, abs_tol=abs_)
