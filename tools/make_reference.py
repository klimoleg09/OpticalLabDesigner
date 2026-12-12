"""Create tests/reference/knife_edge_reference.json from the result CSV files that the
reference package itself wrote (knife_edge_vs_simulation_results/*.csv).

Read-only with respect to the package.  Run:  python tools/make_reference.py
"""
import csv
import datetime
import hashlib
import json
from pathlib import Path

from optlab.integration import knife_edge_adapter as ka

pkg = ka.locate_package()
res_dir = pkg / "knife_edge_vs_simulation_results"


def read(name):
    with open(res_dir / name, newline="", encoding="utf-8") as f:
        return [{k: (float(v) if k not in ("file", "family") else v) for k, v in row.items()} for row in csv.DictReader(f)]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


out = {
    "source": str(res_dir),
    "created": datetime.datetime.now().isoformat(timespec="seconds"),
    "note": "Values written by the package's own run of knife_edge_vs_simulation_full_system_F5.py; "
            "used to check that the adapter reproduces the package results.",
    "sha256": {n: sha(res_dir / n) for n in ("knife_edge_results.csv", "mean_all_radii_by_z.csv")},
    "per_file": read("knife_edge_results.csv"),
    "combined": read("mean_all_radii_by_z.csv"),
}
dst = Path(__file__).resolve().parents[1] / "tests" / "reference" / "knife_edge_reference.json"
dst.write_text(json.dumps(out, indent=1))
print("wrote", dst)
