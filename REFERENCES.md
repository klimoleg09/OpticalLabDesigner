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
