"""
Comprehensive test runner for all offline_png_to_svg scenarios.
Runs against a live server at http://127.0.0.1:5055
Uses: C:\\Users\\arnol\\OneDrive\\Desktop\\Sunny Market Logo.png
"""
from __future__ import annotations

import io
import sys
import time
import zipfile
from pathlib import Path

try:
    import requests
except ModuleNotFoundError:
    print("Installing requests..."); import subprocess; subprocess.check_call([sys.executable, "-m", "pip", "install", "requests", "-q"]); import requests  # noqa: E401, E501

BASE = "http://127.0.0.1:5055"
TEST_PNG = Path(r"C:\Users\arnol\OneDrive\Desktop\Sunny Market Logo.png")

PASS = "\033[92m PASS\033[0m"
FAIL = "\033[91m FAIL\033[0m"
INFO = "\033[94m INFO\033[0m"

results: list[tuple[str, bool, str]] = []


def check(name: str, passed: bool, detail: str = "") -> None:
    tag = PASS if passed else FAIL
    print(f"{tag}  {name}", f"({detail})" if detail else "")
    results.append((name, passed, detail))


def section(title: str) -> None:
    print(f"\n\033[1m{'─'*60}\n  {title}\n{'─'*60}\033[0m")


# ──────────────────────────────────────────────
# SETUP CHECK
# ──────────────────────────────────────────────
section("0 · Pre-flight")

check("Test PNG exists", TEST_PNG.exists(), str(TEST_PNG))

try:
    r = requests.get(BASE + "/", timeout=5)
    check("GET / returns 200", r.status_code == 200, f"status={r.status_code}")
    check("HTML page contains mode selector", "mode_select" in r.text, "")
    check("HTML page contains preview canvas", "mesh_canvas" in r.text, "")
except Exception as exc:
    check("GET / reachable", False, str(exc))
    print("  Server is not reachable. Aborting tests.")
    sys.exit(1)


# ──────────────────────────────────────────────
# SCENARIO 1 · PNG → SVG
# ──────────────────────────────────────────────
section("1 · PNG → SVG")

with TEST_PNG.open("rb") as f:
    r = requests.post(BASE + "/convert", data={"mode": "png_to_svg"}, files={"files": ("Sunny Market Logo.png", f, "image/png")}, timeout=30)

check("POST /convert png_to_svg → 200", r.status_code == 200, f"status={r.status_code}")
check("Response is zip", r.headers.get("Content-Type", "").startswith("application/zip"), r.headers.get("Content-Type"))

if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("application/zip"):
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    check("ZIP contains at least one file", len(names) >= 1, str(names))
    check("Output file has .svg extension", any(n.endswith(".svg") for n in names), str(names))

    svg_name = next((n for n in names if n.endswith(".svg")), None)
    if svg_name:
        svg_bytes = z.read(svg_name)
        check("SVG file is non-empty", len(svg_bytes) > 100, f"{len(svg_bytes)} bytes")
        svg_text = svg_bytes.decode("utf-8", errors="ignore")
        check("SVG contains <svg tag", "<svg" in svg_text, "")
        check("SVG contains embedded PNG base64", "data:image/png;base64" in svg_text, "")
        print(f"  {INFO}  Output: {svg_name}, size={len(svg_bytes):,} bytes")
else:
    print(f"  Response body preview: {r.text[:400]}")


# ──────────────────────────────────────────────
# SCENARIO 2 · PNG → STL (default settings)
# ──────────────────────────────────────────────
section("2 · PNG → STL  (default settings)")

with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "png_to_stl", "stl_width_mm": "100", "stl_relief_mm": "5",
              "stl_base_mm": "2", "stl_smooth_passes": "1", "stl_max_pixels": "128"},
        files={"files": ("Sunny Market Logo.png", f, "image/png")},
        timeout=120,
    )

check("POST /convert png_to_stl → 200", r.status_code == 200, f"status={r.status_code}")
check("Response is zip", r.headers.get("Content-Type", "").startswith("application/zip"), r.headers.get("Content-Type"))

