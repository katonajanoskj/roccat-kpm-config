"""
GTK3 grafikus felület a ROCCAT Kone Pure Military / Optical Black egérhez.
"""

from __future__ import annotations

import dataclasses
import json
import os
import threading
from typing import List, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import __version__
from .protocol import (
    BUTTON_NAMES,
    BUTTON_TYPES,
    CPI_LEVELS_COUNT,
    CPI_MAX,
    CPI_MIN,
    CPI_STEP,
    DCU_MODES,
    LIGHT_EFFECTS,
    POLLING_RATES,
    PROFILE_COUNT,
    ButtonMapping,
    DeviceInfo,
    ProfileButtons,
    ProfileSettings,
    RoccatError,
    RoccatKpmDevice,
    RoccatPermissionError,
    find_roccat_devices,
)


def _find_icon_path() -> Optional[str]:
    here = os.path.dirname(os.path.realpath(__file__))
    candidates = [
        "/usr/share/icons/hicolor/scalable/apps/roccat-kpm-config.svg",
        os.path.join(os.path.dirname(here), "assets", "roccat-kpm-config.svg"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


class RoccatKpmWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title=f"ROCCAT Kone Pure Military Beállító v{__version__}")
        self.set_default_size(680, 620)
        self.set_border_width(12)

        icon = _find_icon_path()
        if icon:
            try:
                self.set_icon_from_file(icon)
            except Exception:
                pass

        self.device_info: Optional[DeviceInfo] = None
        self.active_profile: int = 0
        self.current_settings: Optional[ProfileSettings] = None
        self.current_buttons: Optional[ProfileButtons] = None
        self.current_dcu: int = 3
        self._loading_ui: bool = False

        self._build_ui()
        self.connect("destroy", Gtk.main_quit)
        GLib.idle_add(self._detect_and_load)

    def _build_ui(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(root)

        # --- Felső eszköz- és profilsáv ---
        top_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        root.pack_start(top_box, False, False, 0)

        self.device_label = Gtk.Label(label="Eszköz keresése...")
        self.device_label.set_xalign(0.0)
        self.device_label.set_markup("<b>Eszköz keresése...</b>")
        top_box.pack_start(self.device_label, True, True, 0)

        top_box.pack_start(Gtk.Label(label="Aktív profil:"), False, False, 0)
        self.profile_combo = Gtk.ComboBoxText()
        for i in range(PROFILE_COUNT):
            self.profile_combo.append(str(i), f"Profil {i + 1}")
        self.profile_combo.set_active(0)
        self.profile_combo.connect("changed", self._on_profile_changed)
        top_box.pack_start(self.profile_combo, False, False, 0)

        refresh_btn = Gtk.Button(label="Újraolvasás")
        refresh_btn.connect("clicked", lambda _b: self._detect_and_load())
        top_box.pack_start(refresh_btn, False, False, 0)

        # --- Fülek (Notebook) ---
        self.notebook = Gtk.Notebook()
        root.pack_start(self.notebook, True, True, 0)

        self.notebook.append_page(self._build_perf_tab(), Gtk.Label(label="Teljesítmény & DPI"))
        self.notebook.append_page(self._build_led_tab(), Gtk.Label(label="Világítás (RGB)"))
        self.notebook.append_page(self._build_sensor_tab(), Gtk.Label(label="Szenzor & Haladó"))
        self.notebook.append_page(self._build_buttons_tab(), Gtk.Label(label="Gombok & Easy-Shift[+]"))

        # --- Alsó gombok és állapotsor ---
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        root.pack_start(bottom_box, False, False, 0)

        export_btn = Gtk.Button(label="Profil export (JSON)")
        export_btn.connect("clicked", self._on_export_json)
        bottom_box.pack_start(export_btn, False, False, 0)

        import_btn = Gtk.Button(label="Profil import (JSON)")
        import_btn.connect("clicked", self._on_import_json)
        bottom_box.pack_start(import_btn, False, False, 0)

        self.status_label = Gtk.Label(label="")
        self.status_label.set_xalign(0.0)
        self.status_label.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        bottom_box.pack_start(self.status_label, True, True, 6)

        self.apply_btn = Gtk.Button(label="Mentés az egérre")
        self.apply_btn.get_style_context().add_class("suggested-action")
        self.apply_btn.connect("clicked", self._on_apply_clicked)
        bottom_box.pack_end(self.apply_btn, False, False, 0)

    def _build_perf_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(12)

        # Polling rate
        poll_frame = Gtk.Frame(label=" USB Polling Rate (Frissítési gyakoriság) ")
        box.pack_start(poll_frame, False, False, 0)
        poll_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        poll_box.set_border_width(10)
        poll_frame.add(poll_box)

        self.polling_radios = {}
        group = None
        for hz in (125, 250, 500, 1000):
            label = f"{hz} Hz"
            if hz == 125:
                label += " (Cloud Gaming / takarékos)"
            elif hz == 1000:
                label += " (Max)"
            rb = Gtk.RadioButton.new_with_label_from_widget(group, label)
            if group is None:
                group = rb
            self.polling_radios[hz] = rb
            poll_box.pack_start(rb, False, False, 0)

        # DPI fokozatok
        dpi_frame = Gtk.Frame(label=" DPI fokozatok (100 – 5000 DPI, 100-as lépésekben) ")
        box.pack_start(dpi_frame, False, False, 0)
        dpi_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        dpi_grid.set_border_width(10)
        dpi_frame.add(dpi_grid)

        dpi_grid.attach(Gtk.Label(label="Aktív"), 0, 0, 1, 1)
        dpi_grid.attach(Gtk.Label(label="Induló"), 1, 0, 1, 1)
        dpi_grid.attach(Gtk.Label(label="Fokozat"), 2, 0, 1, 1)
        dpi_grid.attach(Gtk.Label(label="X DPI"), 3, 0, 1, 1)
        dpi_grid.attach(Gtk.Label(label="Y DPI"), 4, 0, 1, 1)

        self.cpi_checks: List[Gtk.CheckButton] = []
        self.cpi_startup_radios: List[Gtk.RadioButton] = []
        self.cpi_x_spins: List[Gtk.SpinButton] = []
        self.cpi_y_spins: List[Gtk.SpinButton] = []

        startup_group = None
        for i in range(CPI_LEVELS_COUNT):
            chk = Gtk.CheckButton()
            chk.set_active(True)
            self.cpi_checks.append(chk)
            dpi_grid.attach(chk, 0, i + 1, 1, 1)

            rb = Gtk.RadioButton.new_from_widget(startup_group)
            if startup_group is None:
                startup_group = rb
            self.cpi_startup_radios.append(rb)
            dpi_grid.attach(rb, 1, i + 1, 1, 1)

            dpi_grid.attach(Gtk.Label(label=f"DPI {i + 1}"), 2, i + 1, 1, 1)

            sx = Gtk.SpinButton.new_with_range(CPI_MIN, CPI_MAX, CPI_STEP)
            sx.set_value(800)
            sx.set_hexpand(True)
            self.cpi_x_spins.append(sx)
            dpi_grid.attach(sx, 3, i + 1, 1, 1)

            sy = Gtk.SpinButton.new_with_range(CPI_MIN, CPI_MAX, CPI_STEP)
            sy.set_value(800)
            sy.set_hexpand(True)
            self.cpi_y_spins.append(sy)
            dpi_grid.attach(sy, 4, i + 1, 1, 1)

            sx.connect("value-changed", self._on_cpi_x_changed, i)

        self.cpi_link_chk = Gtk.CheckButton(label="X és Y DPI összekapcsolása")
        self.cpi_link_chk.set_active(True)
        self.cpi_link_chk.connect("toggled", self._on_cpi_link_toggled)
        dpi_grid.attach(self.cpi_link_chk, 0, CPI_LEVELS_COUNT + 1, 5, 1)

        # Érzékenység
        sens_frame = Gtk.Frame(label=" Hardveres érzékenység (−5 .. +5) ")
        box.pack_start(sens_frame, False, False, 0)
        sens_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
        sens_grid.set_border_width(10)
        sens_frame.add(sens_grid)

        self.sens_indep_chk = Gtk.CheckButton(label="Független X / Y érzékenység")
        self.sens_indep_chk.connect("toggled", self._on_sens_indep_toggled)
        sens_grid.attach(self.sens_indep_chk, 0, 0, 2, 1)

        sens_grid.attach(Gtk.Label(label="X érzékenység:"), 0, 1, 1, 1)
        self.sens_x_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -5, 5, 1)
        self.sens_x_scale.set_value(0)
        self.sens_x_scale.set_hexpand(True)
        sens_grid.attach(self.sens_x_scale, 1, 1, 1, 1)

        sens_grid.attach(Gtk.Label(label="Y érzékenység:"), 0, 2, 1, 1)
        self.sens_y_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -5, 5, 1)
        self.sens_y_scale.set_value(0)
        self.sens_y_scale.set_hexpand(True)
        self.sens_y_scale.set_sensitive(False)
        sens_grid.attach(self.sens_y_scale, 1, 2, 1, 1)

        return box

    def _build_led_tab(self) -> Gtk.Widget:
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_border_width(16)

        self.led_enable_chk = Gtk.CheckButton(label="ROCCAT logó világítás bekapcsolva")
        self.led_enable_chk.set_active(True)
        self.led_enable_chk.connect("toggled", self._on_led_enable_toggled)
        grid.attach(self.led_enable_chk, 0, 0, 2, 1)

        grid.attach(Gtk.Label(label="Világítási effekt:", xalign=0.0), 0, 1, 1, 1)
        self.led_effect_combo = Gtk.ComboBoxText()
        for code, name in LIGHT_EFFECTS.items():
            if code == 0:
                continue  # A kikapcsolást a fenti pipa kezeli
            self.led_effect_combo.append(str(code), name)
        self.led_effect_combo.set_active_id("1")
        grid.attach(self.led_effect_combo, 1, 1, 1, 1)

        self.color_flow_chk = Gtk.CheckButton(label="Color Flow (automatikus színátmenet)")
        grid.attach(self.color_flow_chk, 0, 2, 2, 1)

        grid.attach(Gtk.Label(label="Effekt sebessége (1–3):", xalign=0.0), 0, 3, 1, 1)
        self.led_speed_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 3, 1)
        self.led_speed_scale.set_value(2)
        self.led_speed_scale.set_hexpand(True)
        grid.attach(self.led_speed_scale, 1, 3, 1, 1)

        grid.attach(Gtk.Label(label="Egyéni RGB szín:", xalign=0.0), 0, 4, 1, 1)
        self.led_color_btn = Gtk.ColorButton()
        self.led_color_btn.set_rgba(Gdk.RGBA(0.0, 0.7, 1.0, 1.0))
        grid.attach(self.led_color_btn, 1, 4, 1, 1)

        return grid

    def _build_sensor_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(14)

        # Angle Snapping
        as_frame = Gtk.Frame(label=" Angle Snapping (egyenes vonal korrekció) ")
        box.pack_start(as_frame, False, False, 0)
        as_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        as_grid.set_border_width(10)
        as_frame.add(as_grid)

        self.as_enable_chk = Gtk.CheckButton(label="Angle Snapping bekapcsolása")
        as_grid.attach(self.as_enable_chk, 0, 0, 2, 1)
        as_grid.attach(Gtk.Label(label="Erősség (1–6):", xalign=0.0), 0, 1, 1, 1)
        self.as_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 6, 1)
        self.as_scale.set_hexpand(True)
        as_grid.attach(self.as_scale, 1, 1, 1, 1)

        # Sensor Alignment
        sa_frame = Gtk.Frame(label=" Szenzor szögkorrekció (Sensor Alignment) ")
        box.pack_start(sa_frame, False, False, 0)
        sa_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        sa_grid.set_border_width(10)
        sa_frame.add(sa_grid)

        self.sa_enable_chk = Gtk.CheckButton(label="Szenzor szögkorrekció bekapcsolása")
        sa_grid.attach(self.sa_enable_chk, 0, 0, 2, 1)
        sa_grid.attach(Gtk.Label(label="Szög (−30° .. +30°):", xalign=0.0), 0, 1, 1, 1)
        self.sa_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -30, 30, 1)
        self.sa_scale.set_value(0)
        self.sa_scale.set_hexpand(True)
        sa_grid.attach(self.sa_scale, 1, 1, 1, 1)

        # Distance Control Unit (Lift-off Distance)
        dcu_frame = Gtk.Frame(label=" Distance Control Unit (Emelési távolság / LOD) ")
        box.pack_start(dcu_frame, False, False, 0)
        dcu_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        dcu_box.set_border_width(10)
        dcu_frame.add(dcu_box)

        dcu_box.pack_start(Gtk.Label(label="Emelési távolság:"), False, False, 0)
        self.dcu_combo = Gtk.ComboBoxText()
        for code, name in DCU_MODES.items():
            self.dcu_combo.append(str(code), name)
        self.dcu_combo.set_active_id("3")
        dcu_box.pack_start(self.dcu_combo, True, True, 0)

        return box

    def _build_buttons_tab(self) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        grid.set_border_width(12)
        scrolled.add(grid)

        self.button_combos: List[Gtk.ComboBoxText] = []
        for idx, name in enumerate(BUTTON_NAMES):
            lbl = Gtk.Label(label=name, xalign=0.0)
            if idx == 9:
                sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                grid.attach(sep, 0, idx, 2, 1)
            row = idx if idx < 9 else idx + 1
            grid.attach(lbl, 0, row, 1, 1)

            combo = Gtk.ComboBoxText()
            combo.set_hexpand(True)
            for code, desc in BUTTON_TYPES.items():
                combo.append(str(code), desc)
            self.button_combos.append(combo)
            grid.attach(combo, 1, row, 1, 1)

        return scrolled

    # --- UI események ---

    def _on_cpi_x_changed(self, spin, idx: int):
        if self.cpi_link_chk.get_active():
            self.cpi_y_spins[idx].set_value(spin.get_value())

    def _on_cpi_link_toggled(self, chk):
        linked = chk.get_active()
        for i in range(CPI_LEVELS_COUNT):
            self.cpi_y_spins[i].set_sensitive(not linked)
            if linked:
                self.cpi_y_spins[i].set_value(self.cpi_x_spins[i].get_value())

    def _on_sens_indep_toggled(self, chk):
        self.sens_y_scale.set_sensitive(chk.get_active())

    def _on_led_enable_toggled(self, chk):
        enabled = chk.get_active()
        self.led_effect_combo.set_sensitive(enabled)
        self.color_flow_chk.set_sensitive(enabled)
        self.led_speed_scale.set_sensitive(enabled)
        self.led_color_btn.set_sensitive(enabled)

    def _set_status(self, msg: str):
        self.status_label.set_text(msg)

    def _set_controls_enabled(self, enabled: bool):
        self.notebook.set_sensitive(enabled)
        self.profile_combo.set_sensitive(enabled)
        self.apply_btn.set_sensitive(enabled)

    # --- Eszköz olvasás / írás (háttérszálon, hogy a GUI ne akadjon meg) ---

    def _detect_and_load(self):
        self._set_controls_enabled(False)
        self._set_status("ROCCAT egér keresése...")

        def worker():
            devices = find_roccat_devices()
            if not devices:
                GLib.idle_add(
                    self._on_load_error,
                    "Nem található ROCCAT Kone Pure Military / Optical Black egér (1e7d:2dbf).",
                )
                return
            info = devices[0]
            try:
                with RoccatKpmDevice(info.hidraw_path) as dev:
                    info.firmware_version = dev.read_firmware_version()
                    active_prof = dev.read_active_profile()
                    settings = dev.read_profile_settings(active_prof)
                    buttons = dev.read_profile_buttons(active_prof)
                    dcu, _tcu = dev.read_dcu()
                GLib.idle_add(self._on_load_success, info, active_prof, settings, buttons, dcu)
            except RoccatPermissionError as exc:
                GLib.idle_add(self._on_load_error, str(exc))
            except Exception as exc:
                GLib.idle_add(self._on_load_error, f"Olvasási hiba: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_load_error(self, message: str):
        self.device_label.set_markup("<b>Nincs csatlakoztatott / elérhető egér</b>")
        self._set_status(message)
        self._set_controls_enabled(False)

    def _on_load_success(
        self,
        info: DeviceInfo,
        active_prof: int,
        settings: ProfileSettings,
        buttons: ProfileButtons,
        dcu: int,
    ):
        self.device_info = info
        self.active_profile = active_prof
        self.current_settings = settings
        self.current_buttons = buttons
        self.current_dcu = dcu

        self.device_label.set_markup(
            f"<b>{info.product_name}</b>  "
            f"<span alpha='70%'>(FW {info.firmware_version} • {info.hidraw_path})</span>"
        )
        self._loading_ui = True
        self.profile_combo.set_active(active_prof)
        self._populate_ui(settings, buttons, dcu)
        self._loading_ui = False

        self._set_controls_enabled(True)
        self._set_status(f"Profil {active_prof + 1} beolvasva az egérből.")

    def _on_profile_changed(self, combo):
        if self._loading_ui or self.device_info is None:
            return
        prof = int(combo.get_active_id() or "0")
        self._set_controls_enabled(False)
        self._set_status(f"Profil {prof + 1} beolvasása...")

        def worker():
            try:
                assert self.device_info is not None
                with RoccatKpmDevice(self.device_info.hidraw_path) as dev:
                    dev.write_active_profile(prof)
                    settings = dev.read_profile_settings(prof)
                    buttons = dev.read_profile_buttons(prof)
                    dcu, _tcu = dev.read_dcu()
                GLib.idle_add(self._on_load_success, self.device_info, prof, settings, buttons, dcu)
            except Exception as exc:
                GLib.idle_add(self._on_load_error, f"Profilváltási hiba: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _populate_ui(self, s: ProfileSettings, b: ProfileButtons, dcu: int):
        rb = self.polling_radios.get(s.polling_rate_hz)
        if rb:
            rb.set_active(True)

        linked = all(s.cpi_x[i] == s.cpi_y[i] for i in range(CPI_LEVELS_COUNT))
        self.cpi_link_chk.set_active(linked)
        for i in range(CPI_LEVELS_COUNT):
            self.cpi_checks[i].set_active(s.cpi_enabled[i])
            self.cpi_x_spins[i].set_value(s.cpi_x[i])
            self.cpi_y_spins[i].set_value(s.cpi_y[i])
            self.cpi_y_spins[i].set_sensitive(not linked)
        self.cpi_startup_radios[s.cpi_startup_level].set_active(True)

        self.sens_indep_chk.set_active(s.xy_sync)
        self.sens_x_scale.set_value(s.sensitivity_x)
        self.sens_y_scale.set_value(s.sensitivity_y)
        self.sens_y_scale.set_sensitive(s.xy_sync)

        led_on = s.light_enabled and s.light_effect != 0
        self.led_enable_chk.set_active(led_on)
        self.led_effect_combo.set_active_id(str(s.light_effect if s.light_effect != 0 else 1))
        self.color_flow_chk.set_active(s.color_flow)
        self.led_speed_scale.set_value(s.light_speed)
        self.led_color_btn.set_rgba(
            Gdk.RGBA(s.light_r / 255.0, s.light_g / 255.0, s.light_b / 255.0, 1.0)
        )
        self._on_led_enable_toggled(self.led_enable_chk)

        self.as_enable_chk.set_active(s.angle_snap_enabled)
        self.as_scale.set_value(s.angle_snap_value)
        self.sa_enable_chk.set_active(s.sensor_align_enabled)
        self.sa_scale.set_value(s.sensor_align_deg)
        self.dcu_combo.set_active_id(str(dcu))

        for i, btn in enumerate(b.buttons[:18]):
            combo = self.button_combos[i]
            key_str = str(btn.btn_type)
            if not combo.set_active_id(key_str):
                combo.append(key_str, f"Egyéni (0x{btn.btn_type:02X})")
                combo.set_active_id(key_str)

    def _collect_from_ui(self) -> tuple[ProfileSettings, ProfileButtons, int]:
        polling_hz = 1000
        for hz, rb in self.polling_radios.items():
            if rb.get_active():
                polling_hz = hz
                break

        startup = 0
        for i, rb in enumerate(self.cpi_startup_radios):
            if rb.get_active():
                startup = i
                break

        rgba = self.led_color_btn.get_rgba()
        r = max(0, min(255, int(round(rgba.red * 255))))
        g = max(0, min(255, int(round(rgba.green * 255))))
        b = max(0, min(255, int(round(rgba.blue * 255))))

        led_on = self.led_enable_chk.get_active()
        settings = ProfileSettings(
            profile_index=self.active_profile,
            xy_sync=self.sens_indep_chk.get_active(),
            sensitivity_x=int(round(self.sens_x_scale.get_value())),
            sensitivity_y=int(round(self.sens_y_scale.get_value())),
            cpi_enabled=[c.get_active() for c in self.cpi_checks],
            cpi_x=[int(s.get_value()) for s in self.cpi_x_spins],
            cpi_y=[int(s.get_value()) for s in self.cpi_y_spins],
            cpi_startup_level=startup,
            polling_rate_hz=polling_hz,
            light_enabled=led_on,
            light_custom_rgb=True,
            color_flow=self.color_flow_chk.get_active() if led_on else False,
            light_effect=int(self.led_effect_combo.get_active_id() or "1") if led_on else 0,
            light_speed=int(round(self.led_speed_scale.get_value())),
            light_index=0xFF,
            light_r=r,
            light_g=g,
            light_b=b,
            angle_snap_enabled=self.as_enable_chk.get_active(),
            angle_snap_value=int(round(self.as_scale.get_value())),
            sensor_align_enabled=self.sa_enable_chk.get_active(),
            sensor_align_deg=int(round(self.sa_scale.get_value())),
        )

        # Gombok: az eredeti modifier/key mezőket megtartjuk, ha a típus nem változott
        orig_btns = self.current_buttons.buttons if self.current_buttons else []
        new_btns: List[ButtonMapping] = []
        for i, combo in enumerate(self.button_combos):
            t = int(combo.get_active_id() or "6")
            if i < len(orig_btns) and orig_btns[i].btn_type == t:
                new_btns.append(orig_btns[i])
            else:
                new_btns.append(ButtonMapping(btn_type=t, modifier=0, key=0))

        buttons = ProfileButtons(profile_index=self.active_profile, buttons=new_btns)
        dcu = int(self.dcu_combo.get_active_id() or "3")
        return settings, buttons, dcu

    def _on_apply_clicked(self, _btn):
        if self.device_info is None:
            return
        settings, buttons, dcu = self._collect_from_ui()
        self._set_controls_enabled(False)
        self._set_status("Beállítások mentése az egér memóriájába...")

        def worker():
            try:
                assert self.device_info is not None
                with RoccatKpmDevice(self.device_info.hidraw_path) as dev:
                    dev.write_profile_settings(settings)
                    if self.current_buttons is None or buttons.to_bytes() != self.current_buttons.to_bytes():
                        dev.write_profile_buttons(buttons)
                    if dcu != self.current_dcu:
                        dev.write_dcu(dcu)
                GLib.idle_add(self._on_apply_done, settings, buttons, dcu, None)
            except Exception as exc:
                GLib.idle_add(self._on_apply_done, settings, buttons, dcu, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_apply_done(self, settings, buttons, dcu, error: Optional[str]):
        self._set_controls_enabled(True)
        if error:
            self._set_status(f"Hiba mentés közben: {error}")
        else:
            self.current_settings = settings
            self.current_buttons = buttons
            self.current_dcu = dcu
            self._set_status(
                f"Mentve az egérre! (Profil {self.active_profile + 1} • {settings.polling_rate_hz} Hz)"
            )

    def _on_export_json(self, _btn):
        settings, buttons, dcu = self._collect_from_ui()
        dialog = Gtk.FileChooserDialog(
            title="Profil mentése JSON fájlba",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        dialog.set_current_name(f"roccat-kpm-profil-{self.active_profile + 1}.json")
        if dialog.run() == Gtk.ResponseType.OK:
            path = dialog.get_filename()
            try:
                data = {
                    "settings": dataclasses.asdict(settings),
                    "buttons": [dataclasses.asdict(b) for b in buttons.buttons],
                    "dcu": dcu,
                }
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                self._set_status(f"Exportálva: {os.path.basename(path)}")
            except Exception as exc:
                self._set_status(f"Export hiba: {exc}")
        dialog.destroy()

    def _on_import_json(self, _btn):
        dialog = Gtk.FileChooserDialog(
            title="Profil betöltése JSON fájlból",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            path = dialog.get_filename()
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                s_dict = data["settings"]
                s_dict["profile_index"] = self.active_profile
                settings = ProfileSettings(**s_dict)
                btns = [ButtonMapping(**bd) for bd in data.get("buttons", [])]
                buttons = ProfileButtons(profile_index=self.active_profile, buttons=btns)
                dcu = int(data.get("dcu", 3))
                self._loading_ui = True
                self._populate_ui(settings, buttons, dcu)
                self._loading_ui = False
                self._set_status("JSON betöltve — kattints a 'Mentés az egérre' gombra az élesítéshez!")
            except Exception as exc:
                self._set_status(f"Import hiba: {exc}")
        dialog.destroy()


def run_gui():
    win = RoccatKpmWindow()
    win.show_all()
    Gtk.main()
