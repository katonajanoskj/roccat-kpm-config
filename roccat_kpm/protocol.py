"""
ROCCAT Kone Pure Military (1e7d:2dbf) / Optical Black (1e7d:2dc2)
USB HID (hidraw) protokoll implementáció Pythonban.

A riport-struktúrák és vezérlőszekvenciák a nyílt forráskódú roccat-tools
projekt dokumentált protokollján alapulnak (GPLv2+).
"""

from __future__ import annotations

import dataclasses
import fcntl
import glob
import os
import struct
import time
from typing import List, Optional, Tuple

VENDOR_ID = 0x1E7D
SUPPORTED_PRODUCTS = {
    0x2DBF: "ROCCAT Kone Pure Military",
    0x2DC2: "ROCCAT Kone Pure Optical Black",
}

# Report ID-k (Kone+ / Kone Pure család)
REPORT_ID_CONTROL = 0x04
REPORT_ID_ACTUAL_PROFILE = 0x05
REPORT_ID_PROFILE_SETTINGS = 0x06
REPORT_ID_PROFILE_BUTTONS = 0x07
REPORT_ID_INFO = 0x09
REPORT_ID_CONTROL_UNIT = 0x0F

# Control request értékek
CTRL_REQ_STATUS = 0x00
CTRL_REQ_PROFILE_SETTINGS = 0x80
CTRL_REQ_PROFILE_BUTTONS = 0x90

CTRL_STATUS_CRITICAL_1 = 0
CTRL_STATUS_OK = 1
CTRL_STATUS_INVALID = 2
CTRL_STATUS_BUSY = 3
CTRL_STATUS_CRITICAL_2 = 4

# Méretek
SIZE_CONTROL = 3
SIZE_ACTUAL_PROFILE = 3
SIZE_PROFILE_SETTINGS = 31  # 0x1f
SIZE_PROFILE_BUTTONS = 59   # 0x3b
SIZE_INFO = 6
SIZE_CONTROL_UNIT = 6

PROFILE_COUNT = 5
CPI_LEVELS_COUNT = 5
CPI_MIN = 100
CPI_MAX = 5000
CPI_STEP = 100

POLLING_RATES = {
    0: 125,
    1: 250,
    2: 500,
    3: 1000,
}
POLLING_RATE_TO_CODE = {v: k for k, v in POLLING_RATES.items()}

LIGHT_EFFECTS = {
    0: "Kikapcsolva",
    1: "Folyamatos fény",
    2: "Villogás",
    3: "Lélegzés",
    4: "Szívverés",
}

DCU_MODES = {
    0: "Kikapcsolva",
    1: "Extra alacsony",
    2: "Alacsony",
    3: "Normál",
}

BUTTON_NAMES = [
    "Bal gomb",
    "Jobb gomb",
    "Középső (görgő kattintás)",
    "Oldalsó előre (B4)",
    "Oldalsó vissza (B5)",
    "Görgő fel",
    "Görgő le",
    "DPI + gomb",
    "DPI − gomb",
    "Easy-Shift[+] Bal gomb",
    "Easy-Shift[+] Jobb gomb",
    "Easy-Shift[+] Középső",
    "Easy-Shift[+] Oldalsó előre",
    "Easy-Shift[+] Oldalsó vissza",
    "Easy-Shift[+] Görgő fel",
    "Easy-Shift[+] Görgő le",
    "Easy-Shift[+] DPI +",
    "Easy-Shift[+] DPI −",
]