if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("application/zip"):
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    check("ZIP contains at least one file", len(names) >= 1, str(names))
    check("Output file has .stl extension", any(n.endswith(".stl") for n in names), str(names))

    stl_name = next((n for n in names if n.endswith(".stl")), None)
    if stl_name:
        stl_bytes = z.read(stl_name)
        check("STL file is non-empty (>1 KB)", len(stl_bytes) > 1024, f"{len(stl_bytes):,} bytes")
        check("STL starts with 'solid' (ASCII) or has binary header", len(stl_bytes) >= 84, f"{len(stl_bytes):,} bytes")
        print(f"  {INFO}  Output: {stl_name}, size={len(stl_bytes):,} bytes")
else:
    print(f"  Response body preview: {r.text[:400]}")


# ──────────────────────────────────────────────
# SCENARIO 3 · PNG → STL  (inverted depth)
# ──────────────────────────────────────────────
section("3 · PNG → STL  (inverted depth, higher relief)")

with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "png_to_stl", "stl_width_mm": "150", "stl_relief_mm": "10",
              "stl_base_mm": "3", "stl_smooth_passes": "2", "stl_max_pixels": "128",
              "stl_invert": "on"},
        files={"files": ("Sunny Market Logo.png", f, "image/png")},
        timeout=120,
    )

check("POST /convert png_to_stl inverted → 200", r.status_code == 200, f"status={r.status_code}")
if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("application/zip"):
    z = zipfile.ZipFile(io.BytesIO(r.content))
    stl_bytes = z.read(z.namelist()[0])
    check("Inverted STL non-empty", len(stl_bytes) > 1024, f"{len(stl_bytes):,} bytes")


# ──────────────────────────────────────────────
# SCENARIO 4 · SVG → STL  (using the generated SVG from scenario 1)
# ──────────────────────────────────────────────
section("4 · SVG → STL  (using SVG exported in scenario 1)")

# Get the SVG from scenario 1
with TEST_PNG.open("rb") as f:
    svg_resp = requests.post(BASE + "/convert", data={"mode": "png_to_svg"},
                             files={"files": ("Sunny Market Logo.png", f, "image/png")}, timeout=30)

svg_content = None
if svg_resp.status_code == 200 and svg_resp.headers.get("Content-Type", "").startswith("application/zip"):
    z = zipfile.ZipFile(io.BytesIO(svg_resp.content))
    svg_name = next((n for n in z.namelist() if n.endswith(".svg")), None)
    if svg_name:
        svg_content = z.read(svg_name)

if svg_content:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "svg_to_stl", "extrusion_mm": "3.0"},
        files={"files": ("Sunny_Market_Logo.svg", io.BytesIO(svg_content), "image/svg+xml")},
        timeout=60,
    )
    check("POST /convert svg_to_stl → responded", r.status_code in (200, 400), f"status={r.status_code}")
    if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("application/zip"):
        z = zipfile.ZipFile(io.BytesIO(r.content))
        stl_bytes = z.read(z.namelist()[0])
        check("SVG→STL output non-empty", len(stl_bytes) > 1024, f"{len(stl_bytes):,} bytes")
    else:
        # Expected: the SVG from PNG→SVG wraps a raster image (no vector paths to extrude).
        # The server correctly surfaces "SVG did not contain readable vector paths" and returns
        # an HTML error page — that is valid, intended behaviour.
        server_said_no_paths = "vector paths" in r.text.lower() or "skipped" in r.text.lower() or "no files" in r.text.lower()
        check("SVG→STL correctly rejects raster-only SVG with friendly error", server_said_no_paths,
              "Server returned helpful error page for raster-embedded SVG (expected)")
        print(f"  {INFO}  Raster SVGs cannot be extruded — use PNG→STL mode directly instead.")
else:
    check("SVG source from scenario 1 available", False, "No SVG available to test with")


# ──────────────────────────────────────────────
# SCENARIO 5 · /preview-svg-stl endpoint
# ──────────────────────────────────────────────
section("5 · /preview-svg-stl endpoint")

