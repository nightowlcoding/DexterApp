# organize the desktop, downloads, and documents folders    
# moves images, videos, screenshots, and audio files
# into corresponding folders
import os
import shutil
import sys



audio = (".3ga", ".aac", ".ac3", ".aif", ".aiff",
         ".alac", ".amr", ".ape", ".au", ".dss",
         ".flac", ".flv", ".m4a", ".m4b", ".m4p",
         ".mp3", ".mpga", ".ogg", ".oga", ".mogg",
         ".opus", ".qcp", ".tta", ".voc", ".wav",
         ".wma", ".wv")

video = (".webm", ".MTS", ".M2TS", ".TS", ".mov",
         ".mp4", ".m4p", ".m4v", ".mxf", ".MOV")

img = (".jpg", ".jpeg", ".jfif", ".pjpeg", ".pjp", ".png",
       ".gif", ".webp", ".svg", ".apng", ".avif", ".JPG", ".HEIC", ".heic")

pdf = (".pdf",)

excel = (".xlsx",)

csv = (".csv",)

doc = (".doc", ".docx")

zip = (".zip",)

ps = (".psd",)

# 3D printer file formats
d3_printer = (".stl",)
finished_project = (".3mf",)

def is_audio(file):
    return os.path.splitext(file)[1] in audio

def is_video(file):
    return os.path.splitext(file)[1] in video
def is_screenshot(file):
    name, ext = os.path.splitext(file)
    return (ext in img) and "screenshot" in name.lower()

def is_image(file):
    return os.path.splitext(file)[1] in img

def is_pdf(file):
    return os.path.splitext(file)[1] in pdf

def is_excel(file):
    return os.path.splitext(file)[1] in excel

def is_csv(file):
    return os.path.splitext(file)[1] in csv

def is_doc(file):
    return os.path.splitext(file)[1] in doc

def is_zip(file):
    return os.path.splitext(file)[1] in zip

def is_ps(file):
    return os.path.splitext(file)[1] in ps

def is_3dprinter(file):
    return os.path.splitext(file)[1] in d3_printer

def is_finished_project(file):
    return os.path.splitext(file)[1] in finished_project



def first_existing(paths):
    for p in paths:
        if p and os.path.isdir(p):
            return p
    return paths[0]


home_dir = os.path.expanduser("~")
onedrive_dir = os.environ.get("OneDrive", "")

desktop_dir = first_existing([
    os.path.join(onedrive_dir, "Desktop") if onedrive_dir else "",
    os.path.join(home_dir, "OneDrive", "Desktop"),
    os.path.join(home_dir, "Desktop"),
])

downloads_dir = first_existing([
    os.path.join(home_dir, "Downloads"),
    os.path.join(onedrive_dir, "Downloads") if onedrive_dir else "",
])

documents_dir = first_existing([
    os.path.join(onedrive_dir, "Documents") if onedrive_dir else "",
    os.path.join(home_dir, "OneDrive", "Documents"),
    os.path.join(home_dir, "Documents"),
])

# Optional extra source folder from CLI, e.g.:
# python Tools/Sorter.py "C:\\some\\other\\folder"
extra_source = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""

# Always organize Desktop, Downloads, and Documents.
source_dirs = [desktop_dir, downloads_dir, documents_dir]

# If a valid extra source is passed, include it too.
if extra_source and os.path.isdir(extra_source) and extra_source not in source_dirs:
    source_dirs.append(extra_source)

# Ensure all destination folders exist
destinations = [
    os.path.join(documents_dir, "Audio"),
    os.path.join(documents_dir, "Videos"),
    os.path.join(documents_dir, "PDF"),
    os.path.join(documents_dir, "Excel"),
    os.path.join(documents_dir, "CSV"),
    os.path.join(documents_dir, "Document"),
    os.path.join(documents_dir, "zips"),
    os.path.join(documents_dir, "Photoshop"),
    os.path.join(documents_dir, "Screenshots"),
    os.path.join(documents_dir, "Images"),
    os.path.join(documents_dir, "3D printer"),
    os.path.join(documents_dir, "3D printer", "Finished Projects"),
    os.path.join(documents_dir, "untitled folder")
]

for folder in destinations:
    os.makedirs(folder, exist_ok=True)

print("\nSorting sources:")
for src in source_dirs:
    print(f"- {src}")
print(f"Destination root: {documents_dir}\n")

def get_unique_dest(dest_folder, filename):
    name, ext = os.path.splitext(filename)
    counter = 1
    dest_path = os.path.join(dest_folder, filename)
    while os.path.exists(dest_path):
        dest_path = os.path.join(dest_folder, f"{name}_{counter}{ext}")
        counter += 1
    return dest_path


# Add counters for each destination folder
move_counts = {
    "Audio": 0,
    "Videos": 0,
    "PDF": 0,
    "Excel": 0,
    "CSV": 0,
    "Document": 0,
    "zips": 0,
    "Photoshop": 0,
    "Screenshots": 0,
    "Images": 0,
    "3D printer": 0,
    "Finished Projects": 0,
    "untitled folder": 0
}

for src_dir in source_dirs:
    if not os.path.isdir(src_dir):
        continue
    for file in os.listdir(src_dir):
        if file == '.DS_Store':
            continue
        file_path = os.path.join(src_dir, file)
        if not os.path.isfile(file_path):
            continue
        try:
            if is_audio(file):
                dest = get_unique_dest(os.path.join(documents_dir, "Audio"), file)
                move_counts["Audio"] += 1
            elif is_video(file):
                dest = get_unique_dest(os.path.join(documents_dir, "Videos"), file)
                move_counts["Videos"] += 1
            elif is_pdf(file):
                dest = get_unique_dest(os.path.join(documents_dir, "PDF"), file)
                move_counts["PDF"] += 1
            elif is_excel(file):
                dest = get_unique_dest(os.path.join(documents_dir, "Excel"), file)
                move_counts["Excel"] += 1
            elif is_csv(file):
                dest = get_unique_dest(os.path.join(documents_dir, "CSV"), file)
                move_counts["CSV"] += 1
            elif is_doc(file):
                dest = get_unique_dest(os.path.join(documents_dir, "Document"), file)
                move_counts["Document"] += 1
            elif is_zip(file):
                dest = get_unique_dest(os.path.join(documents_dir, "zips"), file)
                move_counts["zips"] += 1
            elif is_ps(file):
                dest = get_unique_dest(os.path.join(documents_dir, "Photoshop"), file)
                move_counts["Photoshop"] += 1
            elif is_image(file):
                if is_screenshot(file):
                    dest = get_unique_dest(os.path.join(documents_dir, "Screenshots"), file)
                    move_counts["Screenshots"] += 1
                else:
                    dest = get_unique_dest(os.path.join(documents_dir, "Images"), file)
                    move_counts["Images"] += 1
            elif is_3dprinter(file):
                dest = get_unique_dest(os.path.join(documents_dir, "3D printer"), file)
                move_counts["3D printer"] += 1
            elif is_finished_project(file):
                dest = get_unique_dest(os.path.join(documents_dir, "3D printer", "Finished Projects"), file)
                move_counts["Finished Projects"] += 1
            else:
                dest = get_unique_dest(os.path.join(documents_dir, "untitled folder"), file)
                move_counts["untitled folder"] += 1
            shutil.move(file_path, dest)
        except Exception as e:
            print(f"Error moving {file}: {e}")

# Print summary
print("\nFile Move Summary:")
for folder in move_counts:
    print(f"{move_counts[folder]} files moved to {folder}")