# Gyakori, biztonságos gomb-funkciók (KoneplusProfileButtonType)
BUTTON_TYPES = {
    0x01: "Bal kattintás",
    0x02: "Jobb kattintás (Menü)",
    0x03: "Középső kattintás (Görgetés)",
    0x04: "Dupla kattintás",
    0x06: "Kikapcsolva",
    0x07: "Böngésző előre",
    0x08: "Böngésző vissza",
    0x09: "Görgő billentés balra",
    0x0A: "Görgő billentés jobbra",
    0x0D: "Görgetés fel",
    0x0E: "Görgetés le",
    0x10: "Profil váltás (ciklus)",
    0x11: "Következő profil",
    0x12: "Előző profil",
    0x14: "DPI váltás (ciklus)",
    0x15: "DPI növelése (+)",
    0x16: "DPI csökkentése (−)",
    0x17: "Érzékenység váltás (ciklus)",
    0x18: "Érzékenység növelése",
    0x19: "Érzékenység csökkentése",
    0x20: "Média: Némítás",
    0x21: "Média: Hangerő fel",
    0x22: "Média: Hangerő le",
    0x23: "Média: Lejátszás / Szünet",
    0x24: "Média: Előző szám",
    0x25: "Média: Következő szám",
    0x41: "Easy-Shift[+] módosító",
    0x42: "Easy-Wheel: Profil",
    0x43: "Easy-Wheel: DPI",
    0x44: "Easy-Wheel: Érzékenység",
    0x45: "Easy-Wheel: Hangerő",
}


def _ioc(direction: int, ioc_type: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ioc_type << 8) | nr


def _hidiocsfeature(length: int) -> int:
    return _ioc(3, ord("H"), 0x06, length)


def _hidiocgfeature(length: int) -> int:
    return _ioc(3, ord("H"), 0x07, length)


class RoccatError(Exception):
    """Általános ROCCAT kommunikációs hiba."""


class RoccatPermissionError(RoccatError):
    """Hiányzó hidraw jogosultság (udev szabály szükséges)."""


@dataclasses.dataclass
class DeviceInfo:
    hidraw_path: str
    product_id: int
    product_name: str
    firmware_version: str = ""


