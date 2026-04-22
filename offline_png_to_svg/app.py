from __future__ import annotations

import base64
import html
import importlib
import io
import os
import struct
import tempfile
import zipfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024  # 40MB request limit
PNG_EXTENSIONS = {".png"}
SVG_EXTENSIONS = {".svg"}
SUPPORTED_MODES = {"png_to_svg", "png_to_stl", "svg_to_stl"}


def _default_context() -> dict[str, object]:
    return {
        "mode": "png_to_svg",
        "extrusion_mm": 2.0,
        "stl_width_mm": 100.0,
        "stl_relief_mm": 5.0,
        "stl_base_mm": 2.0,
        "stl_smooth_passes": 1,
        "stl_max_pixels": 256,
        "stl_invert": False,
        "stl_no_background": False,
        "error_details": [],
        # PNG→SVG options
        "svg_method": "trace",
        "svg_color_mode": "color",
        "svg_num_colors": 4,
        "svg_filter_speckle": 4,
        "svg_corner_threshold": 60,
        "svg_length_threshold": 4.0,
        "svg_bg_remove": True,
        "svg_bg_threshold": 22,
        "svg_cleanup_strength": 35,
        "svg_sharpness": 1.35,
        "svg_contrast": 1.15,
        "svg_denoise": 0.5,
        "svg_output_bg": "transparent",
    }


def _is_png(file_path: Path) -> bool:
    """Validate file signature to ensure uploads are actually PNG files."""
    with file_path.open("rb") as f:
        signature = f.read(8)
    return signature == b"\x89PNG\r\n\x1a\n"


def _png_dimensions(file_path: Path) -> tuple[int, int]:
    """Read width and height from PNG IHDR chunk without external dependencies."""
    with file_path.open("rb") as f:
        data = f.read(24)

    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a valid PNG file")

    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _is_svg(file_path: Path) -> bool:
    """Basic SVG validation by checking for an <svg tag near the file start."""
    snippet = file_path.read_bytes()[:8192].decode("utf-8", errors="ignore").lower()
    return "<svg" in snippet


def _image_from_rembg_output(output_obj):
    image_module = importlib.import_module("PIL.Image")

    if isinstance(output_obj, (bytes, bytearray)):
        with image_module.open(io.BytesIO(output_obj)) as out_img:
            return out_img.convert("RGBA")

    if hasattr(output_obj, "convert"):
        return output_obj.convert("RGBA")

    raise RuntimeError("Unexpected output from rembg remove()")


def _preprocess_png_for_svg(
    input_png: Path,
    output_png: Path,
    *,
    bg_remove: bool,
    bg_threshold: int,
    cleanup_strength: int,
    sharpness: float,
    contrast: float,
    denoise: float,
    output_bg: str,
    color_mode: str,
    num_colors: int,
) -> None:
    image_module = importlib.import_module("PIL.Image")
    image_filter_module = importlib.import_module("PIL.ImageFilter")
    image_enhance_module = importlib.import_module("PIL.ImageEnhance")

    with image_module.open(input_png) as src:
        rgba = src.convert("RGBA")

    if bg_remove:
        try:
            rembg = importlib.import_module("rembg")
        except ModuleNotFoundError:
            raise RuntimeError("Background removal requires rembg. Install with: pip install rembg onnxruntime")
        rgba = _image_from_rembg_output(rembg.remove(rgba))

    alpha = rgba.split()[3]
    alpha = alpha.point(lambda p: 255 if p >= bg_threshold else 0)

    if cleanup_strength > 0:
        alpha = alpha.filter(image_filter_module.GaussianBlur(radius=(cleanup_strength / 45.0)))
        alpha = alpha.point(lambda p: 255 if p >= 128 else 0)

    denoise_passes = max(0, int(round(denoise)))
    if denoise_passes > 0:
        for _ in range(denoise_passes):
            rgba = rgba.filter(image_filter_module.MedianFilter(size=3))

    rgb = rgba.convert("RGB")
    rgb = image_enhance_module.Contrast(rgb).enhance(contrast)
    rgb = image_enhance_module.Sharpness(rgb).enhance(sharpness)

    if color_mode == "color":
        rgb = rgb.quantize(colors=max(2, min(16, num_colors))).convert("RGB")

    merged = image_module.merge("RGBA", (*rgb.split(), alpha))

    if output_bg == "white":
        white_bg = image_module.new("RGBA", merged.size, (255, 255, 255, 255))
        result = image_module.alpha_composite(white_bg, merged).convert("RGB")
        result.save(output_png, format="PNG")
    else:
        merged.save(output_png, format="PNG")


