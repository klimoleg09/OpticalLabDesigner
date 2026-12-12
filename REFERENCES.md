# References and credits

## Physics

* H. Kogelnik and T. Li, "Laser beams and resonators," *Appl. Opt.* 5,
  1550–1567 (1966): Gaussian beams, ABCD law, resonator eigenmodes, mirror
  astigmatism `R cos θ`, `R/cos θ`.
* A. E. Siegman, *Lasers*, University Science Books (1986), ch. 15–21:
  reduced ray vectors and q parameter, tilted interfaces, Gouy phase,
  transverse mode spacing, finesse.
* B. E. A. Saleh and M. C. Teich, *Fundamentals of Photonics*, 2nd ed.
  (Wiley, 2007): Fresnel equations, Jones calculus, gratings.
* W. J. Smith, *Modern Optical Engineering*, 4th ed. (McGraw-Hill, 2008):
  lensmaker's equation, thick lenses, Coddington equations (tilted lens
  astigmatism).
* ISO 11146-1:2021, *Lasers and laser-related equipment — Test methods for
  laser beam widths, divergence angles and beam propagation ratios*:
  caustic w(z), M², embedded-Gaussian concept.
* Refractive indices (Sellmeier coefficients): SCHOTT optical glass data
  sheets (N-BK7, N-SF11); I. H. Malitson, *JOSA* 55, 1205 (1965) (fused
  silica); H. H. Li, *J. Phys. Chem. Ref. Data* 9, 161 (1980) (CaF₂);
  I. H. Malitson, *JOSA* 52, 1377 (1962) (sapphire, ordinary ray).
* Additional glasses (N-BAF10, N-SF6HT, N-SF6, N-SF5, SF5, N-SF2, SF2,
  N-SSK5, N-LAK22, N-LAK10, N-LASF9, N-BAK4, N-SF10, N-SF8, N-SK2, N-SK16,
  N-SF57, N-PK52A, LAFN7; S-PHM52, S-NPH2 (Ohara); H-LAF3B, H-ZF52GT,
  H-ZF13, H-ZK50, H-F4 (CDGM); E-FD10, E-BAF11 (Hoya)): coefficients from
  the manufacturer catalogues as tabulated by refractiveindex.info,
  retrieved 2026-12-12. Each reproduces the catalogue n_d to ≤ 5e-6
  (`tests/test_catalog.py`).
* Vendor part data: Thorlabs, Inc. public product pages
  (https://www.thorlabs.com, specification tables), retrieved 2026-12-12.
  The source page of each family is recorded in its data file and shown in
  the application. Part numbers and data belong to Thorlabs. This project
  is not affiliated with Thorlabs. Always check the current product page.
* Wavelength-to-RGB display colours: piecewise-linear approximation after
  Dan Bruton (display aid only).

## Software

* Qt for Python (PySide6), LGPLv3. NumPy and SciPy (BSD). matplotlib (PSF-based
  licence). PyInstaller (GPL with bootloader exception) for building the
  executable.

## Artwork

* The component drawings are original QPainter vector graphics made for this
  application. Their style follows the conventions of optical-setup diagrams
  and is inspired by the **Inkscape ComponentLibrary** by Alexander Franzen
  (gwoptics.org), which is licensed under **Creative Commons
  Attribution-NonCommercial 3.0 (CC BY-NC 3.0)**. No files, paths or assets
  of that library are included, embedded or redistributed. If the library is
  later used directly (for example as an optional user-supplied import), its
  licence requires attribution and forbids commercial use.

## Reference implementation

* `knife_edge_multi_radius_F5_package` (the user's own package, used
  read-only for regression tests and measurement import; see
  `docs/PACKAGE_ANALYSIS.md`).
