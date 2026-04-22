import io, zipfile, requests, re

BASE = "http://127.0.0.1:5055"

with open(r"C:\Users\arnol\OneDrive\Desktop\Sunny Market Logo.png", "rb") as f:
    png_data = f.read()

def ct(r):
    return r.headers.get("Content-Type", "")

print("=== Test 1: PNG->SVG Embed (should still work) ===")
r = requests.post(BASE+"/convert", data={"mode":"png_to_svg","svg_method":"embed"},
    files={"files":("test.png",io.BytesIO(png_data),"image/png")})
print(f"Status: {r.status_code}, CT: {ct(r)}")
if "zip" in ct(r):
    z = zipfile.ZipFile(io.BytesIO(r.content))
    svg = z.read(z.namelist()[0])
    print(f"SVG size: {len(svg):,} bytes, has embedded PNG: {b'data:image/png' in svg}")

print()
print("=== Test 2: PNG->SVG Trace Color ===")
r2 = requests.post(BASE+"/convert", data={"mode":"png_to_svg","svg_method":"trace",
    "svg_color_mode":"color","svg_num_colors":"16","svg_filter_speckle":"4"},
    files={"files":("test.png",io.BytesIO(png_data),"image/png")}, timeout=120)
print(f"Status: {r2.status_code}, CT: {ct(r2)}")
if "zip" in ct(r2):
    z2 = zipfile.ZipFile(io.BytesIO(r2.content))
    svg2 = z2.read(z2.namelist()[0])
    has_paths = b"<path" in svg2
    print(f"SVG size: {len(svg2):,} bytes, has <path>: {has_paths}")
else:
    m = re.search(r"No files were converted[^<]{0,300}", r2.text)
    print("ERROR:", m.group() if m else r2.text[:400])

print()
print("=== Test 3: PNG->SVG Trace B/W ===")
r3 = requests.post(BASE+"/convert", data={"mode":"png_to_svg","svg_method":"trace",
    "svg_color_mode":"bw"},
    files={"files":("test.png",io.BytesIO(png_data),"image/png")}, timeout=120)
print(f"Status: {r3.status_code}, CT: {ct(r3)}")
if "zip" in ct(r3):
    z3 = zipfile.ZipFile(io.BytesIO(r3.content))
    svg3 = z3.read(z3.namelist()[0])
    print(f"SVG size: {len(svg3):,} bytes, has <path>: {b'<path' in svg3}")
else:
    m = re.search(r"No files were converted[^<]{0,300}", r3.text)
    print("ERROR:", m.group() if m else r3.text[:400])
