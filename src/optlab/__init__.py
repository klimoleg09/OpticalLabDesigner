"""Optical Laboratory Designer & Simulator.

Package layout (see ARCHITECTURE.md):

* ``optlab.physics``      - numerical engines (ABCD, Gaussian beams, ray tracing,
                            resonators, mode overlap, fitting, optimisation, tolerances).
                            No Qt imports allowed here.
* ``optlab.model``        - scene/project data model (source of truth), component
                            registry, constraints, persistence.
* ``optlab.integration``  - adapters to external scientific code
                            (knife_edge_multi_radius_F5_package).
* ``optlab.gui``          - PySide6 user interface (rendering only, never physics).
"""

__version__ = "0.1.0"
APP_NAME = "Optical Laboratory Designer"
