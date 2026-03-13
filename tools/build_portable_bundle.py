#!/usr/bin/env python3
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = PROJECT_ROOT / "dist"
BUNDLE_NAME = "falcon-bms-browser-telemetry-portable"
BUNDLE_DIR = DIST_DIR / BUNDLE_NAME
ZIP_PATH = DIST_DIR / f"{BUNDLE_NAME}.zip"

FILES = [
    "README.md",
    "falcon_bms_udp_bridge.py",
    "falcon_bms_telemetry_hub.py",
    "falcon_bms_mock_sender.py",
]

DIRS = [
    "web",
    "launchers",
]


def copy_tree(src: Path, dst: Path) -> int:
    count = 0
    for path in src.rglob("*"):
        if path.is_dir():
            continue
        rel = path.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    return count


def build_bundle() -> None:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    if BUNDLE_DIR.exists():
        shutil.rmtree(BUNDLE_DIR)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)

    copied = 0
    for rel_path in FILES:
        src = PROJECT_ROOT / rel_path
        dst = BUNDLE_DIR / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1

    for rel_dir in DIRS:
        copied += copy_tree(PROJECT_ROOT / rel_dir, BUNDLE_DIR / rel_dir)

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in BUNDLE_DIR.rglob("*"):
            if path.is_dir():
                continue
            zf.write(path, path.relative_to(BUNDLE_DIR.parent))

    print(f"bundle_dir={BUNDLE_DIR}")
    print(f"bundle_zip={ZIP_PATH}")
    print(f"copied_files={copied}")


if __name__ == "__main__":
    build_bundle()