def _convert_png_to_svg(input_png: Path, output_svg: Path) -> None:
    """
    Convert PNG to SVG by embedding the PNG bytes inside an SVG container.
    This preserves visual fidelity and works fully offline.
    """
    width, height = _png_dimensions(input_png)

    png_bytes = input_png.read_bytes()
    encoded = base64.b64encode(png_bytes).decode("ascii")

    svg_text = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"{width}\" height=\"{height}\" viewBox=\"0 0 {width} {height}\" version=\"1.1\">
  <image width=\"{width}\" height=\"{height}\" href=\"data:image/png;base64,{encoded}\" />
</svg>
"""

    output_svg.write_text(svg_text, encoding="utf-8")


def _convert_png_to_svg_traced(
    input_png: Path,
    output_svg: Path,
    color_mode: str = "color",
    num_colors: int = 16,
    hierarchical: str = "stacked",
    filter_speckle: int = 4,
    color_precision: int = 6,
    corner_threshold: int = 60,
    length_threshold: float = 4.0,
    splice_threshold: int = 45,
    path_precision: int = 3,
) -> None:
    """
    Vectorize PNG to true SVG paths using vtracer (Rust-based color tracing).
    Produces real vector shapes with color-detected fills instead of an embedded raster.
    """
    try:
        vtracer = importlib.import_module("vtracer")
    except ModuleNotFoundError:
        raise RuntimeError("Vectorized tracing requires vtracer. Install with: pip install vtracer")

    # vtracer only accepts 'color', 'binary', or 'grayscale'
    mode_map = {"color": "color", "grayscale": "grayscale", "bw": "binary"}
    vt_colormode = mode_map.get(color_mode, "color")

    vtracer.convert_image_to_svg_py(
        str(input_png),
        str(output_svg),
        colormode=vt_colormode,
        hierarchical=hierarchical,
        mode="spline",
        filter_speckle=max(1, filter_speckle),
        color_precision=max(1, min(8, color_precision)),
        layer_difference=16,
        corner_threshold=corner_threshold,
        length_threshold=length_threshold,
        max_iterations=10,
        splice_threshold=splice_threshold,
        path_precision=path_precision,
    )


def _convert_png_to_stl(
    input_png: Path,
    output_stl: Path,
    model_width_mm: float,
    relief_height_mm: float,
    base_height_mm: float,
    invert: bool,
    smooth_passes: int,
    max_pixels: int,
    no_background: bool = False,
) -> None:
    """Create STL relief mesh from PNG luminance values."""
    np = importlib.import_module("numpy")
    trimesh = importlib.import_module("trimesh")
    image_module = importlib.import_module("PIL.Image")
    image_filter_module = importlib.import_module("PIL.ImageFilter")

    with image_module.open(input_png) as img:
        gray = img.convert("L")
        width_px, height_px = gray.size
        if width_px < 2 or height_px < 2:
            raise ValueError("Image dimensions are too small for STL conversion")

        scale = min(1.0, max_pixels / max(width_px, height_px))
        new_size = (
            max(2, int(round(width_px * scale))),
            max(2, int(round(height_px * scale))),
        )

        if new_size != gray.size:
            gray = gray.resize(new_size, image_module.Resampling.LANCZOS)

        for _ in range(smooth_passes):
            gray = gray.filter(image_filter_module.BoxBlur(0.8))

        arr = np.asarray(gray, dtype=np.float64) / 255.0

    if invert:
        arr = 1.0 - arr

    rows, cols = arr.shape
    model_depth_mm = model_width_mm * (rows / cols)

    if no_background:
        # Estimate background from image borders and keep only raised foreground.
        border = np.concatenate((arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]))
        bg_level = float(np.median(border))
        signal = np.clip(arr - bg_level, 0.0, 1.0)
        signal[signal < 0.01] = 0.0
        heights = signal * relief_height_mm
    else:
        heights = base_height_mm + (arr * relief_height_mm)

    x_coords = np.linspace(0.0, model_width_mm, cols)
    y_coords = np.linspace(0.0, model_depth_mm, rows)
    xv, yv = np.meshgrid(x_coords, y_coords)

    top_vertices = np.column_stack((xv.ravel(), yv.ravel(), heights.ravel()))
    bottom_vertices = np.column_stack((xv.ravel(), yv.ravel(), np.zeros(rows * cols)))
    vertices = np.vstack((top_vertices, bottom_vertices))

    faces: list[list[int]] = []

    def top_idx(y: int, x: int) -> int:
        return y * cols + x

    def bot_idx(y: int, x: int) -> int:
        return (rows * cols) + y * cols + x

    # Top and bottom surfaces
    for y in range(rows - 1):
        for x in range(cols - 1):
            t00 = top_idx(y, x)
            t10 = top_idx(y, x + 1)
            t01 = top_idx(y + 1, x)
            t11 = top_idx(y + 1, x + 1)

            b00 = bot_idx(y, x)
            b10 = bot_idx(y, x + 1)
            b01 = bot_idx(y + 1, x)
            b11 = bot_idx(y + 1, x + 1)

            faces.append([t00, t10, t11])
            faces.append([t00, t11, t01])

            faces.append([b00, b11, b10])
            faces.append([b00, b01, b11])

    # Side walls to make watertight solid
    for x in range(cols - 1):
        t0 = top_idx(0, x)
        t1 = top_idx(0, x + 1)
        b0 = bot_idx(0, x)
        b1 = bot_idx(0, x + 1)
        faces.append([t0, b1, b0])
        faces.append([t0, t1, b1])

    for x in range(cols - 1):
        t0 = top_idx(rows - 1, x)
        t1 = top_idx(rows - 1, x + 1)
        b0 = bot_idx(rows - 1, x)
        b1 = bot_idx(rows - 1, x + 1)
        faces.append([t0, b0, b1])
        faces.append([t0, b1, t1])

    for y in range(rows - 1):
        t0 = top_idx(y, 0)
        t1 = top_idx(y + 1, 0)
        b0 = bot_idx(y, 0)
        b1 = bot_idx(y + 1, 0)
        faces.append([t0, b0, b1])
        faces.append([t0, b1, t1])

    for y in range(rows - 1):
        t0 = top_idx(y, cols - 1)
        t1 = top_idx(y + 1, cols - 1)
        b0 = bot_idx(y, cols - 1)
        b1 = bot_idx(y + 1, cols - 1)
        faces.append([t0, b1, b0])
        faces.append([t0, t1, b1])

    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces, dtype=np.int64), process=True)
    if mesh.is_empty:
        raise ValueError("Generated STL mesh is empty")

    mesh.export(str(output_stl))


def _extract_embedded_png_from_svg(svg_path: Path):
    """Return decoded PNG bytes if the SVG embeds a raster PNG image, else None."""
    import xml.etree.ElementTree as ET

    DATA_PREFIX = "data:image/png;base64,"
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
    except ET.ParseError:
        return None

    # SVG namespace and unnamespaced <image> elements
    ns_image = "{http://www.w3.org/2000/svg}image"
    xlink_href = "{http://www.w3.org/1999/xlink}href"

    for img in list(root.iter(ns_image)) + list(root.iter("image")):
        href = img.get("href") or img.get(xlink_href) or ""
        if href.startswith(DATA_PREFIX):
            try:
                return base64.b64decode(href[len(DATA_PREFIX):])
            except Exception:
                continue

    return None


def _load_svg_mesh(input_svg: Path, extrusion_mm: float):
    """Extrude SVG vector paths and return a trimesh mesh object."""
    try:
        trimesh = importlib.import_module("trimesh")
    except ModuleNotFoundError:
        raise RuntimeError("SVG to STL requires trimesh. Install with: pip install trimesh shapely mapbox_earcut svg.path")
    if trimesh is None:
        raise RuntimeError("SVG to STL requires trimesh. Install with: pip install trimesh shapely mapbox_earcut svg.path")

    path_2d = trimesh.load_path(str(input_svg))
    if path_2d is None or len(path_2d.entities) == 0:
        raise ValueError("SVG did not contain readable vector paths")

    mesh_or_scene = path_2d.extrude(height=extrusion_mm)

    if isinstance(mesh_or_scene, trimesh.Scene):
        meshes = [g for g in mesh_or_scene.geometry.values() if hasattr(g, "faces")]
        if not meshes:
            raise ValueError("No mesh geometry created from SVG")
        mesh = trimesh.util.concatenate(meshes)
    else:
        mesh = mesh_or_scene

    if mesh is None or mesh.is_empty:
        raise ValueError("Generated STL mesh is empty")

    return mesh


def _convert_svg_to_stl(input_svg: Path, output_stl: Path, extrusion_mm: float) -> None:
    """Extrude SVG vector paths into an STL file.

    If the SVG embeds a raster PNG (e.g. output from PNG→SVG mode) instead of
    vector paths, the embedded PNG is automatically extracted and processed
    through the height-map STL pipeline with default settings.
    """
    png_bytes = _extract_embedded_png_from_svg(input_svg)
    if png_bytes is not None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_png = Path(tmp) / "embedded.png"
            tmp_png.write_bytes(png_bytes)
            _convert_png_to_stl(
                tmp_png,
                output_stl,
                model_width_mm=100.0,
                relief_height_mm=5.0,
                base_height_mm=2.0,
                invert=False,
                smooth_passes=1,
                max_pixels=512,
                no_background=False,
            )
        return

    mesh = _load_svg_mesh(input_svg, extrusion_mm)
    mesh.export(str(output_stl))


def _mesh_preview_payload(mesh, max_faces: int = 6000) -> dict[str, object]:
    """Create a compact JSON-safe mesh payload for browser preview rendering."""
    np = importlib.import_module("numpy")

    faces = mesh.faces
    if len(faces) == 0:
        raise ValueError("Generated mesh has no faces")

    if len(faces) > max_faces:
        idx = np.linspace(0, len(faces) - 1, num=max_faces, dtype=np.int64)
        faces = faces[idx]

    used_vertices = np.unique(faces.reshape(-1))
    remap = {int(old_idx): int(new_idx) for new_idx, old_idx in enumerate(used_vertices.tolist())}

    compact_vertices = mesh.vertices[used_vertices]
    compact_faces = [[remap[int(v)] for v in face] for face in faces.tolist()]

    mins = compact_vertices.min(axis=0)
    maxs = compact_vertices.max(axis=0)
    center = (mins + maxs) / 2.0
    span = float((maxs - mins).max())
    if span <= 0:
        span = 1.0

    normalized = (compact_vertices - center) / span
    vertices_list = [[float(v[0]), float(v[1]), float(v[2])] for v in normalized.tolist()]

    return {
        "vertices": vertices_list,
        "triangles": compact_faces,
        "vertex_count": len(vertices_list),
        "triangle_count": len(compact_faces),
    }


@app.get("/")
def index():
    return render_template("index.html", **_default_context())


@app.post("/convert")
def convert():
    context = _default_context()

    mode = request.form.get("mode", "png_to_svg")
    if mode not in SUPPORTED_MODES:
        mode = "png_to_svg"
    context["mode"] = mode

    extrusion_mm_raw = request.form.get("extrusion_mm", "2.0").strip()
    try:
        extrusion_mm = float(extrusion_mm_raw)
        if extrusion_mm <= 0:
            raise ValueError
    except ValueError:
        extrusion_mm = 2.0

    extrusion_mm = min(max(extrusion_mm, 0.1), 100.0)
    context["extrusion_mm"] = extrusion_mm

    def _read_float(name: str, default: float, min_v: float, max_v: float) -> float:
        raw = request.form.get(name, str(default)).strip()
        try:
            value = float(raw)
        except ValueError:
            value = default
        return min(max(value, min_v), max_v)

    def _read_int(name: str, default: int, min_v: int, max_v: int) -> int:
        raw = request.form.get(name, str(default)).strip()
        try:
            value = int(raw)
        except ValueError:
            value = default
        return min(max(value, min_v), max_v)

    stl_width_mm = _read_float("stl_width_mm", 100.0, 10.0, 500.0)
    stl_relief_mm = _read_float("stl_relief_mm", 5.0, 0.1, 100.0)
    stl_base_mm = _read_float("stl_base_mm", 2.0, 0.1, 100.0)
    stl_smooth_passes = _read_int("stl_smooth_passes", 1, 0, 10)
    stl_max_pixels = _read_int("stl_max_pixels", 256, 64, 1024)
    stl_invert = bool(request.form.get("stl_invert"))
    stl_no_background = bool(request.form.get("stl_no_background"))

    # PNG→SVG vectorize options
    svg_method = request.form.get("svg_method", "trace")
    if svg_method not in {"embed", "trace"}:
        svg_method = "trace"
    svg_color_mode_raw = request.form.get("svg_color_mode", "color")
    if svg_color_mode_raw not in {"color", "grayscale", "bw"}:
        svg_color_mode_raw = "color"
    svg_num_colors = _read_int("svg_num_colors", 4, 2, 16)
    svg_filter_speckle = _read_int("svg_filter_speckle", 4, 1, 64)
    svg_corner_threshold = _read_int("svg_corner_threshold", 60, 1, 180)
    svg_length_threshold = _read_float("svg_length_threshold", 4.0, 0.5, 30.0)
    svg_bg_remove = bool(request.form.get("svg_bg_remove"))
    svg_bg_threshold = _read_int("svg_bg_threshold", 22, 0, 255)
    svg_cleanup_strength = _read_int("svg_cleanup_strength", 35, 0, 100)
    svg_sharpness = _read_float("svg_sharpness", 1.35, 0.5, 3.0)
    svg_contrast = _read_float("svg_contrast", 1.15, 0.5, 3.0)
    svg_denoise = _read_float("svg_denoise", 0.5, 0.0, 3.0)
    svg_output_bg = request.form.get("svg_output_bg", "transparent")
    if svg_output_bg not in {"transparent", "white"}:
        svg_output_bg = "transparent"

    context.update(
        {
            "stl_width_mm": stl_width_mm,
            "stl_relief_mm": stl_relief_mm,
            "stl_base_mm": stl_base_mm,
            "stl_smooth_passes": stl_smooth_passes,
            "stl_max_pixels": stl_max_pixels,
            "stl_invert": stl_invert,
            "stl_no_background": stl_no_background,
            "svg_method": svg_method,
            "svg_color_mode": svg_color_mode_raw,
            "svg_num_colors": svg_num_colors,
            "svg_filter_speckle": svg_filter_speckle,
            "svg_corner_threshold": svg_corner_threshold,
            "svg_length_threshold": svg_length_threshold,
            "svg_bg_remove": svg_bg_remove,
            "svg_bg_threshold": svg_bg_threshold,
            "svg_cleanup_strength": svg_cleanup_strength,
            "svg_sharpness": svg_sharpness,
            "svg_contrast": svg_contrast,
            "svg_denoise": svg_denoise,
            "svg_output_bg": svg_output_bg,
        }
    )

    files = request.files.getlist("files")
    if not files:
        expected = "SVG" if mode == "svg_to_stl" else "PNG"
        return render_template(
            "index.html",
            **context,
            error=f"Please choose at least one {expected} file.",
        )

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        output_dir_name = "svg_output" if mode == "png_to_svg" else "stl_output"
        output_dir = temp_dir / output_dir_name
        output_dir.mkdir(parents=True, exist_ok=True)

        converted_count = 0
        skipped: list[str] = []
        error_details: list[str] = []

        for file_storage in files:
            original_name = file_storage.filename or ""
            safe_name = secure_filename(original_name)

            if not safe_name:
                skipped.append(original_name or "(blank filename)")
                error_details.append(f"{original_name or '(blank filename)'}: Invalid filename")
                continue

            ext = Path(safe_name).suffix.lower()
            if mode in {"png_to_svg", "png_to_stl"} and ext not in PNG_EXTENSIONS:
                skipped.append(original_name)
                error_details.append(f"{original_name}: Expected .png file")
                continue

            if mode == "svg_to_stl" and ext not in SVG_EXTENSIONS:
                skipped.append(original_name)
                error_details.append(f"{original_name}: Expected .svg file")
                continue

            input_path = temp_dir / safe_name
            file_storage.save(input_path)

            try:
                if mode == "png_to_svg":
                    if not _is_png(input_path):
                        skipped.append(original_name)
                        error_details.append(f"{original_name}: File is not a valid PNG")
                        continue

                    preprocessed_path = temp_dir / f"{Path(safe_name).stem}__preprocessed.png"
                    _preprocess_png_for_svg(
                        input_path,
                        preprocessed_path,
                        bg_remove=svg_bg_remove,
                        bg_threshold=svg_bg_threshold,
                        cleanup_strength=svg_cleanup_strength,
                        sharpness=svg_sharpness,
                        contrast=svg_contrast,
                        denoise=svg_denoise,
                        output_bg=svg_output_bg,
                        color_mode=svg_color_mode_raw,
                        num_colors=svg_num_colors,
                    )

                    output_name = f"{Path(safe_name).stem}.svg"
                    output_path = output_dir / output_name
                    if svg_method == "trace":
                        _convert_png_to_svg_traced(
                            preprocessed_path,
                            output_path,
                            color_mode=svg_color_mode_raw,
                            num_colors=svg_num_colors,
                            filter_speckle=svg_filter_speckle,
                            corner_threshold=svg_corner_threshold,
                            length_threshold=svg_length_threshold,
                        )
                    else:
                        _convert_png_to_svg(preprocessed_path, output_path)
                    converted_count += 1
                    continue

                if mode == "svg_to_stl":
                    if not _is_svg(input_path):
                        skipped.append(original_name)
                        error_details.append(f"{original_name}: File is not a valid SVG")
                        continue

                    output_name = f"{Path(safe_name).stem}.stl"
                    output_path = output_dir / output_name
                    _convert_svg_to_stl(input_path, output_path, extrusion_mm)
                    converted_count += 1
                    continue

                if mode == "png_to_stl":
                    if not _is_png(input_path):
                        skipped.append(original_name)
                        error_details.append(f"{original_name}: File is not a valid PNG")
                        continue

                    output_name = f"{Path(safe_name).stem}.stl"
                    output_path = output_dir / output_name
                    _convert_png_to_stl(
                        input_path,
                        output_path,
                        model_width_mm=stl_width_mm,
                        relief_height_mm=stl_relief_mm,
                        base_height_mm=stl_base_mm,
                        invert=stl_invert,
                        smooth_passes=stl_smooth_passes,
                        max_pixels=stl_max_pixels,
                        no_background=stl_no_background,
                    )
                    converted_count += 1
                    continue

            except Exception as exc:
                skipped.append(original_name)
                reason = str(exc).strip()
                if not reason:
                    reason = exc.__class__.__name__
                error_details.append(f"{original_name}: {reason}")

        if converted_count == 0:
            skip_text = ", ".join(html.escape(s) for s in skipped) if skipped else "No valid files were uploaded."
            details_text = " | ".join(html.escape(d) for d in error_details) if error_details else ""
            full_error = f"No files were converted. Skipped: {skip_text}"
            if details_text:
                full_error = f"{full_error} | Details: {details_text}"
            context["error_details"] = error_details
            return render_template(
                "index.html",
                **context,
                error=full_error,
            )

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            pattern = "*.svg" if mode == "png_to_svg" else "*.stl"
            for output_file in sorted(output_dir.glob(pattern)):
                zf.write(output_file, arcname=output_file.name)

        zip_buffer.seek(0)
        if mode == "png_to_svg":
            download_name = "offline_png_to_svg_results.zip"
        elif mode == "png_to_stl":
            download_name = "offline_png_to_stl_results.zip"
        else:
            download_name = "offline_svg_to_stl_results.zip"
        return send_file(
            zip_buffer,
            as_attachment=True,
            download_name=download_name,
            mimetype="application/zip",
        )


@app.post("/preview-svg-stl")
def preview_svg_stl():
    file_storage = request.files.get("file")
    if not file_storage or not file_storage.filename:
        return jsonify({"ok": False, "error": "Please choose an SVG file for preview."}), 400

    safe_name = secure_filename(file_storage.filename)
    if not safe_name or Path(safe_name).suffix.lower() not in SVG_EXTENSIONS:
        return jsonify({"ok": False, "error": "Expected an .svg file for SVG to STL preview."}), 400

    extrusion_mm_raw = request.form.get("extrusion_mm", "2.0").strip()
    try:
        extrusion_mm = float(extrusion_mm_raw)
        if extrusion_mm <= 0:
            raise ValueError
    except ValueError:
        extrusion_mm = 2.0

    extrusion_mm = min(max(extrusion_mm, 0.1), 100.0)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir_str:
        input_path = Path(temp_dir_str) / safe_name
        file_storage.save(input_path)

        if not _is_svg(input_path):
            return jsonify({"ok": False, "error": "File is not a valid SVG."}), 400

        try:
            mesh = _load_svg_mesh(input_path, extrusion_mm)
            payload = _mesh_preview_payload(mesh)
            return jsonify({
                "ok": True,
                "mesh": payload,
                "extrusion_mm": extrusion_mm,
            })
        except Exception as exc:
            reason = str(exc).strip() or exc.__class__.__name__
            return jsonify({"ok": False, "error": reason}), 400


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5055"))
    app.run(host="127.0.0.1", port=port, debug=False)
