#!/usr/bin/env python3
"""
ROCCAT Kone Pure Military / Optical Black beállító (GUI + CLI) Linuxra.
"""

import argparse
import signal
import sys

from roccat_kpm import __version__
from roccat_kpm.protocol import (
    DCU_MODES,
    LIGHT_EFFECTS,
    POLLING_RATES,
    PROFILE_COUNT,
    RoccatKpmDevice,
    find_roccat_devices,
)


def _get_first_device():
    devices = find_roccat_devices()
    if not devices:
        print("Nem található ROCCAT Kone Pure Military / Optical Black egér.", file=sys.stderr)
        return None
    return devices[0]


def print_status(info, dev: RoccatKpmDevice):
    fw = dev.read_firmware_version()
    prof = dev.read_active_profile()
    s = dev.read_profile_settings(prof)
    dcu, _tcu = dev.read_dcu()

    print(f"Eszköz:        {info.product_name} ({info.hidraw_path}, FW {fw})")
    print(f"Aktív profil:  {prof + 1}")
    print(f"Polling rate:  {s.polling_rate_hz} Hz")
    cpi_str = ", ".join(
        f"{'*' if i == s.cpi_startup_level else ''}{s.cpi_x[i]}"
        + ("" if s.cpi_enabled[i] else " (ki)")
        for i in range(5)
    )
    print(f"DPI fokozatok: {cpi_str}")
    print(f"Érzékenység:   X={s.sensitivity_x:+d}, Y={s.sensitivity_y:+d} (független={s.xy_sync})")
    print(
        f"LED világítás: {'Be' if (s.light_enabled and s.light_effect != 0) else 'Ki'} | "
        f"{LIGHT_EFFECTS.get(s.light_effect, s.light_effect)} | "
        f"RGB=({s.light_r}, {s.light_g}, {s.light_b}) | "
        f"Color Flow={'Be' if s.color_flow else 'Ki'}"
    )
    print(f"Angle Snap:    {'Be' if s.angle_snap_enabled else 'Ki'} (erősség={s.angle_snap_value})")
    print(f"Sensor Align:  {'Be' if s.sensor_align_enabled else 'Ki'} ({s.sensor_align_deg:+d}°)")
    print(f"DCU (LOD):     {DCU_MODES.get(dcu, dcu)}")


def run_cli(args) -> int:
    info = _get_first_device()
    if info is None:
        return 1

    with RoccatKpmDevice(info.hidraw_path) as dev:
        if args.profile is not None:
            dev.write_active_profile(args.profile - 1)
            print(f"Aktív profil váltva: Profil {args.profile}")

        if args.polling_rate is not None:
            prof = dev.read_active_profile()
            s = dev.read_profile_settings(prof)
            s.polling_rate_hz = args.polling_rate
            dev.write_profile_settings(s)
            print(f"Polling rate beállítva: {args.polling_rate} Hz (Profil {prof + 1})")

        if args.status:
            print_status(info, dev)

    return 0


def parse_args():
    parser = argparse.ArgumentParser(
        description="ROCCAT Kone Pure Military / Optical Black beállító Linuxra (GUI + CLI)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--status", action="store_true", help="Aktuális egérbeállítások kiírása terminálba (GUI nélkül)"
    )
    parser.add_argument(
        "--profile",
        type=int,
        choices=tuple(range(1, PROFILE_COUNT + 1)),
        default=None,
        help="Aktív hardveres profil váltása (1–5)",
    )
    parser.add_argument(
        "--polling-rate",
        type=int,
        choices=tuple(POLLING_RATES.values()),
        default=None,
        help="Gyors polling rate váltás parancssorból (125 / 250 / 500 / 1000 Hz)",
    )
    return parser.parse_args()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    args = parse_args()

    if args.status or args.profile is not None or args.polling_rate is not None:
        sys.exit(run_cli(args))

    from roccat_kpm.gui import run_gui

    run_gui()


if __name__ == "__main__":
    main()
