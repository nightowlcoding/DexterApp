from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import textwrap
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import pypdfium2 as pdfium
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, send_file, url_for
from openai import OpenAI
from PIL import Image
from werkzeug.utils import secure_filename

try:
    from google.auth.transport.requests import Request as GoogleAuthRequest
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
except ImportError:  # pragma: no cover
    GoogleAuthRequest = None
    Credentials = None
    InstalledAppFlow = None
    build = None


BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
UPLOADS_DIR = BASE_DIR / "uploads"
GENERATED_DIR = BASE_DIR / "generated"
PAYROLL_APP_PATH = REPO_ROOT / "Restaurant Management" / "Payroll - WebVersion.py"
DOTENV_PATH = REPO_ROOT / ".env"
OPENAI_MODEL = os.environ.get("WEEKLY_REPORT_OPENAI_MODEL", "gpt-4o")
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]
ROW_HEIGHT_RATIOS = {
    "kingsville": (0.0, 0.5),
    "alice": (0.5, 1.0),
}
COLUMN_RATIOS = {
    "overview": (0.0, 0.378),
    "sales_by_shift": (0.378, 0.625),
    "guests_by_shift": (0.625, 0.833),
    "categories": (0.833, 1.0),
}
LAYOUT_LINE_THRESHOLD = 80

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
GENERATED_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(DOTENV_PATH, override=False)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024

_PAYROLL_MODULE: Any | None = None


@dataclass
class PayrollResult:
    location_name: str
    summary_text: str
    preview_html: str
    excel_name: str
    excel_path: Path
    total_hours: float
    overtime_hours: float
    overtime_pct: float


def _default_form_values() -> dict[str, str]:
    return {
        "week_ending": "",
        "to_recipients": "",
        "cc_recipients": "",
        "kingsville_labor_link": "",
        "alice_labor_link": "",
        "us_food_note": "Clod invoice will be in the attachments.",
        "special_pay_notes": "",
        "manual_context": "",
        "sender_name": "Arnoldo Ramirez, Jr.",
        "sender_title": "General Manager",
        "sender_email": "ArnoldRJr@gmail.com",
        "sender_phone": "361-228-5821",
    }


def _prepare_form_values_for_template(form_values: dict[str, str]) -> dict[str, str]:
    prepared = dict(form_values)
    prepared["week_ending_input"] = _format_week_ending_for_input(form_values.get("week_ending", ""))
    return prepared


