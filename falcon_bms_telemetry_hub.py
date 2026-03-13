#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import socket
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

MS_TO_KT = 1.94384449


def _safe_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _json_default(value: Any) -> str:
    return str(value)


def _preview_text(text: str, max_len: int = 280) -> str:
    compact = " ".join(text.strip().split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."


def _summarize_value(value: Any, max_len: int = 140) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return f"{value:.6g}" if isinstance(value, float) else str(value)
    if value is None:
        return "null"
    if isinstance(value, str):
        one_line = " ".join(value.strip().split())
        if len(one_line) <= max_len:
            return one_line
        return one_line[: max_len - 3] + "..."
    try:
        text = json.dumps(value, ensure_ascii=False, default=_json_default)
    except TypeError:
        text = str(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def _flatten(
    value: Any,
    *,
    prefix: str,
    out: dict[str, Any],
    depth: int,
    max_depth: int,
    max_items: int,
) -> None:
    if len(out) >= max_items:
        return
    if depth > max_depth:
        if prefix:
            out[prefix] = "<max-depth>"
        return

    if isinstance(value, dict):
        for key, nested in value.items():
            if len(out) >= max_items:
                break
            key_str = str(key)
            path = f"{prefix}.{key_str}" if prefix else key_str
            _flatten(nested, prefix=path, out=out, depth=depth + 1, max_depth=max_depth, max_items=max_items)
        return

    if isinstance(value, list):
        for idx, nested in enumerate(value):
            if len(out) >= max_items:
                break
            path = f"{prefix}[{idx}]" if prefix else f"[{idx}]"
            _flatten(nested, prefix=path, out=out, depth=depth + 1, max_depth=max_depth, max_items=max_items)
        return

    if prefix:
        out[prefix] = value


@dataclass
class KeyEntry:
    value: Any
    value_text: str
    updated_ts: float
    kind: str


class TelemetryStore:
    def __init__(self, *, ndjson_path: Optional[Path], history_sec: float, max_keys: int) -> None:
        self._lock = threading.Lock()
        self._start_ts = time.time()
        self._packet_count = 0
        self._byte_count = 0
        self._last_rx_ts = 0.0
        self._last_source = "-"
        self._last_kind = "-"
        self._last_preview = "-"
        self._last_payload: dict[str, Any] = {}

        self._kind_counts: Counter[str] = Counter()
        self._latest_by_kind: dict[str, dict[str, Any]] = {}
        self._recent_packets: deque[dict[str, Any]] = deque(maxlen=200)
        self._history: deque[dict[str, float]] = deque(maxlen=4000)
        self._history_sec = history_sec

        self._latest_metrics: dict[str, Any] = {
            "aircraft": "-",
            "ias_kt": None,
            "tas_kt": None,
            "mach": None,
            "pitch_deg": None,
            "bank_deg": None,
            "yaw_deg": None,
            "aoa_deg": None,
            "beta_deg": None,
            "g_load": None,
            "asl_m": None,
            "agl_m": None,
            "fuel_total_lb": None,
            "rpm_pct": None,
            "adi_loc_norm": None,
            "adi_loc_pwm_raw": None,
            "adi_gs_norm": None,
            "adi_gs_pwm_raw": None,
            "gear_left": None,
            "gear_nose": None,
            "gear_right": None,
            "gear_state": "UNKNOWN",
            "version_num": None,
        }

        self._max_keys = max(200, max_keys)
        self._keys: dict[str, KeyEntry] = {}

        self._ndjson_path = ndjson_path
        self._ndjson_fh = None
        if ndjson_path is not None:
            ndjson_path.parent.mkdir(parents=True, exist_ok=True)
            self._ndjson_fh = ndjson_path.open("a", encoding="utf-8")

    def close(self) -> None:
        with self._lock:
            if self._ndjson_fh is not None:
                self._ndjson_fh.flush()
                self._ndjson_fh.close()
                self._ndjson_fh = None

    def ingest(self, data: bytes, addr: tuple[str, int]) -> None:
        now = time.time()
        source = f"{addr[0]}:{addr[1]}"
        decoded: Optional[str]
        try:
            decoded = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            decoded = None

        payload: Optional[dict[str, Any]] = None
        if decoded is not None:
            try:
                loaded = json.loads(decoded)
                if isinstance(loaded, dict):
                    payload = loaded
            except json.JSONDecodeError:
                payload = None

        kind = self._infer_kind(payload)

        with self._lock:
            self._packet_count += 1
            self._byte_count += len(data)
            self._last_rx_ts = now
            self._last_source = source
            self._last_kind = kind
            self._last_preview = _preview_text(decoded) if decoded is not None else f"<binary {len(data)} bytes>"
            if payload is not None:
                self._last_payload = payload

            self._kind_counts[kind] += 1
            self._recent_packets.appendleft(
                {
                    "ts": now,
                    "kind": kind,
                    "bytes": len(data),
                    "source": source,
                    "preview": self._last_preview,
                }
            )

            if payload is not None:
                self._latest_by_kind[kind] = payload
                self._update_from_payload(now, payload, kind)

            if self._ndjson_fh is not None:
                record = {
                    "ts": now,
                    "source": source,
                    "len": len(data),
                    "kind": kind,
                    "text": decoded,
                    "payload": payload,
                }
                self._ndjson_fh.write(json.dumps(record, ensure_ascii=False, default=_json_default) + "\n")
                self._ndjson_fh.flush()

    def _infer_kind(self, payload: Optional[dict[str, Any]]) -> str:
        if payload is None:
            return "unknown"
        root_kind = payload.get("kind")
        if isinstance(root_kind, str) and root_kind.strip():
            return root_kind.strip()
        meta = payload.get("meta")
        if isinstance(meta, dict):
            source = meta.get("source")
            if isinstance(source, str) and source.strip():
                return source.strip()
        return "telemetry"

    def _update_from_payload(self, now: float, payload: dict[str, Any], kind: str) -> None:
        root_aircraft = payload.get("aircraft")
        if isinstance(root_aircraft, str) and root_aircraft.strip():
            self._latest_metrics["aircraft"] = root_aircraft.strip()

        flat: dict[str, Any] = {}
        _flatten(payload, prefix="", out=flat, depth=0, max_depth=8, max_items=8000)

        if flat:
            for key, value in flat.items():
                self._keys[key] = KeyEntry(
                    value=value,
                    value_text=_summarize_value(value),
                    updated_ts=now,
                    kind=kind,
                )

            if len(self._keys) > self._max_keys:
                ordered = sorted(self._keys.items(), key=lambda item: item[1].updated_ts, reverse=True)
                keep = dict(ordered[: self._max_keys])
                self._keys = keep

        metrics = self._extract_metrics(flat)
        for key, value in metrics.items():
            if value is not None:
                self._latest_metrics[key] = value

        history_point: dict[str, float] = {"ts": now}
        for metric_key in (
            "ias_kt",
            "tas_kt",
            "mach",
            "pitch_deg",
            "bank_deg",
            "yaw_deg",
            "aoa_deg",
            "g_load",
            "asl_m",
            "fuel_total_lb",
            "rpm_pct",
        ):
            v = self._latest_metrics.get(metric_key)
            if isinstance(v, (int, float)):
                history_point[metric_key] = float(v)

        if len(history_point) > 1:
            self._history.append(history_point)

        cutoff = now - self._history_sec
        while self._history and self._history[0].get("ts", 0.0) < cutoff:
            self._history.popleft()

    def _extract_metrics(self, flat: dict[str, Any]) -> dict[str, Optional[float]]:
        def pick_float(paths: list[str]) -> Optional[float]:
            for path in paths:
                if path in flat:
                    value = _safe_float(flat[path])
                    if value is not None:
                        return value
            return None

        ias_ms = pick_float([
            "speed.ias_ms",
            "frame.speed.ias_ms",
        ])
        tas_ms = pick_float([
            "speed.tas_ms",
            "frame.speed.tas_ms",
        ])
        mach = pick_float([
            "aero.mach",
            "frame.aero.mach",
            "falcon_raw.mach",
        ])
        pitch_deg = pick_float([
            "attitude.pitch_deg",
            "frame.attitude.pitch_deg",
        ])
        bank_deg = pick_float([
            "attitude.bank_deg",
            "frame.attitude.bank_deg",
        ])
        yaw_deg = pick_float([
            "attitude.yaw_deg",
            "frame.attitude.yaw_deg",
        ])
        aoa_deg = pick_float([
            "aero.aoa_deg",
            "frame.aero.aoa_deg",
            "falcon_raw.alpha",
        ])
        beta_deg = pick_float([
            "aero.beta_deg",
            "frame.aero.beta_deg",
            "falcon_raw.beta",
        ])
        g_load = pick_float([
            "aero.g_load",
            "frame.aero.g_load",
            "falcon_raw.gs",
        ])
        asl_m = pick_float([
            "altitude.asl_m",
            "frame.altitude.asl_m",
        ])
        agl_m = pick_float([
            "altitude.agl_m",
            "frame.altitude.agl_m",
        ])

        fuel_total_lb = pick_float([
            "fuel.total_lb",
            "frame.fuel.total_lb",
            "falcon_raw.total",
        ])
        rpm_pct = pick_float([
            "engine.rpm_pct",
            "frame.engine.rpm_pct",
            "falcon_raw.rpm",
        ])
        adi_loc_norm = pick_float([
            "frame.navigation.adi_pwm.localizer.normalized",
        ])
        adi_loc_pwm_raw = pick_float([
            "frame.navigation.adi_pwm.localizer.pwm_raw",
        ])
        adi_gs_norm = pick_float([
            "frame.navigation.adi_pwm.glideslope.normalized",
        ])
        adi_gs_pwm_raw = pick_float([
            "frame.navigation.adi_pwm.glideslope.pwm_raw",
        ])

        gear_left = pick_float(["gear.left", "frame.gear.left", "falcon_raw.LeftGearPos"])
        gear_nose = pick_float(["gear.nose", "frame.gear.nose", "falcon_raw.NoseGearPos"])
        gear_right = pick_float(["gear.right", "frame.gear.right", "falcon_raw.RightGearPos"])

        gear_state: Optional[str] = None
        for key in ("gear.state", "frame.gear.state"):
            if key in flat:
                s = str(flat[key]).strip()
                if s:
                    gear_state = s
                    break

        vals = [x for x in (gear_left, gear_nose, gear_right) if x is not None]
        if gear_state is None and vals:
            avg = sum(vals) / len(vals)
            if avg > 0.9:
                gear_state = "DOWN"
            elif avg < 0.1:
                gear_state = "UP"
            else:
                gear_state = "TRANSIT"

        version_num = pick_float(["meta.version_num", "falcon_raw.VersionNum"])

        extracted: dict[str, Optional[float]] = {
            "ias_kt": ias_ms * MS_TO_KT if ias_ms is not None else None,
            "tas_kt": tas_ms * MS_TO_KT if tas_ms is not None else None,
            "mach": mach,
            "pitch_deg": pitch_deg,
            "bank_deg": bank_deg,
            "yaw_deg": yaw_deg,
            "aoa_deg": aoa_deg,
            "beta_deg": beta_deg,
            "g_load": g_load,
            "asl_m": asl_m,
            "agl_m": agl_m,
            "fuel_total_lb": fuel_total_lb,
            "rpm_pct": rpm_pct,
            "adi_loc_norm": adi_loc_norm,
            "adi_loc_pwm_raw": adi_loc_pwm_raw,
            "adi_gs_norm": adi_gs_norm,
            "adi_gs_pwm_raw": adi_gs_pwm_raw,
            "gear_left": gear_left,
            "gear_nose": gear_nose,
            "gear_right": gear_right,
            "version_num": version_num,
        }

        if gear_state is not None:
            self._latest_metrics["gear_state"] = gear_state

        return extracted

    def snapshot(self, *, query: str, limit: int) -> dict[str, Any]:
        now = time.time()
        limit = max(50, min(8000, limit))
        query_l = query.lower().strip()

        with self._lock:
            uptime = max(0.0, now - self._start_ts)
            rx_age = now - self._last_rx_ts if self._last_rx_ts > 0 else None

            keys = []
            ordered_keys = sorted(self._keys.items(), key=lambda item: item[0].lower())
            for key, entry in ordered_keys:
                if query_l and query_l not in key.lower() and query_l not in entry.value_text.lower():
                    continue
                keys.append(
                    {
                        "key": key,
                        "value": entry.value_text,
                        "kind": entry.kind,
                        "age_sec": max(0.0, now - entry.updated_ts),
                    }
                )
                if len(keys) >= limit:
                    break

            history = []
            for point in self._history:
                row = {"t_sec": max(0.0, point.get("ts", now) - now)}
                for k in (
                    "ias_kt",
                    "tas_kt",
                    "mach",
                    "pitch_deg",
                    "bank_deg",
                    "yaw_deg",
                    "aoa_deg",
                    "g_load",
                    "asl_m",
                    "fuel_total_lb",
                    "rpm_pct",
                ):
                    if k in point:
                        row[k] = point[k]
                history.append(row)

            latest_by_kind = {}
            for kind, payload in self._latest_by_kind.items():
                latest_by_kind[kind] = {
                    "seq": payload.get("seq"),
                    "ts_unix": payload.get("ts_unix"),
                    "aircraft": payload.get("aircraft"),
                    "preview": _summarize_value(payload.get("frame"), 220),
                }

            return {
                "stats": {
                    "uptime_sec": uptime,
                    "packet_count": self._packet_count,
                    "byte_count": self._byte_count,
                    "last_rx_age_sec": rx_age,
                    "last_source": self._last_source,
                    "last_kind": self._last_kind,
                },
                "kind_counts": dict(self._kind_counts),
                "latest_metrics": dict(self._latest_metrics),
                "key_count": len(self._keys),
                "keys": keys,
                "history": history,
                "recent_packets": list(self._recent_packets),
                "latest_by_kind": latest_by_kind,
                "last_preview": self._last_preview,
                "last_payload": self._last_payload,
            }


class UdpReceiver(threading.Thread):
    def __init__(self, *, bind_host: str, port: int, store: TelemetryStore) -> None:
        super().__init__(daemon=True)
        self._bind_host = bind_host
        self._port = port
        self._store = store
        self._stop = threading.Event()
        self._socket: Optional[socket.socket] = None

    def stop(self) -> None:
        self._stop.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket = sock
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self._bind_host, self._port))
        sock.settimeout(0.5)

        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            self._store.ingest(data, addr)


