# Offline File Converter

This is a local Flask app with two conversion modes:
- `PNG -> SVG`
- `PNG -> STL`
- `SVG -> STL`

Upload one or more files and download a ZIP of converted outputs.

## Important notes
- `PNG -> SVG` wraps each PNG image inside an SVG container.
- This preserves visual quality and works fully offline.
- It is not artistic vector tracing.
- `PNG -> STL` creates a 3D relief mesh from image brightness values.
- `SVG -> STL` extrudes SVG paths into a 3D STL mesh using your chosen thickness.

## Run
From workspace root:

```powershell
pip install flask pillow numpy trimesh shapely mapbox_earcut svg.path
python offline_png_to_svg/app.py
```

Then open:

```text
http://127.0.0.1:5055
```

## Batch conversion
Upload multiple files at once. You will receive one ZIP file containing all converted outputs.

## SVG Prep Workflow (3D Print Friendly)

Use `PNG -> SVG` with default `trace` mode for vector output.

New preprocessing controls:
- Auto background removal (AI, optional)
- Manual alpha threshold and edge cleanup
- Contrast and sharpness controls
- Denoise passes
- Output background mode: transparent or white
- Color reduction: 2-16 colors

Recommended presets:
- Logo/stencil: 2-3 colors
- Portrait/simple object: 4 colors
- More detail: 6 colors

## Windows One-Click Launch + Desktop Icon

From workspace root:

```powershell
.\run_svg_editor.bat
```

Create desktop shortcut icon:

```powershell
.\create_svg_editor_shortcut.bat
```

Shortcut name: `SVG Prep Editor`