def _load_payroll_module() -> Any:
    global _PAYROLL_MODULE
    if _PAYROLL_MODULE is not None:
        return _PAYROLL_MODULE

    spec = importlib.util.spec_from_file_location("weekly_report_payroll", PAYROLL_APP_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load payroll module from {PAYROLL_APP_PATH}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _PAYROLL_MODULE = module
    return module


def _create_session_dir() -> Path:
    session_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    session_dir = GENERATED_DIR / session_id
    (session_dir / "assets").mkdir(parents=True, exist_ok=True)
    return session_dir


def _safe_filename(value: str, fallback: str) -> str:
    cleaned = secure_filename(value or "")
    return cleaned or fallback


def _save_upload(file_storage, target_dir: Path, fallback_name: str) -> Path | None:
    if not file_storage or not file_storage.filename:
        return None

    filename = _safe_filename(file_storage.filename, fallback_name)
    target_path = target_dir / filename
    file_storage.save(target_path)
    return target_path


def _parse_week_ending(value: str) -> datetime | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None

    for fmt in ("%Y-%m-%d", "%m-%d-%Y", "%m-%d-%y", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue

    match = re.search(r"(\d{1,2})[-_/](\d{1,2})(?:[-_/](\d{2,4}))?", cleaned)
    if not match:
        return None

    month = int(match.group(1))
    day = int(match.group(2))
    year = match.group(3)
    year_num = datetime.now().year
    if year:
        year_num = int(year)
        if year_num < 100:
            year_num += 2000

    try:
        return datetime(year_num, month, day)
    except ValueError:
        return None


def _infer_week_ending(filename: str) -> str:
    parsed = _parse_week_ending(filename)
    if parsed is None:
        return ""
    return f"{parsed.month}-{parsed.day}-{parsed.strftime('%y')}"


def _format_week_ending_for_input(week_ending: str) -> str:
    parsed = _parse_week_ending(week_ending)
    if parsed is None:
        return ""
    return parsed.strftime("%Y-%m-%d")


def _format_week_ending_for_filename(week_ending: str) -> str:
    parsed = _parse_week_ending(week_ending)
    if parsed is None:
        return "Unknown-Date"
    return parsed.strftime("%m-%d-%y")


def _process_payroll_upload(csv_path: Path, session_dir: Path, location_name: str, week_ending: str) -> PayrollResult:
    payroll_module = _load_payroll_module()
    reg_hours, overtime_hours, total_hours, overtime_pct, detail_df = payroll_module.process_payroll(str(csv_path))
    summary_text = (
        f"Total hours for the BHB {location_name} for the week is {total_hours:.2f} "
        f"of which {overtime_hours:.2f} or {overtime_pct:.2%} is considered overtime."
    )
    summary_row = pd.DataFrame([{column: "" for column in detail_df.columns}])
    summary_row.iloc[0, 0] = summary_text
    df_with_summary = pd.concat([detail_df, summary_row], ignore_index=True)
    formatted_week_ending = _format_week_ending_for_filename(week_ending)
    excel_name = f"LaborReport {formatted_week_ending} - {location_name}.xlsx"
    excel_path = session_dir / "assets" / excel_name
    payroll_module.save_to_excel(df_with_summary, str(excel_path))
    preview_html = df_with_summary.to_html(classes="table table-bordered table-sm", index=False, border=0, justify="center")
    return PayrollResult(
        location_name=location_name,
        summary_text=summary_text,
        preview_html=preview_html,
        excel_name=excel_name,
        excel_path=excel_path,
        total_hours=total_hours,
        overtime_hours=overtime_hours,
        overtime_pct=overtime_pct,
    )


def _render_pdf_to_image(pdf_path: Path, scale: float = 2.5) -> Image.Image:
    pdf = pdfium.PdfDocument(str(pdf_path))
    if len(pdf) == 0:
        raise ValueError("The uploaded PDF did not contain any pages.")
    page = pdf[0]
    bitmap = page.render(scale=scale)
    return bitmap.to_pil().convert("RGB")


def _find_content_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    grayscale = image.convert("L")
    non_white = grayscale.point(lambda pixel: 255 if pixel < 248 else 0)
    bbox = non_white.getbbox()
    if not bbox:
        return 0, 0, image.width, image.height
    left, top, right, bottom = bbox
    inset = 6
    return (
        max(0, left - inset),
        max(0, top - inset),
        min(image.width, right + inset),
        min(image.height, bottom + inset),
    )


def _line_positions(values: list[int], threshold: int, min_gap: int) -> list[int]:
    groups: list[list[int]] = []
    current: list[int] = []
    for index, value in enumerate(values):
        if value >= threshold:
            current.append(index)
            continue
        if current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    positions = [sum(group) // len(group) for group in groups]
    filtered: list[int] = []
    for position in positions:
        if not filtered or position - filtered[-1] >= min_gap:
            filtered.append(position)
    return filtered


def _find_strong_horizontal_divider(image: Image.Image) -> int | None:
    grayscale = image.convert("L")
    width, height = grayscale.size
    mid_start = int(height * 0.35)
    mid_end = int(height * 0.65)
    scores: list[int] = []

    for y_pos in range(height):
        dark_pixels = 0
        for x_pos in range(width):
            if grayscale.getpixel((x_pos, y_pos)) < LAYOUT_LINE_THRESHOLD:
                dark_pixels += 1
        scores.append(dark_pixels)

    candidate_values = scores[mid_start:mid_end]
    positions = _line_positions(candidate_values, threshold=int(width * 0.82), min_gap=max(6, height // 50))
    if not positions:
        return None

    mid_target = (mid_end - mid_start) // 2
    best = min(positions, key=lambda pos: abs(pos - mid_target))
    return mid_start + best


def _find_strong_vertical_dividers(image: Image.Image, expected_count: int = 3) -> list[int]:
    grayscale = image.convert("L")
    width, height = grayscale.size
    scan_top = int(height * 0.10)
    scan_bottom = int(height * 0.98)
    scores: list[int] = []

    for x_pos in range(width):
        dark_pixels = 0
        for y_pos in range(scan_top, scan_bottom):
            if grayscale.getpixel((x_pos, y_pos)) < LAYOUT_LINE_THRESHOLD:
                dark_pixels += 1
        scores.append(dark_pixels)

    positions = _line_positions(scores, threshold=int((scan_bottom - scan_top) * 0.80), min_gap=max(8, width // 40))
    interior = [position for position in positions if int(width * 0.15) < position < int(width * 0.95)]
    if len(interior) < expected_count:
        return []

    target_ratios = [COLUMN_RATIOS["overview"][1], COLUMN_RATIOS["sales_by_shift"][1], COLUMN_RATIOS["guests_by_shift"][1]]
    chosen: list[int] = []
    used: set[int] = set()
    for ratio in target_ratios:
        target = int(width * ratio)
        best_index = None
        best_distance = None
        for candidate in interior:
            if candidate in used:
                continue
            distance = abs(candidate - target)
            if best_distance is None or distance < best_distance:
                best_index = candidate
                best_distance = distance
        if best_index is not None:
            chosen.append(best_index)
            used.add(best_index)

    chosen = sorted(chosen)
    if len(chosen) != expected_count:
        return []
    return chosen


def _detected_layout_bounds(content: Image.Image) -> tuple[list[tuple[int, int]], dict[str, tuple[int, int]]]:
    width, height = content.size
    row_divider = _find_strong_horizontal_divider(content)
    vertical_dividers = _find_strong_vertical_dividers(content)

    if row_divider is None or len(vertical_dividers) != 3:
        row_bounds = [
            (int(height * ROW_HEIGHT_RATIOS["kingsville"][0]), int(height * ROW_HEIGHT_RATIOS["kingsville"][1])),
            (int(height * ROW_HEIGHT_RATIOS["alice"][0]), int(height * ROW_HEIGHT_RATIOS["alice"][1])),
        ]
        column_bounds = {
            panel_name: (int(width * start_ratio), int(width * end_ratio))
            for panel_name, (start_ratio, end_ratio) in COLUMN_RATIOS.items()
        }
        return row_bounds, column_bounds

    row_bounds = [(0, row_divider), (row_divider, height)]
    column_points = [0, *vertical_dividers, width]
    column_names = list(COLUMN_RATIOS.keys())
    column_bounds = {
        column_names[index]: (column_points[index], column_points[index + 1])
        for index in range(len(column_names))
    }
    return row_bounds, column_bounds


def _crop_panels(pdf_path: Path, session_dir: Path) -> dict[str, Any]:
    page_image = _render_pdf_to_image(pdf_path)
    bbox = _find_content_bbox(page_image)
    content = page_image.crop(bbox)
    content_path = session_dir / "assets" / "net_sales_full.png"
    content.save(content_path)

    width, height = content.size
    row_bounds, column_bounds = _detected_layout_bounds(content)
    panel_map: dict[str, str] = {}
    row_map: dict[str, str] = {}
    layout_debug = {
        "row_bounds": row_bounds,
        "column_bounds": column_bounds,
    }

    for location_name, (top, bottom) in zip(("kingsville", "alice"), row_bounds):
        row_crop = content.crop((0, top, width, bottom))
        row_name = f"{location_name}_row.png"
        row_path = session_dir / "assets" / row_name
        row_crop.save(row_path)
        row_map[location_name] = row_name

        for panel_name, (left, right) in column_bounds.items():
            panel_crop = content.crop((left, top, right, bottom))
            output_name = f"{location_name}_{panel_name}.png"
            output_path = session_dir / "assets" / output_name
            panel_crop.save(output_path)
            panel_map[f"{location_name}_{panel_name}"] = output_name

    return {
        "full_page": content_path.name,
        "rows": row_map,
        "panels": panel_map,
        "layout_debug": layout_debug,
    }


def _image_file_to_data_uri(image_path: Path) -> str:
    mime_type = "image/png"
    payload = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{payload}"


def _fallback_sales_keypoints() -> dict[str, list[str]]:
    return {
        "kingsville": [
            "The Kingsville weekly sales dashboard is attached for review.",
            "Sales by shift, guest counts, and category mix are included in the supporting screenshots.",
            "Any notable sales movement can be reviewed directly from the attached dashboard panels.",
        ],
        "alice": [
            "The Alice weekly sales dashboard is attached for review.",
            "Sales by shift, guest counts, and category mix are included in the supporting screenshots.",
            "Any notable sales movement can be reviewed directly from the attached dashboard panels.",
        ],
        "combined": [
            "Weekly sales dashboards for both locations are attached for reference.",
            "Payroll summaries for Kingsville and Alice are included below.",
            "Supporting screenshots and payroll files are included with this draft.",
        ],
    }


def _strip_markdown_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n", "", cleaned)
        cleaned = re.sub(r"\n```$", "", cleaned)
    return cleaned.strip()


def _is_placeholder_api_key(api_key: str) -> bool:
    lowered = api_key.strip().lower()
    if not lowered:
        return True
    placeholder_markers = (
        "replace",
        "your_",
        "your-",
        "insert",
        "paste",
        "example",
        "changeme",
        "placeholder",
    )
    return any(marker in lowered for marker in placeholder_markers)


def _get_openai_client() -> OpenAI | None:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if _is_placeholder_api_key(api_key):
        return None
    return OpenAI(api_key=api_key)


def _ai_extract_sales_keypoints(session_dir: Path, crop_info: dict[str, Any]) -> tuple[dict[str, list[str]], str]:
    client = _get_openai_client()
    if client is None:
        return _fallback_sales_keypoints(), "AI analysis not configured. The draft was built from the uploaded files and standard report sections."

    kingsville_image = _image_file_to_data_uri(session_dir / "assets" / crop_info["rows"]["kingsville"])
    alice_image = _image_file_to_data_uri(session_dir / "assets" / crop_info["rows"]["alice"])
    prompt = textwrap.dedent(
        """
        Analyze two weekly restaurant sales dashboard images.
        The first image is for Kingsville and the second is for Alice.

        Return JSON only with this exact shape:
        {
          "kingsville": ["bullet 1", "bullet 2", "bullet 3"],
          "alice": ["bullet 1", "bullet 2", "bullet 3"],
          "combined": ["bullet 1", "bullet 2", "bullet 3"]
        }

        Rules:
        - Each list must contain exactly 3 bullets.
        - Be factual, concise, professional, and non-opinionated.
        - Use only data visible in the dashboards.
        - Do not speculate.
        - Do not mention confidence, limitations, or the fact that images were provided.
        - Prefer exact figures when clearly visible.
        - Combined bullets should summarize both locations together.
        """
    ).strip()

    try:
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            temperature=0.1,
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise restaurant reporting analyst. Return only valid JSON.",
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": kingsville_image}},
                        {"type": "image_url", "image_url": {"url": alice_image}},
                    ],
                },
            ],
        )
        content = response.choices[0].message.content or ""
        payload = json.loads(_strip_markdown_fences(content))
    except Exception as exc:
        return (
            _fallback_sales_keypoints(),
            f"AI analysis is currently unavailable ({exc.__class__.__name__}). The draft was still built from the uploaded files.",
        )

    cleaned_payload = {
        "kingsville": [str(item).strip() for item in payload.get("kingsville", [])][:3],
        "alice": [str(item).strip() for item in payload.get("alice", [])][:3],
        "combined": [str(item).strip() for item in payload.get("combined", [])][:3],
    }
    for key in cleaned_payload:
        while len(cleaned_payload[key]) < 3:
            cleaned_payload[key].append("Additional dashboard detail can be reviewed in the attached screenshot.")
    return cleaned_payload, f"AI analysis complete using {OPENAI_MODEL}."

def _build_structured_email_body(
    week_ending: str,
    keypoints: dict[str, list[str]],
    payroll_results: dict[str, PayrollResult],
    form_values: dict[str, str],
) -> str:
    kingsville_payroll = payroll_results.get("kingsville")
    alice_payroll = payroll_results.get("alice")
    sections = [
        "Net Sales",
        "",
        "Big House Burgers Kingsville",
    ]
    for bullet in keypoints.get("kingsville", []):
        sections.append(f"- {bullet}")

    sections.extend([
        "",
        "Big House Burgers Alice",
    ])
    for bullet in keypoints.get("alice", []):
        sections.append(f"- {bullet}")

    sections.extend([
        "",
        "Payroll",
        "",
        "Big House Burgers Kingsville",
        kingsville_payroll.summary_text if kingsville_payroll else "Kingsville payroll was not uploaded.",
    ])
    if form_values.get("kingsville_labor_link"):
        sections.append(f"For the full report please visit the link below: {form_values['kingsville_labor_link']}")

    sections.extend([
        "",
        "Big House Burgers Alice",
        alice_payroll.summary_text if alice_payroll else "Alice payroll was not uploaded.",
    ])
    if form_values.get("alice_labor_link"):
        sections.append(f"For the full report please visit the link below: {form_values['alice_labor_link']}")

    if form_values.get("special_pay_notes"):
        sections.extend(["", "Special Payroll Notes", form_values["special_pay_notes"]])

    sections.extend([
        "",
        "US Food Order",
        form_values.get("us_food_note", "").strip() or "US Foods note was not provided.",
        "",
        "Closing",
        "",
        "Combined Weekly Summary",
    ])
    for bullet in keypoints.get("combined", []):
        sections.append(f"- {bullet}")

    if form_values.get("manual_context"):
        sections.extend(["", "Additional Notes", form_values["manual_context"]])

    sections.extend([
        "",
        "Thank you for your time",
        "",
        form_values.get("sender_name", "").strip(),
        form_values.get("sender_title", "").strip(),
        "",
        form_values.get("sender_email", "").strip(),
        form_values.get("sender_phone", "").strip(),
    ])
    return "\n".join(line for line in sections if line is not None).strip() + "\n"


def _build_gemini_email_prompt(
    subject: str,
    week_ending: str,
    keypoints: dict[str, list[str]],
    payroll_results: dict[str, PayrollResult],
    form_values: dict[str, str],
) -> str:
    kingsville_payroll = payroll_results.get("kingsville")
    alice_payroll = payroll_results.get("alice")
    kingsville_summary = kingsville_payroll.summary_text if kingsville_payroll else "Kingsville payroll was not uploaded."
    alice_summary = alice_payroll.summary_text if alice_payroll else "Alice payroll was not uploaded."
    us_food_note = form_values.get("us_food_note", "").strip() or "Clod invoice will be in the attachments."
    manual_context = form_values.get("manual_context", "").strip() or "None provided."
    special_pay_notes = form_values.get("special_pay_notes", "").strip() or "None provided."
    kingsville_labor_link = form_values.get("kingsville_labor_link", "").strip() or "Not provided."
    alice_labor_link = form_values.get("alice_labor_link", "").strip() or "Not provided."
    to_recipients = form_values.get("to_recipients", "").strip() or "Not provided."
    cc_recipients = form_values.get("cc_recipients", "").strip() or "Not provided."

    prompt_lines = [
        "Write a ready-to-send weekly management email for Big House Burgers.",
        "",
        "Use only the facts visible in the attached weekly sales dashboard screenshots and the payroll summaries I provide.",
        "Do not invent facts.",
        "Do not estimate numbers unless they are clearly readable.",
        "Do not use opinions, hype, or emotional language.",
        "Do not mention AI, screenshots, attachments, limitations, or missing information unless necessary.",
        "If a detail is unclear, keep the wording general and factual.",
        "",
        "Match this exact output format:",
        "",
        f"Subject: {subject}",
        "",
        "Net Sales",
        "",
        "Big House Burgers Kingsville",
        "- Write 2 to 4 factual bullets based only on the Kingsville sales dashboard",
        "- Mention trends, sales mix, guest counts, or shift performance only if clearly supported by the visuals",
        "- Prefer concise management-report wording",
        "",
        "Big House Burgers Alice",
        "- Write 2 to 4 factual bullets based only on the Alice sales dashboard",
        "- Mention trends, sales mix, guest counts, or shift performance only if clearly supported by the visuals",
        "- Prefer concise management-report wording",
        "",
        "Payroll",
        "",
        "Big House Burgers Kingsville",
        "[Write one short paragraph using the Kingsville payroll summary I provide]",
        "",
        "Big House Burgers Alice",
        "[Write one short paragraph using the Alice payroll summary I provide]",
        "",
        "US Food Order",
        "[Use this note exactly if provided]",
        "",
        "Closing",
        "",
        "Combined Weekly Summary",
        "- Write 2 to 4 factual bullets combining both locations",
        "- Keep the tone operational and professional",
        "- Do not exaggerate performance",
        "- Do not add recommendations unless they are directly supported by the data",
        "",
        "End with:",
        "",
        "Thank you for your time",
        "",
        "[NAME]",
        "[TITLE]",
        "",
        "[EMAIL]",
        "[PHONE]",
        "",
        "Use this information:",
        "",
        f"Week ending: {week_ending or '[WEEK ENDING]'}",
        "",
        f"To recipients: {to_recipients}",
        f"CC recipients: {cc_recipients}",
        "",
        f"Kingsville payroll summary: {kingsville_summary}",
        f"Alice payroll summary: {alice_summary}",
        "After the payroll section, add this sentence exactly:",
        "We wanna make a chart for assistant manager pay.",
        "",
        f"US Food Order note: {us_food_note}",
        f"Special payroll notes: {special_pay_notes}",
        f"Additional management notes: {manual_context}",
        f"Kingsville labor report link: {kingsville_labor_link}",
        f"Alice labor report link: {alice_labor_link}",
        "",
        "Optional reference bullets already prepared from the dashboards:",
        "",
        "Kingsville reference bullets:",
    ]

    for bullet in keypoints.get("kingsville", []):
        prompt_lines.append(f"- {bullet}")

    prompt_lines.extend([
        "",
        "Alice reference bullets:",
    ])
    for bullet in keypoints.get("alice", []):
        prompt_lines.append(f"- {bullet}")

    prompt_lines.extend([
        "",
        "Combined reference bullets:",
    ])
    for bullet in keypoints.get("combined", []):
        prompt_lines.append(f"- {bullet}")

    prompt_lines.extend([
        "",
        f"Sender name: {form_values.get('sender_name', '').strip()}",
        f"Sender title: {form_values.get('sender_title', '').strip()}",
        f"Sender email: {form_values.get('sender_email', '').strip()}",
        f"Sender phone: {form_values.get('sender_phone', '').strip()}",
        "",
        "Final rules:",
        "- Output only the completed email.",
        "- Keep it plain text.",
        "- Keep the wording professional, neutral, and non-opinionated.",
        "- Preserve the section titles exactly as written above.",
    ])

    return "\n".join(prompt_lines).strip() + "\n"


def _build_prompt_data_block(
    subject: str,
    week_ending: str,
    keypoints: dict[str, list[str]],
    payroll_results: dict[str, PayrollResult],
    form_values: dict[str, str],
) -> str:
    kingsville_payroll = payroll_results.get("kingsville")
    alice_payroll = payroll_results.get("alice")
    lines = [
        f"Subject: {subject}",
        f"Week ending: {week_ending or '[DATE]'}",
        f"To recipients: {form_values.get('to_recipients', '').strip() or 'Not provided'}",
        f"CC recipients: {form_values.get('cc_recipients', '').strip() or 'Not provided'}",
        "",
        "Kingsville key points:",
    ]
    for bullet in keypoints.get("kingsville", []):
        lines.append(f"- {bullet}")

    lines.extend(["", "Alice key points:"])
    for bullet in keypoints.get("alice", []):
        lines.append(f"- {bullet}")

    lines.extend(["", "Combined key points:"])
    for bullet in keypoints.get("combined", []):
        lines.append(f"- {bullet}")

    lines.extend([
        "",
        f"Kingsville payroll summary: {kingsville_payroll.summary_text if kingsville_payroll else 'Kingsville payroll was not uploaded.'}",
        f"Alice payroll summary: {alice_payroll.summary_text if alice_payroll else 'Alice payroll was not uploaded.'}",
        f"Kingsville labor report link: {form_values.get('kingsville_labor_link', '').strip() or 'Not provided'}",
        f"Alice labor report link: {form_values.get('alice_labor_link', '').strip() or 'Not provided'}",
        f"US Foods note: {form_values.get('us_food_note', '').strip() or 'Not provided'}",
        f"Special payroll notes: {form_values.get('special_pay_notes', '').strip() or 'None provided'}",
        f"Additional management notes: {form_values.get('manual_context', '').strip() or 'None provided'}",
        "",
        "Sender signature:",
        f"Name: {form_values.get('sender_name', '').strip()}",
        f"Title: {form_values.get('sender_title', '').strip()}",
        f"Email: {form_values.get('sender_email', '').strip()}",
        f"Phone: {form_values.get('sender_phone', '').strip()}",
    ])
    return "\n".join(lines).strip()


def _build_gemini_power_prompts(
    subject: str,
    week_ending: str,
    keypoints: dict[str, list[str]],
    payroll_results: dict[str, PayrollResult],
    form_values: dict[str, str],
) -> list[dict[str, str]]:
    primary_prompt = _build_gemini_email_prompt(subject, week_ending, keypoints, payroll_results, form_values)
    data_block = _build_prompt_data_block(subject, week_ending, keypoints, payroll_results, form_values)

    polish_prompt = textwrap.dedent(
        f"""
        Improve the weekly management email draft for Big House Burgers.

        Goals:
        - Make it sound polished, executive-level, and concise.
        - Keep every fact accurate.
        - Remove fluff and repetition.
        - Keep the tone confident, professional, and neutral.
        - Do not invent any numbers, excuses, or opinions.

        If I paste a draft below, rewrite it.
        If I do not paste a draft, create one from the facts provided.

        Preserve these section headers exactly:
        Net Sales
        Payroll
        US Food Order
        Closing
        Combined Weekly Summary

        Add this sentence after the payroll section exactly:
        We wanna make a chart for assistant manager pay.

        Facts to use:
        {data_block}

        Return only the finished email in plain text.
        """
    ).strip() + "\n"

    strict_prompt = textwrap.dedent(
        f"""
        Write the weekly management email using only confirmed facts.

        Rules:
        - Do not guess.
        - Do not estimate numbers unless clearly supported by the source notes.
        - Do not use hype, emotional language, or unsupported recommendations.
        - If a detail is unclear, keep the wording general and factual.
        - Keep the email ready to send.

        Use this required structure:
        Subject line
        Net Sales
        Payroll
        US Food Order
        Closing
        Combined Weekly Summary

        Add this sentence after the payroll section exactly:
        We wanna make a chart for assistant manager pay.

        Source facts:
        {data_block}

        Output only the completed email.
        """
    ).strip() + "\n"

    owner_summary_prompt = textwrap.dedent(
        f"""
        Create a short owner-ready weekly update for Big House Burgers based on the data below.

        Requirements:
        - 2 short paragraphs followed by 3 concise bullets.
        - Focus on weekly sales, payroll, and any operational notes.
        - Keep the tone direct and professional.
        - Do not invent facts.

        Add this sentence naturally after the payroll discussion:
        We wanna make a chart for assistant manager pay.

        Data:
        {data_block}

        Return plain text only.
        """
    ).strip() + "\n"

    return [
        {
            "id": "main",
            "title": "Prompt 1 - Full Weekly Email",
            "description": "Recommended first step for a complete weekly management email.",
            "text": primary_prompt,
        },
        {
            "id": "polish",
            "title": "Prompt 2 - Executive Polish",
            "description": "Use this to make Gemini tighten and upgrade the wording.",
            "text": polish_prompt,
        },
        {
            "id": "strict",
            "title": "Prompt 3 - Strict Facts Only",
            "description": "Best when you want a no-fluff, no-guessing version.",
            "text": strict_prompt,
        },
        {
            "id": "summary",
            "title": "Prompt 4 - Owner Summary",
            "description": "Creates a shorter owner-style update for quick review.",
            "text": owner_summary_prompt,
        },
    ]


def _build_gmail_compose_url(subject: str, body: str, to_recipients: str, cc_recipients: str) -> str:
    params = {
        "view": "cm",
        "fs": "1",
        "tf": "1",
        "su": subject,
        "body": body,
    }
    if to_recipients.strip():
        params["to"] = to_recipients.strip()
    if cc_recipients.strip():
        params["cc"] = cc_recipients.strip()
    query = "&".join(f"{key}={quote(value)}" for key, value in params.items())
    return f"https://mail.google.com/mail/?{query}"


def _gmail_credentials_path() -> Path | None:
    env_path = os.environ.get("GMAIL_CLIENT_SECRETS", "").strip()
    if env_path:
        candidate = Path(env_path)
        if candidate.exists():
            return candidate
    local_candidate = BASE_DIR / "credentials.json"
    if local_candidate.exists():
        return local_candidate
    return None


def _gmail_token_path() -> Path:
    return BASE_DIR / "gmail_token.json"


def _gmail_available() -> bool:
    return (
        GoogleAuthRequest is not None
        and Credentials is not None
        and InstalledAppFlow is not None
        and build is not None
        and _gmail_credentials_path() is not None
    )


def _get_gmail_service():
    if not _gmail_available():
        raise RuntimeError("Gmail draft creation is not configured. Add credentials.json to weekly_report_gui or set GMAIL_CLIENT_SECRETS.")

    token_path = _gmail_token_path()
    credentials = None
    if token_path.exists():
        credentials = Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)

    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(GoogleAuthRequest())
    elif not credentials or not credentials.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(_gmail_credentials_path()), GMAIL_SCOPES)
        credentials = flow.run_local_server(port=0)
        token_path.write_text(credentials.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=credentials)


def _create_gmail_draft(subject: str, body: str, to_recipients: str, cc_recipients: str, attachment_paths: list[Path]) -> str:
    message = EmailMessage()
    message["Subject"] = subject
    if to_recipients.strip():
        message["To"] = to_recipients.strip()
    if cc_recipients.strip():
        message["Cc"] = cc_recipients.strip()
    message.set_content(body)

    for attachment_path in attachment_paths:
        payload = attachment_path.read_bytes()
        maintype = "application"
        subtype = "octet-stream"
        suffix = attachment_path.suffix.lower()
        if suffix == ".png":
            maintype, subtype = "image", "png"
        elif suffix == ".xlsx":
            maintype, subtype = "application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        message.add_attachment(payload, maintype=maintype, subtype=subtype, filename=attachment_path.name)

    raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    service = _get_gmail_service()
    draft = service.users().drafts().create(userId="me", body={"message": {"raw": raw_message}}).execute()
    return draft.get("id", "")


def _write_zip_bundle(session_dir: Path, email_subject: str, gemini_prompt: str) -> str:
    zip_name = "weekly_report_bundle.zip"
    zip_path = session_dir / "assets" / zip_name
    prompt_text_path = session_dir / "assets" / "weekly_gemini_prompt.txt"
    prompt_text_path.write_text(gemini_prompt, encoding="utf-8")
    metadata_path = session_dir / "assets" / "weekly_report_metadata.json"
    if not metadata_path.exists():
        metadata_path.write_text(json.dumps({}, indent=2), encoding="utf-8")

    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for file_path in sorted((session_dir / "assets").iterdir()):
            if file_path.name == zip_name:
                continue
            bundle.write(file_path, arcname=file_path.name)
    return zip_name


def _metadata_path(session_id: str) -> Path:
    return GENERATED_DIR / session_id / "assets" / "weekly_report_metadata.json"


def _load_metadata(session_id: str) -> dict[str, Any]:
    metadata_path = _metadata_path(session_id)
    if not metadata_path.exists():
        raise FileNotFoundError(session_id)
    return json.loads(metadata_path.read_text(encoding="utf-8"))


def _build_result_context(metadata: dict[str, Any]) -> dict[str, Any]:
    session_id = metadata["session_id"]
    preview_images = {
        key: url_for("serve_generated_file", session_id=session_id, filename=value)
        for key, value in metadata["crop_info"]["panels"].items()
    }
    row_images = {
        key: url_for("serve_generated_file", session_id=session_id, filename=value)
        for key, value in metadata["crop_info"]["rows"].items()
    }
    full_page_url = url_for("serve_generated_file", session_id=session_id, filename=metadata["crop_info"]["full_page"])
    attachment_links = [
        {
            "label": attachment_name,
            "url": url_for("serve_generated_file", session_id=session_id, filename=attachment_name),
        }
        for attachment_name in metadata["attachment_files"]
    ]
    power_prompts = metadata.get("power_prompts") or [
        {
            "id": "main",
            "title": "Prompt 1 - Full Weekly Email",
            "description": "Recommended first step for a complete weekly management email.",
            "text": metadata["gemini_prompt"],
        }
    ]
    return {
        "session_id": session_id,
        "subject": metadata["subject"],
        "gemini_prompt": metadata["gemini_prompt"],
        "power_prompts": power_prompts,
        "ai_status": metadata.get("ai_status", ""),
        "prompt_status": metadata.get("prompt_status", ""),
        "keypoints": metadata["keypoints"],
        "preview_images": preview_images,
        "row_images": row_images,
        "full_page_url": full_page_url,
        "payroll_previews": metadata["payroll_previews"],
        "payroll_summaries": metadata["payroll_summaries"],
        "attachment_links": attachment_links,
        "zip_url": url_for("serve_generated_file", session_id=session_id, filename=metadata["zip_name"]),
    }


@app.get("/")
def index():
    return render_template(
        "index.html",
        form_values=_prepare_form_values_for_template(_default_form_values()),
        result=None,
        error_message="",
    )


@app.post("/process")
def process():
    form_values = _default_form_values()
    for key in form_values:
        form_values[key] = (request.form.get(key, "") or "").strip()

    if form_values["week_ending"]:
        parsed_week = _parse_week_ending(form_values["week_ending"])
        if parsed_week is not None:
            form_values["week_ending"] = f"{parsed_week.month}-{parsed_week.day}-{parsed_week.strftime('%y')}"

    net_sales_pdf = request.files.get("net_sales_pdf")
    if not net_sales_pdf or not net_sales_pdf.filename:
        return render_template(
            "index.html",
            form_values=_prepare_form_values_for_template(form_values),
            result=None,
            error_message="Please upload the weekly net sales PDF.",
        )

    if not form_values["week_ending"]:
        inferred_week = _infer_week_ending(net_sales_pdf.filename)
        if inferred_week:
            form_values["week_ending"] = inferred_week

    session_dir = _create_session_dir()
    uploads_dir = session_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    try:
        net_sales_path = _save_upload(net_sales_pdf, uploads_dir, "net_sales.pdf")
        if net_sales_path is None:
            raise ValueError("The weekly net sales PDF could not be saved.")

        payroll_results: dict[str, PayrollResult] = {}
        kingsville_csv = _save_upload(request.files.get("kingsville_payroll_csv"), uploads_dir, "kingsville_payroll.csv")
        alice_csv = _save_upload(request.files.get("alice_payroll_csv"), uploads_dir, "alice_payroll.csv")
        if kingsville_csv is not None:
            payroll_results["kingsville"] = _process_payroll_upload(kingsville_csv, session_dir, "Kingsville", form_values["week_ending"])
        if alice_csv is not None:
            payroll_results["alice"] = _process_payroll_upload(alice_csv, session_dir, "Alice", form_values["week_ending"])

        crop_info = _crop_panels(net_sales_path, session_dir)
        keypoints, ai_status = _ai_extract_sales_keypoints(session_dir, crop_info)

        subject = (
            f"Net Sales, Payroll, & US Foods Report for week ending {form_values['week_ending'] or '[DATE]'} "
            "-- BHB Kingsville & Alice"
        )
        power_prompts = _build_gemini_power_prompts(subject, form_values["week_ending"], keypoints, payroll_results, form_values)
        gemini_prompt = power_prompts[0]["text"]
        prompt_status = "Gemini power prompts generated from the uploaded files and report settings."

        attachment_files = [crop_info["full_page"]]
        attachment_files.extend(crop_info["panels"].values())
        for payroll_result in payroll_results.values():
            attachment_files.append(payroll_result.excel_name)

        metadata = {
            "session_id": session_dir.name,
            "subject": subject,
            "gemini_prompt": gemini_prompt,
            "power_prompts": power_prompts,
            "ai_status": ai_status,
            "prompt_status": prompt_status,
            "crop_info": crop_info,
            "keypoints": keypoints,
            "form_values": form_values,
            "payroll_summaries": {
                key: value.summary_text for key, value in payroll_results.items()
            },
            "payroll_previews": {
                key: {
                    "location_name": value.location_name,
                    "preview_html": value.preview_html,
                    "excel_name": value.excel_name,
                }
                for key, value in payroll_results.items()
            },
            "attachment_files": attachment_files,
        }
        _metadata_path(session_dir.name).write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        zip_name = _write_zip_bundle(session_dir, subject, gemini_prompt)
        metadata["zip_name"] = zip_name
        _metadata_path(session_dir.name).write_text(json.dumps(metadata, indent=2), encoding="utf-8")

        result = _build_result_context(metadata)
        return render_template(
            "index.html",
            form_values=_prepare_form_values_for_template(form_values),
            result=result,
            error_message="",
        )
    except Exception as exc:
        return render_template(
            "index.html",
            form_values=_prepare_form_values_for_template(form_values),
            result=None,
            error_message=str(exc),
        )


@app.post("/create_gmail_draft/<session_id>")
def create_gmail_draft(session_id: str):
    metadata = _load_metadata(session_id)
    draft_status = ""
    try:
        attachment_paths = [GENERATED_DIR / session_id / "assets" / name for name in metadata.get("attachment_files", [])]
        draft_id = _create_gmail_draft(
            metadata["subject"],
            metadata["email_body"],
            metadata["form_values"].get("to_recipients", ""),
            metadata["form_values"].get("cc_recipients", ""),
            attachment_paths,
        )
        draft_status = f"Gmail draft created successfully. Draft ID: {draft_id}"
    except Exception as exc:
        draft_status = f"Gmail draft creation failed: {exc}"

    metadata["draft_status"] = draft_status
    _metadata_path(session_id).write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return render_template(
        "index.html",
        form_values=_prepare_form_values_for_template(metadata["form_values"]),
        result=_build_result_context(metadata),
        error_message="",
    )


@app.get("/files/<session_id>/<path:filename>")
def serve_generated_file(session_id: str, filename: str):
    base_path = (GENERATED_DIR / session_id / "assets").resolve()
    file_path = (base_path / filename).resolve()
    if base_path not in file_path.parents and file_path != base_path:
        abort(404)
    if not file_path.exists():
        abort(404)
    as_attachment = file_path.suffix.lower() in {".zip", ".xlsx", ".txt", ".json"}
    return send_file(file_path, as_attachment=as_attachment, download_name=file_path.name)


@app.get("/open_gmail/<session_id>")
def open_gmail(session_id: str):
    metadata = _load_metadata(session_id)
    return redirect(metadata["compose_url"])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5065"))
    app.run(host="127.0.0.1", port=port, debug=False)