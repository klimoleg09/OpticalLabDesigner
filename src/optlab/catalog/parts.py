"""Catalogue of real vendor parts.

Data files ``data/<vendor>/*.txt`` hold the product tables transcribed from
the vendor's family pages, unchanged except for formatting:

    # key: value          family metadata (source URL, retrieval date, material, coating ...)
    H:col|col|...          column header (first column = part number, implicit)
    PART|value|value|...   one row per part, values as published (units in the cell or in mm)

Every part becomes a :class:`Part` with SI specifications and a mapping to a
simulated component (:meth:`Part.component`).  The mapping only uses
published numbers: radii, centre thicknesses, glasses, diameters, coating
reflectance.  Nothing is derived from the focal length.

Coated variants of a lens (``LA1509-C``) have the geometry of the base part
and the coating named by the suffix; they are created on demand by
:func:`find`.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
INCH = 25.4

# Thorlabs AR coating suffixes for spherical singlets (band in nm)
AR_COATINGS = {
    "A": (350.0, 700.0),
    "AB": (400.0, 1100.0),
    "B": (650.0, 1050.0),
    "C": (1050.0, 1700.0),
    "D": (1650.0, 3000.0),
}

FAMILY_NAMES = {
    "plano_convex": "Plano-convex lens",
    "plano_concave": "Plano-concave lens",
    "biconvex": "Bi-convex lens",
    "biconcave": "Bi-concave lens",
    "meniscus": "Meniscus lens",
    "achromat": "Achromatic doublet",
    "concave_mirror": "Concave mirror",
    "flat_mirror": "Flat mirror",
    "mini_spectrometer": "Mini-spectrometer",
    "pin_photodiode": "PIN photodiode",
}


@dataclass
class Part:
    vendor: str
    part_no: str
    family: str
    title: str
    url: str
    source_url: str
    retrieved: str
    specs: dict = field(default_factory=dict)      # SI units (metres), see spec_rows()
    notes: list[str] = field(default_factory=list)
    base_part: str | None = None                   # coated variant: the uncoated part with the same geometry

    # ------------------------------------------------------------------
    @property
    def category(self) -> str:
        return FAMILY_NAMES.get(self.family, self.family)

    def search_text(self) -> str:
        s = self.specs
        bits = [self.part_no, self.title, self.category, self.vendor, " ".join(s.get("materials", [])),
                s.get("coating", ""), s.get("band_text", "")]
        return " ".join(bits).lower()

    def spec_rows(self) -> list[tuple[str, str]]:
        """Human-readable datasheet values (as published, in mm / nm)."""
        s = self.specs
        rows: list[tuple[str, str]] = [("Vendor", self.vendor), ("Part number", self.part_no), ("Type", self.category)]

        def mm(v):
            if v is None:
                return "-"
            if isinstance(v, float) and math.isinf(v):
                return "∞ (flat)"
            return f"{v * 1e3:g} mm"

        if "diameter" in s:
            rows.append(("Diameter", mm(s["diameter"]) + (" (square)" if s.get("square") else "")))
        for key, label in (("f", "Effective focal length"), ("bfl", "Back focal length"), ("roc", "Radius of curvature"),
                           ("R1", "R₁"), ("R2", "R₂"), ("R3", "R₃"), ("tc1", "Centre thickness t₁"),
                           ("tc2", "Centre thickness t₂"), ("te", "Edge thickness"), ("thickness", "Substrate thickness")):
            if key in s and s[key] is not None:
                rows.append((label, mm(s[key])))
        if s.get("materials"):
            rows.append(("Glass", " / ".join(s["materials"])))
        if s.get("design_wavelength"):
            rows.append(("Design wavelength", f"{s['design_wavelength'] * 1e9:g} nm"))
        if s.get("coating"):
            rows.append(("Coating", s["coating"]))
        if s.get("band"):
            lo, hi = s["band"]
            rows.append(("Specified band", f"{lo * 1e9:g} – {hi * 1e9:g} nm"))
        if "package_mm" in s:
            rows.append(("Package dimensions", " × ".join(f"{d:g}" for d in s["package_mm"]) + " mm"))
        if "resolution_nm" in s:
            rows.append(("Typical spectral resolution (FWHM)", f"{s['resolution_nm']:g} nm"))
        if "active_area" in s:
            rows.append(("Photosensitive area", s["active_area"]))
        if s.get("reflectance") is not None:
            rows.append(("Reflectance used", f"{s['reflectance'] * 100:g} % (published average)"))
        if s.get("clear_aperture"):
            rows.append(("Clear aperture", s["clear_aperture"]))
        if s.get("focal_tolerance"):
            rows.append(("Focal-length tolerance", s["focal_tolerance"]))
        rows.append(("Source", self.source_url))
        rows.append(("Data retrieved", self.retrieved))
        return rows

    # ------------------------------------------------------------------
    def component(self) -> tuple[str, dict]:
        """(component type id, parameters) that simulate this part."""
        s = self.specs
        if self.family == "mini_spectrometer":
            width, depth, _ = s["package_mm"]
            return "custom_mech", {"width": width * 1e-3, "depth": depth * 1e-3}
        if self.family == "pin_photodiode":
            return "photodiode", {"outer": s["active_width"]}
        if self.family in ("plano_convex", "plano_concave", "biconvex", "biconcave", "meniscus", "achromat"):
            p = {"R1": s["R1"], "R2": s["R2"], "R3": s.get("R3", math.inf), "tc1": s["tc1"],
                 "tc2": s.get("tc2", 0.0), "mat1": s["materials"][0],
                 "mat2": s["materials"][1] if len(s["materials"]) > 1 else s["materials"][0],
                 "diameter": s["diameter"], "clear_aperture": 0.9 * s["diameter"],
                 "fresnel": not s.get("coated", False), "reversed": False}
            return "catalog_lens", p
        if self.family == "concave_mirror":
            return "concave_mirror", {"roc": s["roc"], "reflectivity": s["reflectance"], "diameter": s["diameter"],
                                      "thickness": s["thickness"], "clear_aperture": 0.9 * s["diameter"]}
        if self.family == "flat_mirror":
            ca = 0.85 if "85" in s.get("clear_aperture", "") else 0.9
            if s.get("metallic"):
                return "metallic_mirror", {"reflectivity": s["reflectance"], "diameter": s["diameter"],
                                           "thickness": s["thickness"], "clear_aperture": ca * s["diameter"]}
            return "dielectric_mirror", {"reflectivity": s["reflectance"], "transmission": 0.0,
                                         "diameter": s["diameter"], "thickness": s["thickness"],
                                         "clear_aperture": ca * s["diameter"]}
        raise ValueError(f"no component mapping for family {self.family}")

    def catalog_record(self) -> dict:
        """Stored with the component in the project file (self-contained)."""
        return {"vendor": self.vendor, "part": self.part_no, "title": self.title, "url": self.url,
                "source": self.source_url, "retrieved": self.retrieved, "family": self.family,
                "band": list(self.specs["band"]) if self.specs.get("band") else None,
                "notes": list(self.notes),
                "specs": [list(r) for r in self.spec_rows()]}


# ----------------------------------------------------------------------
# parsing
# ----------------------------------------------------------------------

_SIZE = {'1/2"': 0.5 * INCH, '1"': INCH, '1.5"': 1.5 * INCH, '2"': 2 * INCH, '3"': 3 * INCH, '4"': 4 * INCH}


def _mm(cell: str) -> float:
    """'25.0 mm', '3.6', '1/2"', 'Plano' -> metres."""
    c = cell.strip().replace("−", "-")
    if c.lower() in ("plano", "flat", "inf", "∞"):
        return math.inf
    c2 = c.replace(" square", "")
    if c2 in _SIZE:
        return _SIZE[c2] * 1e-3
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*(mm)?$", c2)
    if not m:
        raise ValueError(f"cannot parse length {cell!r}")
    return float(m.group(1)) * 1e-3


def _col_key(h: str) -> str:
    h = h.strip().lower()
    table = [
        (r"^diameter", "diameter"), (r"^(focal length|f)$", "f"), (r"^diopter", "diopter"),
        (r"^radius of curvature 1$|^r1$", "R1"), (r"^radius of curvature 2$|^r2$", "R2"), (r"^r3$", "R3"),
        (r"^radius of curvature$", "R"), (r"^(center thickness|tc1)$", "tc1"), (r"^tc2$", "tc2"),
        (r"^(edge thickness|te)$", "te"), (r"^(back focal length|fb)$", "bfl"), (r"^materials?$", "materials"),
        (r"^thickness$", "thickness"), (r"^band$", "band"),
    ]
    for pat, key in table:
        if re.search(pat, h):
            return key
    return h


def _band(text: str) -> tuple[float, float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", text)
    if not m:
        raise ValueError(f"cannot parse band {text!r}")
    return float(m.group(1)) * 1e-9, float(m.group(2)) * 1e-9


def _parse_file(path: str, vendor: str) -> list[Part]:
    meta: dict[str, str] = {}
    header: list[str] = []
    rows: list[list[str]] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            if line.startswith("#"):
                if ":" in line:
                    k, v = line[1:].split(":", 1)
                    meta[k.strip()] = v.strip()
                continue
            if line.startswith("H:"):
                header = [_col_key(h) for h in line[2:].split("|")]
                continue
            rows.append(line.split("|"))
    family = meta["family"]
    parts = []
    overrides_wl = _overrides(meta.get("row_design_wavelength_nm", ""))
    overrides_mat = _overrides(meta.get("row_material", ""))
    dia_from_part = _overrides(meta.get("diameter_from_part", ""), prefix=True)
    for r in rows:
        pn = r[0].strip()
        vals = dict(zip(header, [x.strip() for x in r[1:]]))
        specs: dict = {}
        notes: list[str] = []
        try:
            _fill_specs(family, meta, vals, specs, pn, overrides_wl, overrides_mat, dia_from_part, notes)
        except (KeyError, ValueError) as exc:  # pragma: no cover - data error, reported by the tests
            raise ValueError(f"{os.path.basename(path)}: {pn}: {exc}") from exc
        title = _title(meta.get("prefix_title", FAMILY_NAMES.get(family, family)), specs, family)
        parts.append(Part(vendor, pn, family, title, f"https://www.thorlabs.com/item/{pn}",
                          meta.get("source", ""), meta.get("retrieved", "").split(" ")[0], specs, notes))
    return parts


def _overrides(text: str, prefix: bool = False) -> dict[str, str]:
    """'A,B,C = value' or 'X=1, Y=2' -> {part: value}."""
    text = text.split("(")[0].strip()
    out: dict[str, str] = {}
    if not text:
        return out
    if prefix:
        for item in text.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                out[k.strip()] = v.strip()
        return out
    if "=" in text:
        keys, v = text.split("=", 1)
        for k in keys.split(","):
            out[k.strip()] = v.strip()
    return out


def _fill_specs(family, meta, vals, specs, pn, overrides_wl, overrides_mat, dia_from_part, notes):
    if "diameter" in vals:
        specs["diameter"] = _mm(vals["diameter"])
        specs["square"] = "square" in vals["diameter"]
    elif dia_from_part:
        for pre, d in dia_from_part.items():
            if pn.startswith(pre):
                specs["diameter"] = float(d) * 1e-3
    if meta.get("clear_aperture"):
        specs["clear_aperture"] = meta["clear_aperture"]
    if meta.get("focal_tolerance"):
        specs["focal_tolerance"] = meta["focal_tolerance"]
    if family in ("plano_convex", "plano_concave", "biconvex", "biconcave", "meniscus", "achromat"):
        specs["f"] = _mm(vals["f"])
        specs["bfl"] = _mm(vals["bfl"]) if "bfl" in vals else None
        specs["te"] = _mm(vals["te"]) if vals.get("te") else None
        specs["tc1"] = _mm(vals["tc1"])
        wl = overrides_wl.get(pn, meta.get("design_wavelength_nm", "587.6").split(" ")[0])
        specs["design_wavelength"] = float(wl) * 1e-9
        if family == "achromat":
            specs["R1"], specs["R2"], specs["R3"] = _mm(vals["R1"]), _mm(vals["R2"]), _mm(vals["R3"])
            specs["tc2"] = _mm(vals["tc2"])
            specs["materials"] = [m.strip() for m in vals["materials"].replace("FD10", "E-FD10")
                                  .replace("E-E-FD10", "E-FD10").split("/")]
            specs["coated"] = True
            specs["coating"] = meta.get("coating", "")
            band = re.search(r"(\d+)\s*-\s*(\d+)\s*nm", meta.get("prefix_title", ""))
            if band:
                specs["band"] = (float(band.group(1)) * 1e-9, float(band.group(2)) * 1e-9)
        else:
            mat = overrides_mat.get(pn, meta["material"])
            specs["materials"] = [mat]
            specs["coated"] = False
            specs["coating"] = "uncoated"
            if family == "meniscus":
                R1, R2 = abs(_mm(vals["R1"])), abs(_mm(vals["R2"]))
                specs["R1"], specs["R2"] = R1, R2      # both centres on the +x side
            else:
                R = abs(_mm(vals["R"]))
                specs["R1"], specs["R2"] = {
                    "plano_convex": (R, math.inf),       # curved side towards the collimated input
                    "plano_concave": (-R, math.inf),
                    "biconvex": (R, -R),
                    "biconcave": (-R, R),
                }[family]
            specs["coating_suffixes"] = [x.strip() for x in meta.get("coating_suffixes", "").split(",") if x.strip()]
    elif family == "concave_mirror":
        specs["f"] = _mm(vals["f"])
        specs["roc"] = _mm(vals["R"])
        specs["tc1"] = _mm(vals["tc1"])
        specs["thickness"] = specs["tc1"]
        specs["te"] = _mm(vals["te"]) if vals.get("te") else None
        specs["reflectance"] = float(meta["reflectance"].split()[0])
        specs["band"] = _band(meta["band_nm"].replace("-", " - ") + " nm") if "band_nm" in meta else None
        specs["coating"] = meta.get("coating", "")
        specs["materials"] = [meta.get("substrate", "")]
        specs["metallic"] = "silver" in meta.get("coating", "").lower()
    elif family == "flat_mirror":
        specs["thickness"] = _mm(vals["thickness"])
        specs["band"] = _band(vals["band"])
        specs["band_text"] = vals["band"]
        specs["reflectance"] = float(meta["reflectance"].split()[0])
        specs["coating"] = meta.get("prefix_title", "")
        specs["materials"] = [meta.get("substrate", "")]
        specs["metallic"] = "silver" in meta.get("prefix_title", "").lower()
        if specs["metallic"]:
            notes.append("Reflectance >95 % (not >97 %) above 2 µm per datasheet; the model uses 97 %.")
    if family in ("concave_mirror", "flat_mirror") and specs.get("band"):
        lo, hi = specs["band"]
        notes.append(f"Reflectance specified only within {lo * 1e9:g}–{hi * 1e9:g} nm; outside it a warning is shown.")
    if specs.get("square"):
        notes.append("Square optic: modelled with its side length as the aperture in the table plane.")


def _title(prefix: str, s: dict, family: str) -> str:
    d = s.get("diameter")
    dtxt = ""
    if d:
        inch = d * 1e3 / INCH
        for txt, val in (('1/2"', 0.5), ('1"', 1.0), ('1.5"', 1.5), ('2"', 2.0), ('3"', 3.0), ('4"', 4.0)):
            if abs(inch - val) < 1e-6:
                dtxt = "Ø" + txt
                break
        else:
            dtxt = f"Ø{d * 1e3:g} mm"
        if s.get("square"):
            dtxt = dtxt.replace("Ø", "") + " square"
    if "f" in s and family != "flat_mirror":
        return f"{prefix}, {dtxt}, f = {s['f'] * 1e3:g} mm"
    if s.get("band_text"):
        return f"{prefix}, {dtxt}, {s['band_text']}"
    return f"{prefix}, {dtxt}"


# ----------------------------------------------------------------------
# public API
# ----------------------------------------------------------------------

def _hamamatsu_parts() -> list[Part]:
    base = "https://www.hamamatsu.com/eu/en/product/optical-sensors/"
    date = "2026-12-14"
    parts = []
    for model, low, high, resolution, dimensions in (
        ("C16767MA", 190, 440, 5.5, (20.1, 12.5, 10.1)),
        ("C12666MA", 340, 780, 12, (20.1, 12.5, 10.1)),
        ("C12880MA", 340, 850, 12, (20.1, 12.5, 10.1)),
        ("C11708MA", 640, 1050, 15, (27.6, 16.8, 13)),
        ("C11482GA", 900, 1700, 5, (38.5, 106, 86)),
    ):
        url = f"{base}spectrometers/mini-spectrometer/{model}.html"
        source = ("https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/"
                  "99_SALES_LIBRARY/ssd/mini-spectro_kacc0002e.pdf")
        specs = {"band": (low * 1e-9, high * 1e-9), "band_text": f"{low}–{high} nm",
                 "resolution_nm": resolution, "package_mm": dimensions}
        parts.append(Part("Hamamatsu", model, "mini_spectrometer", f"Mini-spectrometer {model}", url, source,
                          date, specs, ["Mechanical housing with an editable internal setup."]))
    for model, high, width, area in (
        ("S1223", 1100, 2.4, "2.4 × 2.8 mm"),
        ("S5971", 1060, 1.2, "Ø 1.2 mm"),
    ):
        url = f"{base}photodiodes/si-photodiodes/{model}.html"
        specs = {"band": (320e-9, high * 1e-9), "band_text": f"320–{high} nm",
                 "active_width": width * 1e-3, "active_area": area}
        parts.append(Part("Hamamatsu", model, "pin_photodiode", f"Si PIN photodiode {model}", url, url, date,
                          specs, ["Ideal detector using the published active width in the table plane."]))
    return parts


@lru_cache(maxsize=1)
def _base_parts() -> tuple[Part, ...]:
    parts: list[Part] = []
    root = os.path.join(DATA_DIR, "thorlabs")
    for fn in sorted(os.listdir(root)):
        if fn.endswith(".txt"):
            parts.extend(_parse_file(os.path.join(root, fn), "Thorlabs"))
    return tuple(parts + _hamamatsu_parts())


@lru_cache(maxsize=1)
def _index() -> dict[str, Part]:
    return {p.part_no.upper(): p for p in _base_parts()}


def all_parts() -> list[Part]:
    return list(_base_parts())


def coated_variant(base: Part, suffix: str) -> Part | None:
    suffix = suffix.upper()
    if suffix not in base.specs.get("coating_suffixes", []) or suffix not in AR_COATINGS:
        return None
    lo, hi = AR_COATINGS[suffix]
    s = dict(base.specs)
    s["coated"] = True
    s["coating"] = f"-{suffix} broadband AR coating, {lo:g} – {hi:g} nm"
    s["band"] = (lo * 1e-9, hi * 1e-9)
    pn = f"{base.part_no}-{suffix}"
    notes = list(base.notes) + [
        f"Geometry from the uncoated {base.part_no} datasheet (same lens with -{suffix} coating).",
        "AR coating modelled as ideal (residual surface reflection neglected); a warning is shown outside the coating band.",
        f"Availability of {pn} was not checked: open the product link.",
    ]
    title = base.title.replace("Lens,", f"Lens (-{suffix} coated),", 1)
    return Part(base.vendor, pn, base.family, title, f"https://www.thorlabs.com/item/{pn}", base.source_url,
                base.retrieved, s, notes, base_part=base.part_no)


def find(part_no: str) -> Part | None:
    """Exact lookup by part number, case-insensitive; coated variants (-A, -AB, -B, -C, -D) included."""
    key = part_no.strip().upper()
    idx = _index()
    if key in idx:
        return idx[key]
    m = re.match(r"^(.+)-(A|AB|B|C|D)$", key)
    if m and m.group(1) in idx:
        return coated_variant(idx[m.group(1)], m.group(2))
    return None


def search(query: str, family: str | None = None, limit: int = 500, *, vendor: str | None = None) -> list[Part]:
    """Part-number prefix matches first, then all words of the query in the description.

    Numbers in the query also match focal lengths (``f=100``, ``100 mm``)."""
    q = query.strip().lower()
    parts = [p for p in _base_parts() if (family is None or p.family == family)
             and (vendor is None or p.vendor == vendor)]
    if not q:
        return parts[:limit]
    exact = find(q)
    out: list[Part] = []
    if exact is not None and (family is None or exact.family == family) and (vendor is None or exact.vendor == vendor):
        out.append(exact)
    pref = [p for p in parts if p.part_no.lower().startswith(q) and p not in out]
    out += sorted(pref, key=lambda p: p.part_no)
    tokens = query_tokens(q)
    for p in parts:
        if p in out:
            continue
        if all(_token_matches(p, kind, val) for kind, val in tokens):
            out.append(p)
    return out[:limit]


# abbreviations used in labs -> words of the catalogue descriptions
SEARCH_SYNONYMS = {
    "uvfs": "uv fused silica", "fs": "fused silica", "bk7": "n-bk7", "pcx": "plano-convex",
    "pcv": "plano-concave", "dcx": "bi-convex", "dcv": "bi-concave", "biconvex": "bi-convex",
    "biconcave": "bi-concave", "achro": "achromatic", "achromat": "achromatic", "doublet": "achromatic doublet",
    "plano convex": "plano-convex", "plano concave": "plano-concave", "silver": "silver",
    "dielectric": "dielectric", "caf2": "calcium fluoride",
}
_UNIT_RE = re.compile(r"(?<![\w.-])(?:(f)\s*=?\s*)?(\d+(?:\.\d+)?)\s*(mm|nm|µm|um|in|inch|\")?(?![\w.-])")


def query_tokens(q: str) -> list[tuple[str, object]]:
    """Split a free-text catalogue query into typed constraints.

    ``100 mm`` -> focal length, diameter or radius; ``f=100`` -> focal length;
    ``780 nm`` -> wavelength inside the coating band; ``1 in`` / ``1"`` -> diameter;
    other words must appear in the description (abbreviations expanded)."""
    q = " " + q.lower().replace("ø", " ") + " "
    for k in sorted(SEARCH_SYNONYMS, key=len, reverse=True):
        q = re.sub(rf"(?<![\w-]){re.escape(k)}(?![\w-])", SEARCH_SYNONYMS[k], q)
    tokens: list[tuple[str, object]] = []

    def unit(m):
        f, num, u = m.group(1), float(m.group(2)), m.group(3)
        if f:
            tokens.append(("f", num))
        elif u == "mm":
            tokens.append(("mm", num))
        elif u == "nm":
            tokens.append(("nm", num))
        elif u in ("µm", "um"):
            tokens.append(("nm", num * 1e3))
        elif u in ("in", "inch", '"'):
            tokens.append(("mm_d", num * INCH))
        else:
            tokens.append(("num", m.group(2)))
        return " "
    rest = _UNIT_RE.sub(unit, q)
    for w in re.split(r"[\s,]+", rest):
        w = w.strip()
        if w and w not in ("f", "=", "lens", "lenses", "nm", "mm"):
            tokens.append(("word", w))
    if " lens" in q and not any(k == "word" and "lens" in str(v) for k, v in tokens):
        tokens.append(("word", "lens"))
    return tokens


def _close(a: float | None, b: float, rel=0.01, absol=0.6) -> bool:
    return a is not None and math.isfinite(a) and abs(abs(a) - b) <= max(absol, rel * b)


def _token_matches(p: Part, kind: str, val) -> bool:
    s = p.specs
    f_mm = s["f"] * 1e3 if isinstance(s.get("f"), (int, float)) else None
    d_mm = s["diameter"] * 1e3 if isinstance(s.get("diameter"), (int, float)) else None
    r_mm = s["roc"] * 1e3 if isinstance(s.get("roc"), (int, float)) else None
    if kind == "f":
        return _close(f_mm, val)
    if kind == "mm":
        return _close(f_mm, val) or _close(d_mm, val, 0.0, 0.3) or _close(r_mm, val)
    if kind == "mm_d":
        return _close(d_mm, val, 0.0, 0.4)
    if kind == "nm":
        band = s.get("band")
        if band:
            return band[0] * 1e9 - 1e-6 <= val <= band[1] * 1e9 + 1e-6
        return p.family != "flat_mirror" and not s.get("coated")   # uncoated glass: any wavelength
    if kind == "num":
        return _close(f_mm, float(val)) or p.part_no.lower().startswith(str(val))
    txt = p.search_text()
    return str(val) in txt or (str(val) == "mirror" and "mirror" in p.family)
