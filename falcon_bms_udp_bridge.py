#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ctypes
import json
import math
import mmap
import socket
import sys
import time
from typing import Any

FT_TO_M = 0.3048
KT_TO_MS = 0.514444

_DED_COLS = 26
_DED_VISIBLE_COLS = 25
_DED_ROWS = 5
_RWR_SLOTS = 40

_DedRow = ctypes.c_ubyte * _DED_COLS
_DedBlock = _DedRow * _DED_ROWS


class FlightDataLegacy(ctypes.Structure):
    """
    Falcon BMS FlightData layout used in FalconSharedMemoryArea (SharedMem V1 style).

    DED text lives in DEDLines[5][26] and per-char invert flags in Invert[5][26].
    """

    _fields_ = [
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("xDot", ctypes.c_float),
        ("yDot", ctypes.c_float),
        ("zDot", ctypes.c_float),
        ("alpha", ctypes.c_float),
        ("beta", ctypes.c_float),
        ("gamma", ctypes.c_float),
        ("pitch", ctypes.c_float),
        ("roll", ctypes.c_float),
        ("yaw", ctypes.c_float),
        ("mach", ctypes.c_float),
        ("kias", ctypes.c_float),
        ("vt", ctypes.c_float),
        ("gs", ctypes.c_float),
        ("windOffset", ctypes.c_float),
        ("nozzlePos", ctypes.c_float),
        ("internalFuel", ctypes.c_float),
        ("externalFuel", ctypes.c_float),
        ("fuelFlow", ctypes.c_float),
        ("rpm", ctypes.c_float),
        ("ftit", ctypes.c_float),
        ("gearPos", ctypes.c_float),
        ("speedBrake", ctypes.c_float),
        ("epuFuel", ctypes.c_float),
        ("oilPressure", ctypes.c_float),
        ("lightBits", ctypes.c_uint32),
        ("headPitch", ctypes.c_float),
        ("headRoll", ctypes.c_float),
        ("headYaw", ctypes.c_float),
        ("lightBits2", ctypes.c_uint32),
        ("lightBits3", ctypes.c_uint32),
        ("ChaffCount", ctypes.c_float),
        ("FlareCount", ctypes.c_float),
        ("NoseGearPos", ctypes.c_float),
        ("LeftGearPos", ctypes.c_float),
        ("RightGearPos", ctypes.c_float),
        ("AdiIlsHorPos", ctypes.c_float),
        ("AdiIlsVerPos", ctypes.c_float),
        ("courseState", ctypes.c_int32),
        ("headingState", ctypes.c_int32),
        ("totalStates", ctypes.c_int32),
        ("courseDeviation", ctypes.c_float),
        ("desiredCourse", ctypes.c_float),
        ("distanceToBeacon", ctypes.c_float),
        ("bearingToBeacon", ctypes.c_float),
        ("currentHeading", ctypes.c_float),
        ("desiredHeading", ctypes.c_float),
        ("deviationLimit", ctypes.c_float),
        ("halfDeviationLimit", ctypes.c_float),
        ("localizerCourse", ctypes.c_float),
        ("airbaseX", ctypes.c_float),
        ("airbaseY", ctypes.c_float),
        ("totalValues", ctypes.c_float),
        ("TrimPitch", ctypes.c_float),
        ("TrimRoll", ctypes.c_float),
        ("TrimYaw", ctypes.c_float),
        ("hsiBits", ctypes.c_uint32),
        ("DEDLines", _DedBlock),
        ("Invert", _DedBlock),
        ("PFLLines", _DedBlock),
        ("PFLInvert", _DedBlock),
        ("UFCTChan", ctypes.c_int32),
        ("AUXTChan", ctypes.c_int32),
        ("RwrObjectCount", ctypes.c_int32),
        ("RWRsymbol", ctypes.c_int32 * _RWR_SLOTS),
        ("bearing", ctypes.c_float * _RWR_SLOTS),
        ("missileActivity", ctypes.c_uint32 * _RWR_SLOTS),
        ("missileLaunch", ctypes.c_uint32 * _RWR_SLOTS),
        ("selected", ctypes.c_uint32 * _RWR_SLOTS),
        ("lethality", ctypes.c_float * _RWR_SLOTS),
        ("newDetection", ctypes.c_uint32 * _RWR_SLOTS),
        ("fwd", ctypes.c_float),
        ("aft", ctypes.c_float),
        ("total", ctypes.c_float),
        ("VersionNum", ctypes.c_int32),
        ("headX", ctypes.c_float),
        ("headY", ctypes.c_float),
        ("headZ", ctypes.c_float),
    ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read Falcon BMS shared memory and export telemetry as UDP JSON for browser dashboards."
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Destination host for UDP telemetry (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=16600,
        help="Destination UDP port (default: 16600)",
    )
    parser.add_argument(
        "--hz",
        type=float,
        default=20.0,
        help="Telemetry send rate (default: 20)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Seconds to run (0 means infinite)",
    )
    parser.add_argument(
        "--area-name",
        default="FalconSharedMemoryArea",
        help="Falcon BMS shared memory area name (default: FalconSharedMemoryArea)",
    )
    parser.add_argument(
        "--aircraft",
        default="FALCON_BMS",
        help="Aircraft label used in outgoing JSON",
    )
    parser.add_argument(
        "--invert-z",
        action="store_true",
        help="Invert z-sign when altitude appears negative in your setup.",
    )
    parser.add_argument(
        "--no-raw",
        action="store_true",
        help="Disable detailed falcon_raw block (reduces payload size).",
    )
    parser.add_argument(
        "--print-json",
        action="store_true",
        help="Also print each outgoing payload as JSON lines.",
    )
    parser.add_argument(
        "--adi-pwm-center",
        type=int,
        default=512,
        help="Center raw PWM command for ADI localizer/glideslope mapping (default: 512)",
    )
    parser.add_argument(
        "--adi-pwm-max",
        type=int,
        default=1023,
        help="Maximum raw PWM command for ADI localizer/glideslope mapping (default: 1023)",
    )
    parser.add_argument(
        "--adi-pwm-scale",
        type=float,
        default=1.0,
        help="Scale applied to AdiIlsHorPos / AdiIlsVerPos before clipping to [-1, 1] (default: 1.0)",
    )
    parser.add_argument(
        "--adi-pwm-invert-localizer",
        action="store_true",
        help="Invert the sign of the localizer-derived PWM command.",
    )
    parser.add_argument(
        "--adi-pwm-invert-glideslope",
        action="store_true",
        help="Invert the sign of the glide-slope-derived PWM command.",
    )
    return parser.parse_args()


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _safe_int(value: Any) -> int:
    return int(value)


def _gear_state(v: float | None) -> str:
    if v is None:
        return "UNKNOWN"
    if v > 0.9:
        return "DOWN"
    if v < 0.1:
        return "UP"
    return "TRANSIT"


def _normalize_deg(rad: float | None) -> float | None:
    if rad is None:
        return None
    return (math.degrees(rad) + 360.0) % 360.0


def _to_deg(rad: float | None) -> float | None:
    if rad is None:
        return None
    return math.degrees(rad)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _build_adi_pwm_command(
    source_value: float | None,
    *,
    center: int,
    pwm_max: int,
    scale: float,
    invert: bool,
) -> dict[str, Any]:
    if source_value is None or pwm_max <= 0:
        return {
            "source": source_value,
            "normalized": None,
            "pwm_raw": None,
            "duty_cycle": None,
            "clipped": False,
        }

    signed = (-source_value if invert else source_value) * scale
    normalized = _clamp(signed, -1.0, 1.0)
    span = min(center, pwm_max - center)
    pwm_raw = int(round(center + normalized * span))
    pwm_raw = max(0, min(pwm_max, pwm_raw))

    return {
        "source": source_value,
        "normalized": normalized,
        "pwm_raw": pwm_raw,
        "duty_cycle": pwm_raw / pwm_max,
        "clipped": abs(signed) > 1.0,
    }


def _open_mapping(area_name: str, size: int) -> mmap.mmap:
    try:
        return mmap.mmap(-1, size, tagname=area_name, access=mmap.ACCESS_READ)
    except (ValueError, OSError):
        return mmap.mmap(-1, 0, tagname=area_name, access=mmap.ACCESS_READ)


def _decode_ded_char(value: int) -> str:
    if value == 0:
        return " "
    if value == 1:
        return "^"
    if value == 2:
        return "*"
    if 32 <= value <= 126:
        return chr(value)
    return "?"


def _decode_text_lines(block: _DedBlock) -> list[str]:
    lines: list[str] = []
    for row in range(_DED_ROWS):
        raw_line = block[row]
        text = "".join(_decode_ded_char(raw_line[col]) for col in range(_DED_VISIBLE_COLS))
        lines.append(text.rstrip())
    return lines


def _decode_invert_mask(block: _DedBlock) -> list[str]:
    masks: list[str] = []
    for row in range(_DED_ROWS):
        raw_line = block[row]
        bits = "".join("1" if raw_line[col] not in (0, 32) else "0" for col in range(_DED_VISIBLE_COLS))
        masks.append(bits)
    return masks


def _extract_rwr(fd: FlightDataLegacy) -> dict[str, Any]:
    count = max(0, min(_RWR_SLOTS, _safe_int(fd.RwrObjectCount)))
    symbols = [_safe_int(fd.RWRsymbol[i]) for i in range(_RWR_SLOTS)]
    bearings = [_safe_float(fd.bearing[i]) for i in range(_RWR_SLOTS)]
    missile_activity = [_safe_int(fd.missileActivity[i]) for i in range(_RWR_SLOTS)]
    missile_launch = [_safe_int(fd.missileLaunch[i]) for i in range(_RWR_SLOTS)]
    selected = [_safe_int(fd.selected[i]) for i in range(_RWR_SLOTS)]
    lethality = [_safe_float(fd.lethality[i]) for i in range(_RWR_SLOTS)]
    new_detection = [_safe_int(fd.newDetection[i]) for i in range(_RWR_SLOTS)]

    contacts: list[dict[str, Any]] = []
    for i in range(count):
        contacts.append(
            {
                "slot": i,
                "symbol": symbols[i],
                "bearing_deg": bearings[i],
                "missile_activity": missile_activity[i],
                "missile_launch": missile_launch[i],
                "selected": bool(selected[i]),
                "lethality": lethality[i],
                "new_detection": bool(new_detection[i]),
            }
        )

    return {
        "object_count": count,
        "contacts": contacts,
        "raw": {
            "symbol": symbols,
            "bearing_deg": bearings,
            "missile_activity": missile_activity,
            "missile_launch": missile_launch,
            "selected": selected,
            "lethality": lethality,
            "new_detection": new_detection,
        },
    }


def _build_payload(
    fd: FlightDataLegacy,
    *,
    aircraft: str,
    area_name: str,
    invert_z: bool,
    include_raw: bool,
    send_hz: float,
    adi_pwm_center: int,
    adi_pwm_max: int,
    adi_pwm_scale: float,
    adi_pwm_invert_localizer: bool,
    adi_pwm_invert_glideslope: bool,
) -> dict[str, Any]:
    alt_asl_ft = _safe_float(fd.z)
    if alt_asl_ft is not None and invert_z:
        alt_asl_ft = -alt_asl_ft

    pitch_rad = _safe_float(fd.pitch)
    bank_rad = _safe_float(fd.roll)
    yaw_rad = _safe_float(fd.yaw)

    kias = _safe_float(fd.kias)
    vt = _safe_float(fd.vt)
    gear_left = _safe_float(fd.LeftGearPos)
    gear_nose = _safe_float(fd.NoseGearPos)
    gear_right = _safe_float(fd.RightGearPos)

    ded_lines = _decode_text_lines(fd.DEDLines)
    ded_invert = _decode_invert_mask(fd.Invert)
    pfl_lines = _decode_text_lines(fd.PFLLines)
    pfl_invert = _decode_invert_mask(fd.PFLInvert)
    rwr = _extract_rwr(fd)
    adi_ils_hor_pos = _safe_float(fd.AdiIlsHorPos)
    adi_ils_ver_pos = _safe_float(fd.AdiIlsVerPos)
    adi_pwm = {
        "center": adi_pwm_center,
        "max": adi_pwm_max,
        "scale": adi_pwm_scale,
        "localizer": _build_adi_pwm_command(
            adi_ils_hor_pos,
            center=adi_pwm_center,
            pwm_max=adi_pwm_max,
            scale=adi_pwm_scale,
            invert=adi_pwm_invert_localizer,
        ),
        "glideslope": _build_adi_pwm_command(
            adi_ils_ver_pos,
            center=adi_pwm_center,
            pwm_max=adi_pwm_max,
            scale=adi_pwm_scale,
            invert=adi_pwm_invert_glideslope,
        ),
    }

    speed = {
        "ias_ms": kias * KT_TO_MS if kias is not None else None,
        "tas_ms": vt * FT_TO_M if vt is not None else None,
    }
    attitude = {
        "pitch_deg": _to_deg(pitch_rad),
        "bank_deg": _to_deg(bank_rad),
        "yaw_deg": _normalize_deg(yaw_rad),
    }

    altitude = {
        "asl_m": alt_asl_ft * FT_TO_M if alt_asl_ft is not None else None,
        "agl_m": None,
    }

    gear_avg_vals = [x for x in (gear_left, gear_nose, gear_right) if x is not None]
    gear_avg = sum(gear_avg_vals) / len(gear_avg_vals) if gear_avg_vals else None
    gear = {
        "left": gear_left,
        "nose": gear_nose,
        "right": gear_right,
        "state": _gear_state(gear_avg),
    }

    aero = {
        "aoa_deg": _safe_float(fd.alpha),
        "beta_deg": _safe_float(fd.beta),
        "mach": _safe_float(fd.mach),
        "g_load": _safe_float(fd.gs),
        "gamma": _safe_float(fd.gamma),
    }

    fuel_internal = _safe_float(fd.internalFuel)
    fuel_external = _safe_float(fd.externalFuel)
    fuel = {
        "internal_lb": fuel_internal,
        "external_lb": fuel_external,
        "total_lb": (
            (fuel_internal or 0.0) + (fuel_external or 0.0)
            if fuel_internal is not None or fuel_external is not None
            else None
        ),
        "epu_lb": _safe_float(fd.epuFuel),
        "fwd_lb": _safe_float(fd.fwd),
        "aft_lb": _safe_float(fd.aft),
    }

    engine = {
        "rpm_pct": _safe_float(fd.rpm),
        "fuel_flow_pph": _safe_float(fd.fuelFlow),
        "nozzle_pos": _safe_float(fd.nozzlePos),
        "ftit": _safe_float(fd.ftit),
        "oil_pressure": _safe_float(fd.oilPressure),
    }

    frame = {
        "speed": speed,
        "attitude": attitude,
        "altitude": altitude,
        "gear": gear,
        "aero": aero,
        "fuel": fuel,
        "engine": engine,
        "chaff_flare": {
            "chaff_count": _safe_float(fd.ChaffCount),
            "flare_count": _safe_float(fd.FlareCount),
        },
        "trim": {
            "pitch": _safe_float(fd.TrimPitch),
            "roll": _safe_float(fd.TrimRoll),
            "yaw": _safe_float(fd.TrimYaw),
        },
        "head": {
            "pitch_deg": _to_deg(_safe_float(fd.headPitch)),
            "roll_deg": _to_deg(_safe_float(fd.headRoll)),
            "yaw_deg": _to_deg(_safe_float(fd.headYaw)),
            "x": _safe_float(fd.headX),
            "y": _safe_float(fd.headY),
            "z": _safe_float(fd.headZ),
        },
        "navigation": {
            "adi_ils_hor_pos": adi_ils_hor_pos,
            "adi_ils_ver_pos": adi_ils_ver_pos,
            "course_state": _safe_int(fd.courseState),
            "heading_state": _safe_int(fd.headingState),
            "total_states": _safe_int(fd.totalStates),
            "course_deviation": _safe_float(fd.courseDeviation),
            "desired_course": _safe_float(fd.desiredCourse),
            "distance_to_beacon": _safe_float(fd.distanceToBeacon),
            "bearing_to_beacon": _safe_float(fd.bearingToBeacon),
            "current_heading": _safe_float(fd.currentHeading),
            "desired_heading": _safe_float(fd.desiredHeading),
            "deviation_limit": _safe_float(fd.deviationLimit),
            "half_deviation_limit": _safe_float(fd.halfDeviationLimit),
            "localizer_course": _safe_float(fd.localizerCourse),
            "airbase_x": _safe_float(fd.airbaseX),
            "airbase_y": _safe_float(fd.airbaseY),
            "adi_pwm": adi_pwm,
        },
        "position": {
            "x_ft": _safe_float(fd.x),
            "y_ft": _safe_float(fd.y),
            "z_ft": alt_asl_ft,
            "x_m": (_safe_float(fd.x) or 0.0) * FT_TO_M if _safe_float(fd.x) is not None else None,
            "y_m": (_safe_float(fd.y) or 0.0) * FT_TO_M if _safe_float(fd.y) is not None else None,
            "z_m": alt_asl_ft * FT_TO_M if alt_asl_ft is not None else None,
        },
        "velocity": {
            "x_dot_fts": _safe_float(fd.xDot),
            "y_dot_fts": _safe_float(fd.yDot),
            "z_dot_fts": _safe_float(fd.zDot),
            "x_dot_ms": (_safe_float(fd.xDot) or 0.0) * FT_TO_M if _safe_float(fd.xDot) is not None else None,
            "y_dot_ms": (_safe_float(fd.yDot) or 0.0) * FT_TO_M if _safe_float(fd.yDot) is not None else None,
            "z_dot_ms": (_safe_float(fd.zDot) or 0.0) * FT_TO_M if _safe_float(fd.zDot) is not None else None,
            "wind_offset": _safe_float(fd.windOffset),
        },
        "ded": {
            "lines": ded_lines,
            "invert": ded_invert,
        },
        "pfl": {
            "lines": pfl_lines,
            "invert": pfl_invert,
        },
        "rwr": rwr,
    }

    payload: dict[str, Any] = {
        "kind": "falcon_flightdata",
        "aircraft": aircraft,
        "speed": speed,
        "attitude": attitude,
        "altitude": altitude,
        "gear": gear,
        "aero": aero,
        "fuel": fuel,
        "engine": engine,
        "ded": {"lines": ded_lines, "invert": ded_invert},
        "meta": {
            "source": area_name,
            "version_num": _safe_int(fd.VersionNum),
            "sample_size": ctypes.sizeof(FlightDataLegacy),
            "send_hz": send_hz,
        },
        "frame": frame,
    }

    if include_raw:
        payload["falcon_raw"] = {
            "x": _safe_float(fd.x),
            "y": _safe_float(fd.y),
            "z": _safe_float(fd.z),
            "xDot": _safe_float(fd.xDot),
            "yDot": _safe_float(fd.yDot),
            "zDot": _safe_float(fd.zDot),
            "alpha": _safe_float(fd.alpha),
            "beta": _safe_float(fd.beta),
            "gamma": _safe_float(fd.gamma),
            "pitch": pitch_rad,
            "roll": bank_rad,
            "yaw": yaw_rad,
            "mach": _safe_float(fd.mach),
            "kias": kias,
            "vt": vt,
            "gs": _safe_float(fd.gs),
            "windOffset": _safe_float(fd.windOffset),
            "nozzlePos": _safe_float(fd.nozzlePos),
            "internalFuel": fuel_internal,
            "externalFuel": fuel_external,
            "fuelFlow": _safe_float(fd.fuelFlow),
            "rpm": _safe_float(fd.rpm),
            "ftit": _safe_float(fd.ftit),
            "gearPos": _safe_float(fd.gearPos),
            "speedBrake": _safe_float(fd.speedBrake),
            "epuFuel": _safe_float(fd.epuFuel),
            "oilPressure": _safe_float(fd.oilPressure),
            "lightBits": _safe_int(fd.lightBits),
            "headPitch": _safe_float(fd.headPitch),
            "headRoll": _safe_float(fd.headRoll),
            "headYaw": _safe_float(fd.headYaw),
            "lightBits2": _safe_int(fd.lightBits2),
            "lightBits3": _safe_int(fd.lightBits3),
            "ChaffCount": _safe_float(fd.ChaffCount),
            "FlareCount": _safe_float(fd.FlareCount),
            "NoseGearPos": gear_nose,
            "LeftGearPos": gear_left,
            "RightGearPos": gear_right,
            "AdiIlsHorPos": _safe_float(fd.AdiIlsHorPos),
            "AdiIlsVerPos": _safe_float(fd.AdiIlsVerPos),
            "courseState": _safe_int(fd.courseState),
            "headingState": _safe_int(fd.headingState),
            "totalStates": _safe_int(fd.totalStates),
            "courseDeviation": _safe_float(fd.courseDeviation),
            "desiredCourse": _safe_float(fd.desiredCourse),
            "distanceToBeacon": _safe_float(fd.distanceToBeacon),
            "bearingToBeacon": _safe_float(fd.bearingToBeacon),
            "currentHeading": _safe_float(fd.currentHeading),
            "desiredHeading": _safe_float(fd.desiredHeading),
            "deviationLimit": _safe_float(fd.deviationLimit),
            "halfDeviationLimit": _safe_float(fd.halfDeviationLimit),
            "localizerCourse": _safe_float(fd.localizerCourse),
            "airbaseX": _safe_float(fd.airbaseX),
            "airbaseY": _safe_float(fd.airbaseY),
            "totalValues": _safe_float(fd.totalValues),
            "TrimPitch": _safe_float(fd.TrimPitch),
            "TrimRoll": _safe_float(fd.TrimRoll),
            "TrimYaw": _safe_float(fd.TrimYaw),
            "hsiBits": _safe_int(fd.hsiBits),
            "UFCTChan": _safe_int(fd.UFCTChan),
            "AUXTChan": _safe_int(fd.AUXTChan),
            "RwrObjectCount": _safe_int(fd.RwrObjectCount),
            "fwd": _safe_float(fd.fwd),
            "aft": _safe_float(fd.aft),
            "total": _safe_float(fd.total),
            "VersionNum": _safe_int(fd.VersionNum),
            "headX": _safe_float(fd.headX),
            "headY": _safe_float(fd.headY),
            "headZ": _safe_float(fd.headZ),
        }

    return payload


def main() -> int:
    args = parse_args()

    if sys.platform != "win32":
        print("This script must run on Windows (Falcon BMS host).", file=sys.stderr)
        return 2

    sample_size = ctypes.sizeof(FlightDataLegacy)
    period = 1.0 / max(1.0, args.hz)

    try:
        mapping = _open_mapping(args.area_name, sample_size)
    except OSError as exc:
        print(
            (
                f"Failed to open shared memory '{args.area_name}': {exc}\n"
                "Falcon BMSを起動して3Dコクピットに入り、Shared Memory出力が有効か確認してください。"
            ),
            file=sys.stderr,
        )
        return 1

    if len(mapping) < sample_size:
        print(
            (
                f"Shared memory '{args.area_name}' is smaller than expected "
                f"({len(mapping)} < {sample_size}).\n"
                "Falcon BMS.cfg の g_bSharedMemV2 設定を確認してください。"
            ),
            file=sys.stderr,
        )
        try:
            mapping.close()
        except OSError:
            pass
        return 1

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    start_ts = time.time()
    sent = 0

    try:
        while True:
            now = time.time()
            elapsed = now - start_ts
            if args.duration > 0.0 and elapsed >= args.duration:
                break

            raw = mapping[:sample_size]
            fd = FlightDataLegacy.from_buffer_copy(raw)
            payload = _build_payload(
                fd,
                aircraft=args.aircraft,
                area_name=args.area_name,
                invert_z=args.invert_z,
                include_raw=not args.no_raw,
                send_hz=args.hz,
                adi_pwm_center=args.adi_pwm_center,
                adi_pwm_max=args.adi_pwm_max,
                adi_pwm_scale=args.adi_pwm_scale,
                adi_pwm_invert_localizer=args.adi_pwm_invert_localizer,
                adi_pwm_invert_glideslope=args.adi_pwm_invert_glideslope,
            )
            payload["ts_unix"] = now
            payload["seq"] = sent

            msg = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            sock.sendto(msg.encode("utf-8"), (args.host, args.port))
            if args.print_json:
                print(msg, flush=True)

            sent += 1
            time.sleep(period)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            mapping.close()
        except OSError:
            pass
        sock.close()

    print(f"bridge_done sent={sent} dest={args.host}:{args.port}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
