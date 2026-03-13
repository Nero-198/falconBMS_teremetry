#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import socket
import time

KT_TO_MS = 0.514444


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Send mock Falcon telemetry JSON over UDP for dashboard testing.")
    p.add_argument("--host", default="127.0.0.1", help="Destination host (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=16600, help="Destination UDP port (default: 16600)")
    p.add_argument("--hz", type=float, default=20.0, help="Send rate in Hz (default: 20)")
    p.add_argument("--duration", type=float, default=0.0, help="Seconds to run (0=forever)")
    p.add_argument("--aircraft", default="F-16CM-50", help="Aircraft label")
    p.add_argument("--print-json", action="store_true", help="Also print each sent JSON")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    period = 1.0 / max(1.0, args.hz)

    start = time.time()
    seq = 0

    try:
        while True:
            now = time.time()
            t = now - start
            if args.duration > 0 and t >= args.duration:
                break

            ias_kt = 310.0 + 40.0 * math.sin(t * 0.4)
            tas_kt = ias_kt + 35.0
            pitch = 3.0 * math.sin(t * 0.7)
            bank = 35.0 * math.sin(t * 0.2)
            yaw = (90.0 + t * 4.0) % 360.0
            asl_m = 1800.0 + 400.0 * math.sin(t * 0.05)
            aoa = 5.0 + 2.0 * math.sin(t * 0.9)
            g = 1.0 + 0.8 * math.sin(t * 0.35)
            rpm = 78.0 + 15.0 * math.sin(t * 0.3)
            fuel_total = max(0.0, 7600.0 - t * 12.5)

            payload = {
                "kind": "falcon_flightdata",
                "seq": seq,
                "ts_unix": now,
                "aircraft": args.aircraft,
                "speed": {
                    "ias_ms": ias_kt * KT_TO_MS,
                    "tas_ms": tas_kt * KT_TO_MS,
                },
                "attitude": {
                    "pitch_deg": pitch,
                    "bank_deg": bank,
                    "yaw_deg": yaw,
                },
                "altitude": {
                    "asl_m": asl_m,
                    "agl_m": max(0.0, asl_m - 450.0),
                },
                "gear": {
                    "left": 0.0,
                    "nose": 0.0,
                    "right": 0.0,
                    "state": "UP",
                },
                "aero": {
                    "aoa_deg": aoa,
                    "beta_deg": 0.2 * math.sin(t * 0.5),
                    "mach": tas_kt / 661.47,
                    "g_load": g,
                },
                "fuel": {
                    "internal_lb": fuel_total * 0.85,
                    "external_lb": fuel_total * 0.15,
                    "total_lb": fuel_total,
                    "epu_lb": 0.0,
                },
                "engine": {
                    "rpm_pct": rpm,
                    "fuel_flow_pph": 12000.0 + 2500.0 * math.sin(t * 0.31),
                    "nozzle_pos": 52.0 + 18.0 * math.sin(t * 0.3),
                    "ftit": 610.0 + 60.0 * math.sin(t * 0.32),
                    "oil_pressure": 56.0 + 3.0 * math.sin(t * 0.41),
                },
                "ded": {
                    "lines": [
                        "  UHF      305.00",
                        f"  STPT      {int((t // 10) % 9) + 1}",
                        "  LAT N35o12.34",
                        "  LNG E139o45.67",
                        "  ENTR",
                    ],
                    "invert": [
                        "0" * 25,
                        "0" * 25,
                        "0" * 25,
                        "0" * 25,
                        "0000111100000000000000000",
                    ],
                },
                "frame": {
                    "speed": {
                        "ias_ms": ias_kt * KT_TO_MS,
                        "tas_ms": tas_kt * KT_TO_MS,
                    },
                    "attitude": {
                        "pitch_deg": pitch,
                        "bank_deg": bank,
                        "yaw_deg": yaw,
                    },
                    "altitude": {
                        "asl_m": asl_m,
                        "agl_m": max(0.0, asl_m - 450.0),
                    },
                    "gear": {
                        "left": 0.0,
                        "nose": 0.0,
                        "right": 0.0,
                        "state": "UP",
                    },
                    "aero": {
                        "aoa_deg": aoa,
                        "beta_deg": 0.2 * math.sin(t * 0.5),
                        "mach": tas_kt / 661.47,
                        "g_load": g,
                    },
                    "fuel": {
                        "total_lb": fuel_total,
                    },
                    "engine": {
                        "rpm_pct": rpm,
                    },
                    "rwr": {
                        "object_count": 2,
                        "contacts": [
                            {
                                "slot": 0,
                                "symbol": 15,
                                "bearing_deg": (90.0 + t * 8.0) % 360.0,
                                "missile_activity": 0,
                                "missile_launch": 0,
                                "selected": True,
                                "lethality": 0.4,
                                "new_detection": False,
                            },
                            {
                                "slot": 1,
                                "symbol": 34,
                                "bearing_deg": (250.0 - t * 6.0) % 360.0,
                                "missile_activity": int((t % 7) > 5),
                                "missile_launch": int((t % 11) > 9),
                                "selected": False,
                                "lethality": 0.8,
                                "new_detection": int((t % 5) < 0.3) == 1,
                            },
                        ],
                    },
                },
                "meta": {
                    "source": "FalconMock",
                    "version_num": 117,
                    "sample_size": 0,
                    "send_hz": args.hz,
                },
            }

            msg = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            sock.sendto(msg.encode("utf-8"), (args.host, args.port))
            if args.print_json:
                print(msg, flush=True)

            seq += 1
            time.sleep(period)
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()

    print(f"mock_sender_done sent={seq} dest={args.host}:{args.port}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
