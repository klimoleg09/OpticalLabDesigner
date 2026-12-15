"""Opt-in numerical diagnostics for a slit, a reference cavity and a camera."""
from __future__ import annotations

import csv
import math
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QLabel,
                               QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)
from scipy.special import ndtr

from ..physics.diagnostic_models import fabry_perot, pdh_error, slit_far_field, wavelength_at_pixel
from ..model.alignment_analysis import fibre_alignment_map, power_balance, spectrometer_scan
from ..model.simulation import simulate


class DiagnosticDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Optional optical diagnostics")
        self.resize(820, 680)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self._scan_worker = None
        layout.addWidget(self.tabs)
        self._slit_page()
        self._cavity_page()
        self._camera_page()
        self._spectrometer_page()
        self._fibre_page()
        self._power_page()

    def reject(self):
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.cancelled = True
            return
        super().reject()

    def closeEvent(self, event):
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.cancelled = True
            event.ignore()
            return
        super().closeEvent(event)

    def _page(self, title, description):
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(description)
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        layout.addLayout(form)
        self.tabs.addTab(page, title)
        return layout, form

    @staticmethod
    def _number(form, label, value, low, high, decimals=4):
        field = QDoubleSpinBox()
        field.setDecimals(decimals)
        field.setRange(low, high)
        field.setValue(value)
        form.addRow(label, field)
        return field

    @staticmethod
    def _plot(layout, compute):
        canvas = FigureCanvasQTAgg(Figure(layout="constrained"))
        ax = canvas.figure.subplots()
        status = QLabel()
        status.setWordWrap(True)
        run = QPushButton("Calculate")

        def redraw():
            for other in canvas.figure.axes[1:]:
                other.remove()
            ax.clear()
            try:
                status.setText(compute(ax) or "")
            except ValueError as exc:
                status.setText(str(exc))
            canvas.draw_idle()

        run.clicked.connect(redraw)
        layout.addWidget(run)
        layout.addWidget(status)
        layout.addWidget(canvas, 1)

    def _slit_page(self):
        layout, form = self._page("Slit diffraction",
                                  "Optional scalar Fraunhofer calculation for a centred Gaussian. Use the far field or a lens focal plane.")
        result = self.win.result
        width, beam, wl = 50.0, 20.0, 1178.0
        if result is not None and result.gaussian is not None:
            for seg in result.trace.chief_segments():
                part = self.win.scene_model.get(seg.end_comp)
                state = result.gaussian.end_state(seg)
                if part and (part.type_id == "slit" or
                             (part.type_id == "aperture" and part.p("shape") == "Slit (in-plane)")) and state:
                    width, beam, wl = part.p("clear") * 1e6, state.wt * 1e6, state.wavelength * 1e9
                    break
        width = self._number(form, "Full slit width [µm]", width, 0.001, 1e5)
        radius = self._number(form, "Incident 1/e² radius [µm]", beam, 0.001, 1e6)
        wavelength = self._number(form, "Wavelength [nm]", wl, 100, 1e5)
        distance = self._number(form, "Distance or focal length [mm]", 125, 0.001, 1e6)

        def compute(ax):
            x, intensity = slit_far_field(wavelength.value() * 1e-9, width.value() * 1e-6,
                                          radius.value() * 1e-6, distance.value() * 1e-3)
            significant = np.flatnonzero(intensity >= 0.002)
            span = max(abs(x[significant[0]]), abs(x[significant[-1]]), abs(x[1] - x[0]) * 2)
            ax.plot(x * 1e3, intensity)
            ax.set(xlim=(-1.2e3 * span, 1.2e3 * span), xlabel="Position [mm]", ylabel="Relative intensity")

        self._plot(layout, compute)

    def _cavity_page(self):
        layout, form = self._page("Fabry–Pérot / PDH",
                                  "Coherent single-mode two-mirror model. PDH uses the carrier and first sidebands. "
                                  "Curves are independent of the ray-traced photodiodes.")
        fsr_default, r1_default, r2_default, loss_default = 3000.0, 0.98, 0.98, 0.0
        result = self.win.result
        if result is not None:
            for cid, report in result.cavities.items():
                c = self.win.scene_model.get(cid)
                reso = report.get("resonator")
                if c and c.type_id in ("fabry_perot", "linear_cavity") and reso:
                    fsr_default = reso.fsr() / 1e6
                    r1_default, r2_default = c.p("refl1"), c.p("refl2")
                    loss_default = c.p("extra_loss", 0.0)
                    break
        fsr = self._number(form, "Free spectral range [MHz]", fsr_default, 0.0001, 1e8)
        r1 = self._number(form, "Input mirror power R", r1_default, 0, 0.999999, 6)
        r2 = self._number(form, "End mirror power R", r2_default, 0, 1, 6)
        loss = self._number(form, "Extra round-trip power loss", loss_default, 0, 1, 6)
        enabled = QCheckBox("Include PDH demodulation")
        form.addRow(enabled)
        rf = self._number(form, "Modulation frequency [MHz]", 20, 0.0001, 1e7)
        beta = self._number(form, "Modulation index [rad]", 0.2, 0, 0.5)
        phase = self._number(form, "Demodulation phase [°]", 90, -360, 360)
        span = self._number(form, "Half scan width [MHz]", 100, 0.0001, 1e8)

        def compute(ax):
            x = np.linspace(-span.value(), span.value(), 2001)
            params = (fsr.value(), r1.value(), r2.value(), loss.value())
            rp, tp = fabry_perot(x, *params)
            ax.plot(x, abs(rp)**2, label="Reflected power")
            ax.plot(x, abs(tp)**2, label="Transmitted power")
            if enabled.isChecked():
                ax.plot(x, pdh_error(x, *params, rf.value(), beta.value(), phase.value()), label="PDH error")
            ax.set(xlabel="Detuning [MHz]", ylabel="Normalised signal")
            ax.legend()

        self._plot(layout, compute)

    def _camera_page(self):
        layout, form = self._page("Camera calibration",
                                  "Enter two identified lines to calibrate the dispersion axis. Ray hits use camera offsets; "
                                  "the projected Gaussian FWHM is an optical estimate before slit diffraction and pixel sampling.")
        cameras = QComboBox()
        for component in self.win.scene_model.components.values():
            if component.type_id == "camera":
                cameras.addItem(component.name, component.id)
        form.addRow("Camera", cameras)
        count = self._number(form, "Active pixels across dispersion", 640, 2, 1e5, 0)
        pitch = self._number(form, "Pixel pitch [µm]", 20, 0.001, 1000)
        p1 = self._number(form, "Reference pixel A", 295, -1e5, 1e5)
        p2 = self._number(form, "Reference pixel B", 344, -1e5, 1e5)
        l1 = self._number(form, "Reference wavelength A [nm]", 1188, 100, 1e5)
        l2 = self._number(form, "Reference wavelength B [nm]", 1168, 100, 1e5)
        response = QCheckBox("Apply an optional constant relative response inside the datasheet band")
        form.addRow(response)
        gain = self._number(form, "Relative response", 1, 0, 1)
        spectrum = QCheckBox("Show predicted relative counts per pixel")
        form.addRow(spectrum)
        fields = {"count": count, "pitch": pitch, "pixel_a": p1, "pixel_b": p2, "line_a": l1, "line_b": l2,
                  "response": response, "gain": gain, "spectrum": spectrum}

        def load_calibration():
            record = self.win.scene_model.metadata.get("camera_calibration", {}).get(cameras.currentData(), {})
            for key, field in fields.items():
                if key in record:
                    if isinstance(field, QCheckBox):
                        field.setChecked(record[key])
                    else:
                        field.setValue(record[key])

        def save_calibration():
            if cameras.currentData() is None:
                status.setText("Select a camera before saving a calibration.")
                return
            try:
                wavelength_at_pixel(0, p1.value(), l1.value(), p2.value(), l2.value())
            except ValueError as exc:
                status.setText(str(exc))
                return
            values = {key: field.isChecked() if isinstance(field, QCheckBox) else field.value()
                      for key, field in fields.items()}
            self.win.mutate("Save camera calibration", lambda: self.win.scene_model.metadata.setdefault(
                "camera_calibration", {}).__setitem__(cameras.currentData(), values))
            status.setText("Calibration stored with this camera. Save the project to keep it.")

        save = QPushButton("Store calibration in setup")
        save.clicked.connect(save_calibration)
        layout.addWidget(save)
        status = QLabel()
        layout.addWidget(status)
        cameras.currentIndexChanged.connect(load_calibration)
        load_calibration()

        def compute(ax):
            pixel = np.linspace(0, count.value() - 1, 300)
            coefficients = (p1.value(), l1.value(), p2.value(), l2.value())
            ax.plot(pixel, wavelength_at_pixel(pixel, *coefficients))
            ax.scatter([p1.value(), p2.value()], [l1.value(), l2.value()])
            ax.set(xlabel="Pixel (zero-based)", ylabel="Wavelength [nm]")
            result = self.win.result
            component = self.win.scene_model.get(cameras.currentData())
            band = (component.catalog or {}).get("band") if component else None
            hits = result.detectors.get(cameras.currentData(), []) if result else []
            lines = []
            centres = np.arange(int(count.value())) if spectrum.isChecked() else None
            counts = np.zeros_like(centres, dtype=float) if centres is not None else None
            for row in hits:
                if not row["chief"]:
                    continue
                pix = (count.value() - 1) / 2 + row["offset"] / (pitch.value() * 1e-6)
                lam = float(wavelength_at_pixel(pix, *coefficients))
                ax.scatter([pix], [lam], color="tab:red")
                power = row["power"]
                if response.isChecked():
                    power *= gain.value() if not band or band[0] <= row["wavelength"] <= band[1] else 0
                msg = f"{row['wavelength']*1e9:.2f} nm → pixel {pix:.2f} → {lam:.2f} nm; P = {power:.4g}"
                if "w_t" in row:
                    slope = abs((l2.value() - l1.value()) / (p2.value() - p1.value()))
                    fwhm = np.sqrt(2 * np.log(2)) * row["w_t"] * 1e6 / pitch.value() * slope
                    msg += f"; projected Gaussian FWHM ≈ {fwhm:.2f} nm"
                    if counts is not None:
                        sigma = max(0.5 * row["w_t"] * 1e6 / pitch.value(), 1e-12)
                        counts += power * (ndtr((centres + 0.5 - pix) / sigma)
                                           - ndtr((centres - 0.5 - pix) / sigma))
                elif counts is not None and 0 <= round(pix) < len(counts):
                    counts[round(pix)] += power
                lines.append(msg)
            if counts is not None:
                intensities = ax.twinx()
                intensities.plot(centres, counts, color="tab:green", alpha=0.8)
                intensities.set_ylabel("Relative pixel counts")
            return "\n".join(lines) or "No chief-ray hits for the selected camera. The two references are editable examples."

        self._plot(layout, compute)

    def _component_choice(self, form, label, type_id):
        box = QComboBox()
        for component in self.win.scene_model.components.values():
            if component.type_id == type_id:
                box.addItem(component.name, component.id)
        form.addRow(label, box)
        return box

    @staticmethod
    def _save_csv(parent, default, header, rows):
        path, _ = QFileDialog.getSaveFileName(parent, "Export analysis table", default, "CSV (*.csv)")
        if path:
            if not path.lower().endswith(".csv"):
                path += ".csv"
            with open(path, "w", encoding="utf-8", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(header)
                writer.writerows(rows)

    def _spectrometer_page(self):
        layout, form = self._page("Spectrometer alignment",
                                  "Run inside the spectrometer to scan its grating and camera. Only order +1 is measured. "
                                  "Each point traces an independent copy of the layout.")
        grating = self._component_choice(form, "Grating", "grating")
        camera = self._component_choice(form, "Camera", "camera")
        kind = QComboBox()
        kind.addItem("Grating angle [°]", "angle")
        kind.addItem("Camera translation along its axis [mm]", "focus")
        form.addRow("Adjustment", kind)
        wavelength = self._number(form, "Wavelength [nm]", 1178, 100, 1e5)
        span = self._number(form, "Scan ± [° or mm]", 0.6, 0.0001, 200)
        points = self._number(form, "Samples", 21, 3, 101, 0)
        pitch = self._number(form, "Pixel pitch [µm]", 20, 0.001, 1000)
        status = QLabel()
        status.setWordWrap(True)
        progress = QProgressBar()
        progress.setRange(0, 100)
        run = QPushButton("Run scan")
        cancel = QPushButton("Cancel scan")
        cancel.setEnabled(False)
        save = QPushButton("Export scan CSV…")
        save.setEnabled(False)
        canvas = FigureCanvasQTAgg(Figure(layout="constrained"))
        for widget in (run, cancel, save, progress, status, canvas):
            layout.addWidget(widget)
        latest = {}

        def start():
            from .dialogs import Worker

            if grating.currentData() is None or camera.currentData() is None:
                status.setText("Open the internal spectrometer layout containing a grating and camera.")
                return
            snapshot = self.win.scene_model.clone()
            selected_kind = kind.currentData()
            selected_pitch = pitch.value()
            args = (snapshot, grating.currentData(), camera.currentData(), wavelength.value() * 1e-9,
                    selected_kind, np.linspace(-span.value(), span.value(), int(points.value())))
            worker = Worker(lambda advance, stopped: spectrometer_scan(*args, advance, stopped))
            self._scan_worker = worker
            run.setEnabled(False)
            cancel.setEnabled(True)
            save.setEnabled(False)
            progress.setValue(0)
            status.setText("Tracing scan points…")

            def plotted(rows):
                latest["data"] = rows
                latest["unit"] = "deg" if selected_kind == "angle" else "mm"
                latest["pitch"] = selected_pitch
                canvas.figure.clear()
                ax1, ax2 = canvas.figure.subplots(2, 1, sharex=True)
                ax1.plot(rows[:, 0], rows[:, 1], label="Relative optical power")
                ax1.set_ylabel("Power")
                if selected_kind == "angle":
                    ax2.plot(rows[:, 0], rows[:, 2] * 1e6 / selected_pitch, label="Spot shift")
                    ax2.set_ylabel("Pixels from centre")
                    ax2.set_xlabel("Grating angle change [°]")
                else:
                    ax2.plot(rows[:, 0], rows[:, 3] * 1e6, label="Tangential")
                    ax2.plot(rows[:, 0], rows[:, 4] * 1e6, label="Sagittal")
                    ax2.set_ylabel("1/e² radius [µm]")
                    ax2.set_xlabel("Camera translation [mm]")
                    ax2.legend()
                valid = rows[np.isfinite(rows[:, 2])]
                if len(valid):
                    best = valid[np.argmin(abs(valid[:, 2]))] if selected_kind == "angle" else valid[np.argmin(valid[:, 3])]
                    status.setText(f"{len(valid)} / {len(rows)} positions hit the camera. "
                                   f"Best sampled adjustment: {best[0]:+.4g} {latest['unit']}.")
                else:
                    status.setText("No +1 order hits the camera in this scan.")
                canvas.draw_idle()
                save.setEnabled(True)

            def finished():
                run.setEnabled(True)
                cancel.setEnabled(False)
                self._scan_worker = None
                worker.deleteLater()

            worker.progress.connect(lambda fraction, _: progress.setValue(int(100 * fraction)), Qt.QueuedConnection)
            worker.done.connect(plotted, Qt.QueuedConnection)
            worker.failed.connect(lambda reason: status.setText("Scan cancelled." if reason == "cancelled" else reason),
                                  Qt.QueuedConnection)
            worker.finished.connect(finished, Qt.QueuedConnection)
            worker.start()

        def stop():
            if self._scan_worker is not None:
                self._scan_worker.cancelled = True

        def export():
            rows = latest["data"]
            columns = np.column_stack((rows[:, 0], rows[:, 1], rows[:, 2] * 1e3,
                                       rows[:, 2] * 1e6 / latest["pitch"], rows[:, 3:] * 1e6))
            self._save_csv(self, "spectrometer-scan.csv",
                           [f"adjustment_{latest['unit']}", "power", "offset_mm", "offset_pixels", "wt_um", "ws_um"], columns)

        run.clicked.connect(start)
        cancel.clicked.connect(stop)
        save.clicked.connect(export)

    def _fibre_page(self):
        layout, form = self._page("Fibre alignment",
                                  "Gaussian mode overlap at the fibre face. Axes are additional displacement and tilt "
                                  "relative to the traced beam, rather than mechanical motion of the mount.")
        coupler = self._component_choice(form, "Fibre coupler", "fiber_coupler")
        hits = QComboBox()
        form.addRow("Incident beam", hits)
        offset_range = self._number(form, "Lateral scan ± [µm]", 20, 0.01, 1000)
        tilt_range = self._number(form, "Angular scan ± [mrad]", 80, 0.01, 300)
        include_tilt = QCheckBox("Include angular mismatch")
        include_tilt.setChecked(True)
        form.addRow(include_tilt)
        snapshot = self.win.result

        def list_hits():
            hits.clear()
            if snapshot is None or snapshot.gaussian is None:
                return
            sources = {s.comp_id: s.label for s in snapshot.sources}
            for seg in snapshot.trace.chief_segments():
                if seg.end_comp == coupler.currentData() and getattr(seg.end_element, "role", "") == "fiber":
                    hits.addItem(f"{sources.get(seg.source_id, seg.source_id)} — {seg.wavelength * 1e9:g} nm", seg.id)
        coupler.currentIndexChanged.connect(list_hits)
        list_hits()
        refresh = QPushButton("Refresh Gaussian trace")
        layout.addWidget(refresh)

        def recalculate():
            nonlocal snapshot
            scene = self.win.scene_model.clone()
            scene.sim.useful_beams_only = False
            snapshot = simulate(scene, gaussian=True, aux=False)
            list_hits()
        refresh.clicked.connect(recalculate)

        def compute(ax):
            idx = hits.currentData()
            if idx is None or snapshot is None or snapshot.gaussian is None:
                raise ValueError("No chief ray reaches the selected fibre face.")
            hit = snapshot.trace.segments[idx]
            state = snapshot.gaussian.end_state(hit)
            if state is None:
                raise ValueError("This source has no Gaussian mode.")
            el = hit.end_element
            signed_angle = math.atan2(el.axis[0] * hit.d[1] - el.axis[1] * hit.d[0],
                                      el.axis[0] * hit.d[0] + el.axis[1] * hit.d[1])
            offsets = np.linspace(-offset_range.value(), offset_range.value(), 61)
            angles = np.linspace(-tilt_range.value(), tilt_range.value(), 61)
            tilt = signed_angle if include_tilt.isChecked() else 0
            values = fibre_alignment_map(state.qt, state.qs, state.wavelength, el.mfd, hit.end_h, tilt,
                                         offsets, angles if include_tilt.isChecked() else np.zeros_like(angles))
            plot = ax.pcolormesh(offsets, angles, 100 * values, shading="auto", vmin=0, vmax=100)
            ax.figure.colorbar(plot, ax=ax, label="Mode overlap [%]")
            j, i = np.unravel_index(values.argmax(), values.shape)
            ax.plot(0, 0, "w+")
            ax.set(xlabel="Extra offset [µm]", ylabel="Extra tilt [mrad]")
            angle_text = f", {angles[j]:+.2f} mrad" if include_tilt.isChecked() else " (angle ignored)"
            return (f"Current overlap: {values[30, 30]*100:.2f}%. Best sampled: {values[j, i]*100:.2f}% "
                    f"at {offsets[i]:+.2f} µm{angle_text}.")

        self._plot(layout, compute)

    def _power_page(self):
        layout, form = self._page("Power balance",
                                  "Chief rays for one source and wavelength. Repeated visits are counted. The unresolved "
                                  "column includes residual losses, omitted orders and trace cutoffs.")
        selection = QComboBox()
        form.addRow("Source and wavelength", selection)
        gaussian = QCheckBox("Use Gaussian aperture power")
        gaussian.setChecked(True)
        form.addRow(gaussian)
        status = QLabel()
        status.setWordWrap(True)
        table = QTableWidget()
        headers = ["Component", "Visits", "Incident", "Output ports", "Captured", "Aperture loss",
                   "Blocked / absorbed", "Unresolved"]
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        refresh = QPushButton("Recalculate full trace")
        export = QPushButton("Export balance CSV…")
        data = {"rows": []}
        current = None

        def display():
            key = selection.currentData()
            rows = []
            if key is not None and current is not None:
                for row in power_balance(self.win.scene_model, current, *key, gaussian=gaussian.isChecked()):
                    ports = ", ".join(f"{port}: {power:.6g}" for port, power in sorted(row.ports.items()))
                    rows.append((row.component, row.visits, f"{row.incident:.6g}", ports,
                                 f"{row.captured:.6g}", f"{row.aperture_loss:.6g}", f"{row.blocked:.6g}",
                                 f"{row.unaccounted:.6g}"))
            data["rows"] = rows
            table.setRowCount(len(rows))
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    item = QTableWidgetItem(str(value))
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    table.setItem(i, j, item)
            table.resizeColumnsToContents()

        def recalculate():
            nonlocal current
            scene = self.win.scene_model.clone()
            scene.sim.useful_beams_only = False
            current = simulate(scene, gaussian=True, aux=False)
            previous = selection.currentData()
            selection.blockSignals(True)
            selection.clear()
            sources = {s.comp_id: s.label for s in current.sources}
            for sid, wl in dict.fromkeys((seg.source_id, seg.wavelength) for seg in current.trace.chief_segments()):
                selection.addItem(f"{sources.get(sid, sid)} — {wl * 1e9:g} nm", (sid, wl))
            match = selection.findData(previous)
            if match >= 0:
                selection.setCurrentIndex(match)
            selection.blockSignals(False)
            status.setText("Full trace used, including stray returns.")
            display()

        refresh.clicked.connect(recalculate)
        selection.currentIndexChanged.connect(display)
        gaussian.toggled.connect(display)
        export.clicked.connect(lambda: self._save_csv(self, "power-balance.csv", headers, data["rows"]))
        for widget in (refresh, status, table, export):
            layout.addWidget(widget)
