import io, zipfile, requests

BASE = "http://127.0.0.1:5055"

# Step 1: get the SVG
with open(r"C:\Users\arnol\OneDrive\Desktop\Sunny Market Logo.png", "rb") as f:
    png_data = f.read()

r = requests.post(
    BASE + "/convert",
    data={"mode": "png_to_svg"},
    files={"files": ("test.png", io.BytesIO(png_data), "image/png")},
)
z = zipfile.ZipFile(io.BytesIO(r.content))
svg_bytes = z.read(z.namelist()[0])
print(f"SVG size: {len(svg_bytes):,} bytes")

# Step 2: send SVG to svg_to_stl
r2 = requests.post(
    BASE + "/convert",
    data={"mode": "svg_to_stl", "extrusion_mm": "3.0"},
    files={"files": ("test.svg", io.BytesIO(svg_bytes), "image/svg+xml")},
    timeout=120,
)
print(f"Status: {r2.status_code}")
ct = r2.headers.get("Content-Type", "")
print(f"Content-Type: {ct}")
if "zip" in ct:
    z2 = zipfile.ZipFile(io.BytesIO(r2.content))
    stl = z2.read(z2.namelist()[0])
    print(f"STL size: {len(stl):,} bytes  SUCCESS!")
else:
    # Find the error message in the HTML
    import re
    m = re.search(r'No files were converted[^<]{,400}', r2.text)
    if m:
        print("ERROR:", m.group())
    else:
        print("Response body (first 800 chars):")
        print(r2.text[:800])