class TelemetryHttpHandler(BaseHTTPRequestHandler):
    store: TelemetryStore
    web_root: Path

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/snapshot":
            params = parse_qs(parsed.query)
            q = params.get("q", [""])[0]
            try:
                limit = int(params.get("limit", ["1200"])[0])
            except ValueError:
                limit = 1200
            snapshot = self.store.snapshot(query=q, limit=limit)
            self._send_json(snapshot)
            return

        if path == "/":
            self._serve_file("index.html", content_type="text/html; charset=utf-8")
            return

        if path == "/app.js":
            self._serve_file("app.js", content_type="application/javascript; charset=utf-8")
            return

        if path == "/styles.css":
            self._serve_file("styles.css", content_type="text/css; charset=utf-8")
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _send_json(self, obj: Any) -> None:
        payload = json.dumps(obj, ensure_ascii=False, default=_json_default).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _serve_file(self, name: str, *, content_type: str) -> None:
        target = self.web_root / name
        if not target.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Missing file")
            return
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Falcon BMS telemetry UDP receiver + browser dashboard")
    parser.add_argument("--udp-bind", default="0.0.0.0", help="UDP bind host (default: 0.0.0.0)")
    parser.add_argument("--udp-port", type=int, default=16600, help="UDP port to receive telemetry (default: 16600)")
    parser.add_argument("--http-bind", default="0.0.0.0", help="HTTP bind host (default: 0.0.0.0)")
    parser.add_argument("--http-port", type=int, default=8767, help="HTTP port for browser UI (default: 8767)")
    parser.add_argument("--history-sec", type=float, default=120.0, help="History window for chart (default: 120)")
    parser.add_argument("--max-keys", type=int, default=10000, help="Max retained flattened keys (default: 10000)")
    parser.add_argument("--out", default="", help="Optional NDJSON output path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    out_path = Path(args.out) if args.out else None

    store = TelemetryStore(ndjson_path=out_path, history_sec=args.history_sec, max_keys=args.max_keys)
    udp = UdpReceiver(bind_host=args.udp_bind, port=args.udp_port, store=store)
    udp.start()

    handler_cls = TelemetryHttpHandler
    handler_cls.store = store
    handler_cls.web_root = Path(__file__).resolve().parent / "web"

    server = ThreadingHTTPServer((args.http_bind, args.http_port), handler_cls)

    print(
        f"falcon_hub_started udp={args.udp_bind}:{args.udp_port} http=http://{args.http_bind}:{args.http_port}",
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        udp.stop()
        udp.join(timeout=1.0)
        store.close()

    print("falcon_hub_stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