@dataclasses.dataclass
class ProfileSettings:
    profile_index: int
    xy_sync: bool
    sensitivity_x: int  # -5 .. +5 (hardverben 1..11)
    sensitivity_y: int  # -5 .. +5 (hardverben 1..11)
    cpi_enabled: List[bool]  # 5 elem
    cpi_x: List[int]  # 5 elem, 100..5000
    cpi_y: List[int]  # 5 elem, 100..5000
    cpi_startup_level: int  # 0..4
    polling_rate_hz: int  # 125, 250, 500, 1000
    light_enabled: bool
    light_custom_rgb: bool
    color_flow: bool
    light_effect: int  # 0..4
    light_speed: int  # 1..3
    light_index: int
    light_r: int  # 0..255
    light_g: int  # 0..255
    light_b: int  # 0..255
    angle_snap_enabled: bool
    angle_snap_value: int  # 1..6
    sensor_align_enabled: bool
    sensor_align_deg: int  # -30 .. +30 (hardverben 0..60)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "ProfileSettings":
        if len(raw) < SIZE_PROFILE_SETTINGS:
            raise RoccatError(f"Túl rövid profil-beállítás riport: {len(raw)} bájt")
        (
            _report_id,
            _size,
            profile_index,
            xy_sync,
            sens_x,
            sens_y,
            cpi_mask,
            cx0, cx1, cx2, cx3, cx4,
            cpi_startup,
            cy0, cy1, cy2, cy3, cy4,
            advanced,
            polling_code,
            light_enabled,
            light_chose_type,
            color_flow,
            light_effect,
            light_speed,
            l_idx, l_r, l_b, l_g,  # Figyelem: a hardver R, B, G sorrendet használ!
            angle_val,
            align_val,
        ) = struct.unpack("<BBBBBBB5BB5BBBBBBBBBBBBBB", raw[:SIZE_PROFILE_SETTINGS])

        def hw_to_cpi(val: int) -> int:
            dpi = (val >> 1) * 100
            return max(CPI_MIN, min(CPI_MAX, dpi if dpi >= CPI_MIN else 800))

        return cls(
            profile_index=profile_index,
            xy_sync=bool(xy_sync == 1),
            sensitivity_x=max(-5, min(5, sens_x - 6)),
            sensitivity_y=max(-5, min(5, sens_y - 6)),
            cpi_enabled=[bool(cpi_mask & (1 << i)) for i in range(CPI_LEVELS_COUNT)],
            cpi_x=[hw_to_cpi(v) for v in (cx0, cx1, cx2, cx3, cx4)],
            cpi_y=[hw_to_cpi(v) for v in (cy0, cy1, cy2, cy3, cy4)],
            cpi_startup_level=min(4, cpi_startup),
            polling_rate_hz=POLLING_RATES.get(polling_code, 1000),
            light_enabled=bool(light_enabled & 0x01),
            light_custom_rgb=bool(light_chose_type == 1),
            color_flow=bool(color_flow != 0),
            light_effect=light_effect if light_effect in LIGHT_EFFECTS else 1,
            light_speed=max(1, min(3, light_speed)),
            light_index=l_idx,
            light_r=l_r,
            light_g=l_g,
            light_b=l_b,
            angle_snap_enabled=bool(advanced & 0x01),
            angle_snap_value=max(1, min(6, angle_val if angle_val >= 1 else 1)),
            sensor_align_enabled=bool(advanced & 0x02),
            sensor_align_deg=max(-30, min(30, align_val - 30)),
        )

    def to_bytes(self) -> bytes:
        cpi_mask = 0
        for i, enabled in enumerate(self.cpi_enabled[:CPI_LEVELS_COUNT]):
            if enabled:
                cpi_mask |= (1 << i)
        if cpi_mask == 0:
            cpi_mask = 1 << self.cpi_startup_level

        def cpi_to_hw(dpi: int) -> int:
            clamped = max(CPI_MIN, min(CPI_MAX, int(round(dpi / 100.0)) * 100))
            return (clamped // 100) << 1

        cx = [cpi_to_hw(v) for v in self.cpi_x[:CPI_LEVELS_COUNT]]
        cy = [cpi_to_hw(v) for v in self.cpi_y[:CPI_LEVELS_COUNT]]

        advanced = 0
        if self.angle_snap_enabled:
            advanced |= 0x01
        if self.sensor_align_enabled:
            advanced |= 0x02

        polling_code = POLLING_RATE_TO_CODE.get(self.polling_rate_hz, 3)
        sens_x = max(1, min(11, self.sensitivity_x + 6))
        sens_y = max(1, min(11, (self.sensitivity_y if self.xy_sync else self.sensitivity_x) + 6))
        light_chose = 1 if self.light_custom_rgb else 0
        light_idx = 0xFF if self.light_custom_rgb else self.light_index
        angle_val = max(1, min(6, self.angle_snap_value))
        align_val = max(0, min(60, self.sensor_align_deg + 30))

        return struct.pack(
            "<BBBBBBB5BB5BBBBBBBBBBBBBB",
            REPORT_ID_PROFILE_SETTINGS,
            SIZE_PROFILE_SETTINGS,
            self.profile_index,
            1 if self.xy_sync else 0,
            sens_x,
            sens_y,
            cpi_mask,
            cx[0], cx[1], cx[2], cx[3], cx[4],
            max(0, min(4, self.cpi_startup_level)),
            cy[0], cy[1], cy[2], cy[3], cy[4],
            advanced,
            polling_code,
            1 if self.light_enabled else 0,
            light_chose,
            1 if self.color_flow else 0,
            self.light_effect,
            max(1, min(3, self.light_speed)),
            light_idx,
            self.light_r & 0xFF,
            self.light_b & 0xFF,  # Hardver sorrend: R, B, G
            self.light_g & 0xFF,
            angle_val,
            align_val,
        )


@dataclasses.dataclass
class ButtonMapping:
    btn_type: int
    modifier: int = 0
    key: int = 0


@dataclasses.dataclass
class ProfileButtons:
    profile_index: int
    buttons: List[ButtonMapping]  # 18 db

    @classmethod
    def from_bytes(cls, raw: bytes) -> "ProfileButtons":
        if len(raw) < SIZE_PROFILE_BUTTONS:
            raise RoccatError(f"Túl rövid gomb-beállítás riport: {len(raw)} bájt")
        profile_index = raw[2]
        buttons = []
        for i in range(18):
            off = 3 + i * 3
            buttons.append(ButtonMapping(raw[off], raw[off + 1], raw[off + 2]))
        return cls(profile_index=profile_index, buttons=buttons)

    def to_bytes(self) -> bytes:
        payload = bytearray([REPORT_ID_PROFILE_BUTTONS, SIZE_PROFILE_BUTTONS, self.profile_index])
        for btn in self.buttons[:18]:
            payload.extend([btn.btn_type & 0xFF, btn.modifier & 0xFF, btn.key & 0xFF])
        checksum = sum(payload) & 0xFFFF
        payload.extend(struct.pack("<H", checksum))
        return bytes(payload)


def find_roccat_devices() -> List[DeviceInfo]:
    """Megkeresi a csatlakoztatott ROCCAT Kone Pure Military / Optical Black egereket (interface 0)."""
    found: List[DeviceInfo] = []
    for hidraw_sys in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(hidraw_sys, "device", "uevent")
        if not os.path.isfile(uevent_path):
            continue
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except OSError:
            continue

        hid_id = ""
        for line in content.splitlines():
            if line.startswith("HID_ID="):
                hid_id = line.split("=", 1)[1].strip()
                break
        if not hid_id:
            continue

        parts = hid_id.split(":")
        if len(parts) != 3:
            continue
        try:
            vid = int(parts[1], 16)
            pid = int(parts[2], 16)
        except ValueError:
            continue

        if vid != VENDOR_ID or pid not in SUPPORTED_PRODUCTS:
            continue

        # Csak az egér (interface 0) kell a vezérléshez, nem a billentyűzet interfész (1)
        iface_num_path = os.path.realpath(os.path.join(hidraw_sys, "device", "..", "bInterfaceNumber"))
        iface_num = "00"
        if os.path.isfile(iface_num_path):
            try:
                with open(iface_num_path, "r", encoding="utf-8") as f:
                    iface_num = f.read().strip()
            except OSError:
                pass
        if iface_num != "00":
            continue

        dev_node = os.path.join("/dev", os.path.basename(hidraw_sys))
        found.append(
            DeviceInfo(
                hidraw_path=dev_node,
                product_id=pid,
                product_name=SUPPORTED_PRODUCTS[pid],
            )
        )
    return found


class RoccatKpmDevice:
    """Alacsony szintű, biztonságos USB HID (hidraw) kliens a Kone Pure Military egérhez."""

    def __init__(self, hidraw_path: str):
        self.hidraw_path = hidraw_path
        self.fd: Optional[int] = None

    def open(self):
        if self.fd is not None:
            return
        try:
            self.fd = os.open(self.hidraw_path, os.O_RDWR)
        except PermissionError as exc:
            raise RoccatPermissionError(
                f"Nincs írási/olvasási jogosultság ehhez: {self.hidraw_path}. "
                "Telepítsd a 99-roccat-kpm.rules udev szabályt!"
            ) from exc
        except OSError as exc:
            raise RoccatError(f"Nem sikerült megnyitni az eszközt ({self.hidraw_path}): {exc}") from exc

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *_exc):
        self.close()

    def _get_feature(self, report_id: int, length: int) -> bytes:
        assert self.fd is not None
        buf = bytearray(length)
        buf[0] = report_id
        try:
            fcntl.ioctl(self.fd, _hidiocgfeature(length), buf, True)
        except OSError as exc:
            raise RoccatError(f"HID olvasási hiba (report 0x{report_id:02x}): {exc}") from exc
        return bytes(buf)

    def _set_feature(self, data: bytes):
        assert self.fd is not None
        buf = bytearray(data)
        try:
            fcntl.ioctl(self.fd, _hidiocsfeature(len(buf)), buf, True)
        except OSError as exc:
            raise RoccatError(f"HID írási hiba (report 0x{data[0]:02x}): {exc}") from exc

    def _check_write(self, init_wait_ms: int = 110, busy_wait_ms: int = 110, max_retries: int = 10):
        time.sleep(init_wait_ms / 1000.0)
        wait_ms = busy_wait_ms
        for _ in range(max_retries):
            res = self._get_feature(REPORT_ID_CONTROL, SIZE_CONTROL)
            status = res[1]
            if status == CTRL_STATUS_OK:
                return
            if status == CTRL_STATUS_BUSY:
                time.sleep(wait_ms / 1000.0)
                wait_ms += busy_wait_ms
                continue
            if status in (CTRL_STATUS_CRITICAL_1, CTRL_STATUS_CRITICAL_2):
                raise RoccatError("Az egér kritikus vezérlő státuszt adott vissza.")
            if status == CTRL_STATUS_INVALID:
                raise RoccatError("Az egér érvénytelen státuszt adott vissza.")
            raise RoccatError(f"Ismeretlen vezérlő státusz: {status}")
        raise RoccatError("Időtúllépés az egér válaszára várva.")

    def _select(self, profile_index: int, request: int):
        cmd = struct.pack("<BBB", REPORT_ID_CONTROL, profile_index, request)
        self._set_feature(cmd)
        self._check_write()

    def read_firmware_version(self) -> str:
        raw = self._get_feature(REPORT_ID_INFO, SIZE_INFO)
        fw = raw[2]
        return f"v{fw // 100}.{fw % 100:02d}"

    def read_active_profile(self) -> int:
        raw = self._get_feature(REPORT_ID_ACTUAL_PROFILE, SIZE_ACTUAL_PROFILE)
        return max(0, min(PROFILE_COUNT - 1, raw[2]))

    def write_active_profile(self, profile_index: int):
        idx = max(0, min(PROFILE_COUNT - 1, profile_index))
        cmd = struct.pack("<BBB", REPORT_ID_ACTUAL_PROFILE, SIZE_ACTUAL_PROFILE, idx)
        self._set_feature(cmd)
        self._check_write()

    def read_profile_settings(self, profile_index: int) -> ProfileSettings:
        self._select(profile_index, CTRL_REQ_PROFILE_SETTINGS)
        raw = self._get_feature(REPORT_ID_PROFILE_SETTINGS, SIZE_PROFILE_SETTINGS)
        return ProfileSettings.from_bytes(raw)

    def write_profile_settings(self, settings: ProfileSettings):
        self._set_feature(settings.to_bytes())
        self._check_write()

    def read_profile_buttons(self, profile_index: int) -> ProfileButtons:
        self._select(profile_index, CTRL_REQ_PROFILE_BUTTONS)
        raw = self._get_feature(REPORT_ID_PROFILE_BUTTONS, SIZE_PROFILE_BUTTONS)
        return ProfileButtons.from_bytes(raw)

    def write_profile_buttons(self, buttons: ProfileButtons):
        self._set_feature(buttons.to_bytes())
        self._check_write()

    def read_dcu(self) -> Tuple[int, int]:
        """Visszaadja a (dcu_mode, tcu_mode) párt."""
        raw = self._get_feature(REPORT_ID_CONTROL_UNIT, SIZE_CONTROL_UNIT)
        return raw[2], raw[3]

    def write_dcu(self, dcu_mode: int):
        raw = bytearray(self._get_feature(REPORT_ID_CONTROL_UNIT, SIZE_CONTROL_UNIT))
        raw[0] = REPORT_ID_CONTROL_UNIT
        raw[1] = SIZE_CONTROL_UNIT
        raw[2] = max(0, min(3, dcu_mode))
        raw[5] = 0x01  # ACCEPT
        self._set_feature(bytes(raw))
        self._check_write()