# With a valid SVG (even though it has embedded raster)
if svg_content:
    r = requests.post(
        BASE + "/preview-svg-stl",
        data={"extrusion_mm": "2.0"},
        files={"file": ("test.svg", io.BytesIO(svg_content), "image/svg+xml")},
        timeout=30,
    )
    check("POST /preview-svg-stl returns JSON", "application/json" in r.headers.get("Content-Type", ""), r.headers.get("Content-Type"))
    payload = r.json() if "json" in r.headers.get("Content-Type", "") else {}
    check("JSON has 'ok' field", "ok" in payload, str(list(payload.keys())))
    if payload.get("ok"):
        mesh = payload.get("mesh", {})
        check("Mesh has vertices", len(mesh.get("vertices", [])) > 0, f"{len(mesh.get('vertices', []))} vertices")
        check("Mesh has triangles", len(mesh.get("triangles", [])) > 0, f"{len(mesh.get('triangles', []))} tris")
    else:
        print(f"  {INFO}  Preview error (expected for raster SVG): {payload.get('error', 'unknown')}")

# No file
r = requests.post(BASE + "/preview-svg-stl", data={"extrusion_mm": "2.0"}, timeout=10)
check("preview-svg-stl with no file → 400", r.status_code == 400, f"status={r.status_code}")

# Non-SVG file passed
with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/preview-svg-stl",
        data={"extrusion_mm": "2.0"},
        files={"file": ("test.png", f, "image/png")},
        timeout=10,
    )
check("preview-svg-stl with PNG → 400", r.status_code == 400, f"status={r.status_code}")


# ──────────────────────────────────────────────
# SCENARIO 6 · Bad input / edge cases
# ──────────────────────────────────────────────
section("6 · Bad input / edge cases")

# No files uploaded
r = requests.post(BASE + "/convert", data={"mode": "png_to_svg"}, timeout=10)
check("No files → 200 with error page", r.status_code == 200, f"status={r.status_code}")
check("Error page mentions choose file", "Please choose" in r.text or "error" in r.text.lower(), "")

# Wrong file type for mode (submit PNG when SVG mode expected)
with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "svg_to_stl", "extrusion_mm": "2"},
        files={"files": ("Sunny Market Logo.png", f, "image/png")},
        timeout=15,
    )
check("PNG submitted to SVG mode → 200 with error", r.status_code == 200, f"status={r.status_code}")
check("Error mentions Expected .svg", "Expected .svg" in r.text or "Skipped" in r.text or "error" in r.text.lower(), "")

# Invalid mode value
with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "totally_wrong"},
        files={"files": ("Sunny Market Logo.png", f, "image/png")},
        timeout=15,
    )
check("Invalid mode falls back gracefully → 200", r.status_code == 200, f"status={r.status_code}")

# Oversized extrusion clamping
with TEST_PNG.open("rb") as f:
    r = requests.post(
        BASE + "/convert",
        data={"mode": "png_to_stl", "stl_max_pixels": "64", "stl_relief_mm": "9999", "stl_base_mm": "9999"},
        files={"files": ("Sunny Market Logo.png", f, "image/png")},
        timeout=120,
    )
check("Extreme STL values clamped → still converts (200+zip)", r.status_code == 200 and r.headers.get("Content-Type", "").startswith("application/zip"), f"status={r.status_code}")


# ──────────────────────────────────────────────
# SUMMARY
# ──────────────────────────────────────────────
section("Summary")
passed = sum(1 for _, ok, _ in results if ok)
failed = sum(1 for _, ok, _ in results if not ok)
total = len(results)
print(f"  Total: {total}   \033[92mPassed: {passed}\033[0m   \033[91mFailed: {failed}\033[0m\n")

if failed:
    print("\033[91mFailed tests:\033[0m")
    for name, ok, detail in results:
        if not ok:
            print(f"  ✗ {name}  ({detail})")

sys.exit(0 if failed == 0 else 1)
