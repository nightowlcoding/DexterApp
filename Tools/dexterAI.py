#!/usr/bin/env python
from __future__ import annotations

import base64
import json
import os
import queue
import socket
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import simpledialog
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
	from dotenv import load_dotenv
except ImportError:
	load_dotenv = None

try:
	from openai import OpenAI
except ImportError:
	OpenAI = None

try:
	import whisper
except ImportError:
	whisper = None


APP_NAME = "Dexter AI"
ASSISTANT_NAME = "Dexter"
OLLAMA_BASE_URL = "http://127.0.0.1:11434"
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DOTENV_PATH = WORKSPACE_ROOT / ".env"
DEFAULT_MODEL = "qwen2.5-coder:14b"
FALLBACK_MODEL = "qwen3:8b"
DEFAULT_PROVIDER = "Local Ollama"
OPENAI_DEFAULT_MODEL = "gpt-4o"
OPENAI_CHAT_MODELS = ("gpt-4o", "gpt-4.1")
OPENAI_IMAGE_MODEL = "gpt-image-1"
WHISPER_MODEL_NAME = "base"
SETTINGS_DIR = Path.home() / "AppData" / "Local" / "DexterAI"
SETTINGS_PATH = SETTINGS_DIR / "settings.json"
OUTPUTS_DIR = SETTINGS_DIR / "outputs"
TRANSCRIPTS_DIR = OUTPUTS_DIR / "transcripts"
IMAGES_DIR = OUTPUTS_DIR / "images"
EXPORTS_DIR = OUTPUTS_DIR / "exports"
SESSIONS_DIR = SETTINGS_DIR / "sessions"
MAX_HISTORY_MESSAGES = 24
WINDOW_SIZE = "1220x820"
MAX_FILE_BYTES = 32_000
MAX_TOTAL_ATTACHMENT_BYTES = 96_000
OLLAMA_REQUEST_TIMEOUT_SECONDS = 600
MAX_QUEUE_EVENTS_PER_TICK = 80
OLLAMA_EXE_PATH = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
OLLAMA_APP_PATH = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
OLLAMA_DOWNLOAD_URL = "https://ollama.com/download/windows"
RECOMMENDED_MODELS = (DEFAULT_MODEL, FALLBACK_MODEL)
SUPPORTED_ATTACHMENT_SUFFIXES = {
	".py",
	".txt",
	".md",
	".json",
	".csv",
	".tsv",
	".js",
	".html",
	".css",
	".yaml",
	".yml",
	".xml",
	".ini",
	".cfg",
	".ps1",
	".bat",
	".log",
	".sql",
}


@dataclass
class ChatMessage:
	role: str
	content: str
	timestamp: str = field(default_factory=lambda: datetime.now().strftime("%I:%M %p"))


@dataclass
class AppSettings:
	provider: str = DEFAULT_PROVIDER
	model: str = DEFAULT_MODEL
	prefer_gpu: bool = True
	current_session: str = ""
	system_prompt: str = (
		"You are Dexter, a precise local desktop AI assistant for Arnold's Python tools. "
		"Be direct, practical, and concise."
	)
	temperature: float = 0.4
	window_geometry: str = WINDOW_SIZE
	history: list[dict[str, str]] = field(default_factory=list)
	attached_files: list[str] = field(default_factory=list)


class OllamaClient:
	def __init__(self, base_url: str = OLLAMA_BASE_URL) -> None:
		self.base_url = base_url.rstrip("/")

	def list_models(self) -> list[str]:
		payload = self._request_json("GET", "/api/tags")
		models = payload.get("models", [])
		names = [item.get("name", "") for item in models if item.get("name")]
		return sorted(names)

	def chat(self, model: str, messages: list[dict[str, str]], temperature: float) -> str:
		payload = {
			"model": model,
			"messages": messages,
			"stream": False,
			"options": {"temperature": temperature},
		}
		response = self._request_json("POST", "/api/chat", payload)
		message = response.get("message", {})
		content = message.get("content", "").strip()
		if not content:
			raise RuntimeError("Ollama returned an empty response.")
		return content

	def _request_json(self, method: str, endpoint: str, payload: dict | None = None) -> dict:
		body = None
		headers = {"Content-Type": "application/json"}
		if payload is not None:
			body = json.dumps(payload).encode("utf-8")
		request = urllib.request.Request(
			f"{self.base_url}{endpoint}",
			data=body,
			headers=headers,
			method=method,
		)
		try:
			with urllib.request.urlopen(request, timeout=OLLAMA_REQUEST_TIMEOUT_SECONDS) as response:
				raw = response.read().decode("utf-8")
		except (TimeoutError, socket.timeout) as exc:
			raise RuntimeError(
				f"Ollama timed out after {OLLAMA_REQUEST_TIMEOUT_SECONDS}s. "
				"The selected model may be overloaded, cold-starting, or processing too much context."
			) from exc
		except urllib.error.HTTPError as exc:
			detail = exc.read().decode("utf-8", errors="replace")
			raise RuntimeError(f"Ollama HTTP {exc.code}: {detail}") from exc
		except urllib.error.URLError as exc:
			if isinstance(exc.reason, TimeoutError):
				raise RuntimeError(
					f"Ollama timed out after {OLLAMA_REQUEST_TIMEOUT_SECONDS}s. "
					"The selected model may be overloaded, cold-starting, or processing too much context."
				) from exc
			raise RuntimeError(
				"Unable to reach Ollama. Make sure Ollama is installed and running."
			) from exc
		return json.loads(raw or "{}")


class HostedOpenAIClient:
	def __init__(self, api_key: str) -> None:
		if OpenAI is None:
			raise RuntimeError("The OpenAI Python package is not installed in the active environment.")
		self.client = OpenAI(api_key=api_key)

	def chat(self, model: str, messages: list[dict[str, str]], temperature: float) -> str:
		response = self.client.chat.completions.create(
			model=model,
			messages=messages,
			temperature=temperature,
		)
		content = response.choices[0].message.content or ""
		if not content.strip():
			raise RuntimeError("OpenAI returned an empty response.")
		return content.strip()

	def generate_image(self, prompt: str) -> bytes:
		response = self.client.images.generate(
			model=OPENAI_IMAGE_MODEL,
			prompt=prompt,
			size="1024x1024",
		)
		b64_payload = response.data[0].b64_json
		if not b64_payload:
			raise RuntimeError("OpenAI did not return image bytes.")
		return base64.b64decode(b64_payload)


class DexterAIApp:
	def __init__(self, root: tk.Tk) -> None:
		self.root = root
		self.root.title(APP_NAME)
		self._load_dotenv_file()

		self.client = OllamaClient()
		self._startup_warnings: list[str] = []
		self.settings = self._load_settings()
		self.message_queue: queue.Queue[tuple[str, object]] = queue.Queue()
		self.worker_thread: threading.Thread | None = None
		self.available_models: list[str] = []
		self.provider_models = {
			"Local Ollama": list(RECOMMENDED_MODELS),
			"OpenAI API": list(OPENAI_CHAT_MODELS),
		}
		self.active_operation: str | None = None
		self.operation_started_at: float | None = None
		self.chat_failed = False
		self.whisper_model = None
		self.current_session_name = self.settings.current_session.strip()
		self.chat_messages: list[ChatMessage] = [
			ChatMessage(
				role="assistant",
				content=(
					"Dexter is ready. Connect to Ollama, choose a model, and start chatting."
				),
			)
		]

		if self.settings.history:
			self.chat_messages = [ChatMessage(**entry) for entry in self.settings.history]
		self.attached_files: list[Path] = [
			Path(path) for path in self.settings.attached_files if Path(path).exists()
		]

		self.provider_var = tk.StringVar(value=self.settings.provider or DEFAULT_PROVIDER)
		self.model_var = tk.StringVar(value=self.settings.model)
		self._normalize_startup_provider_selection()
		self.status_var = tk.StringVar(value="Ready")
		self.connection_var = tk.StringVar(value="Checking Ollama...")
		self.runtime_guidance_var = tk.StringVar(value="Checking local runtime and installed models...")
		self.api_status_var = tk.StringVar(value="Checking OpenAI credential state...")
		self.operation_var = tk.StringVar(value="Idle")
		self.elapsed_var = tk.StringVar(value="")
		self.setup_install_var = tk.StringVar(value="[ ] Install Ollama")
		self.setup_runtime_var = tk.StringVar(value="[ ] Start local runtime")
		self.setup_models_var = tk.StringVar(value="[ ] Install recommended models")
		self.temperature_var = tk.DoubleVar(value=self.settings.temperature)
		self.prefer_gpu_var = tk.BooleanVar(value=self.settings.prefer_gpu)
		self.attachments_var = tk.StringVar(value="No files attached")
		self.current_session_var = tk.StringVar(value="Session: Unsaved")
		self.attachment_policy_var = tk.StringVar(
			value="Attached files stay active for every prompt until you remove them or clear them."
		)

		self._configure_root()
		self._configure_styles()
		self._build_ui()
		self._refresh_provider_ui()
		self._render_history()
		self._render_attachments()
		self._poll_queue()
		self.root.after(200, self._show_startup_warnings)
		self.root.after(80, self.refresh_models)
		self.root.protocol("WM_DELETE_WINDOW", self.on_close)

	def _show_startup_warnings(self) -> None:
		if not self._startup_warnings:
			return
		message = "\n\n".join(self._startup_warnings)
		self.status_var.set("Loaded with warnings")
		self.runtime_guidance_var.set("Some startup settings were reset. Review details in the warning dialog.")
		messagebox.showwarning(APP_NAME, message)

	def _configure_root(self) -> None:
		self.root.geometry(self.settings.window_geometry or WINDOW_SIZE)
		self.root.minsize(1080, 720)
		self.root.configure(bg="#0c0c0e")

	def _configure_styles(self) -> None:
		style = ttk.Style()
		style.theme_use("clam")

		style.configure("Root.TFrame", background="#0c0c0e")
		style.configure("Card.TFrame", background="#17181c", relief="flat")
		style.configure("Panel.TFrame", background="#111216", relief="flat")
		style.configure(
			"Title.TLabel",
			background="#0c0c0e",
			foreground="#f4f4f5",
			font=("Segoe UI Semibold", 26),
		)
		style.configure(
			"Subtitle.TLabel",
			background="#0c0c0e",
			foreground="#b5b7bc",
			font=("Segoe UI", 10),
		)
		style.configure(
			"CardTitle.TLabel",
			background="#17181c",
			foreground="#ffffff",
			font=("Segoe UI Semibold", 11),
		)
		style.configure(
			"Body.TLabel",
			background="#17181c",
			foreground="#cfd2d8",
			font=("Segoe UI", 10),
		)
		style.configure(
			"Muted.TLabel",
			background="#17181c",
			foreground="#8d9199",
			font=("Segoe UI", 9),
		)
		style.configure(
			"Dexter.TButton",
			background="#f2f2f3",
			foreground="#0c0c0e",
			borderwidth=0,
			focusthickness=0,
			focuscolor="#f2f2f3",
			font=("Segoe UI Semibold", 10),
			padding=(14, 10),
		)
		style.map(
			"Dexter.TButton",
			background=[("active", "#ffffff"), ("disabled", "#80838a")],
			foreground=[("disabled", "#202227")],
		)
		style.configure(
			"Ghost.TButton",
			background="#22242a",
			foreground="#f4f4f5",
			borderwidth=0,
			focusthickness=0,
			focuscolor="#22242a",
			font=("Segoe UI", 10),
			padding=(12, 10),
		)
		style.map("Ghost.TButton", background=[("active", "#2b2e36")])
		style.configure(
			"Dexter.TEntry",
			fieldbackground="#121318",
			foreground="#f4f4f5",
			bordercolor="#2c2f37",
			lightcolor="#2c2f37",
			darkcolor="#2c2f37",
			insertcolor="#ffffff",
			padding=10,
		)
		style.configure(
			"Dexter.TCombobox",
			fieldbackground="#121318",
			background="#121318",
			foreground="#f4f4f5",
			arrowcolor="#ffffff",
			bordercolor="#2c2f37",
			lightcolor="#2c2f37",
			darkcolor="#2c2f37",
			padding=8,
		)
		style.map("Dexter.TCombobox", fieldbackground=[("readonly", "#121318")])
		style.configure(
			"Dexter.Horizontal.TScale",
			background="#17181c",
			troughcolor="#2c2f37",
		)

	def _build_ui(self) -> None:
		outer = ttk.Frame(self.root, style="Root.TFrame", padding=22)
		outer.pack(fill="both", expand=True)
		outer.columnconfigure(0, weight=5)
		outer.columnconfigure(1, weight=2)
		outer.rowconfigure(1, weight=1)

		header = ttk.Frame(outer, style="Root.TFrame")
		header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 18))
		header.columnconfigure(0, weight=1)

		ttk.Label(header, text=APP_NAME, style="Title.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(
			header,
			text="Local-first desktop assistant with Ollama. Dexter handles chat, coding, and file workflow support.",
			style="Subtitle.TLabel",
		).grid(row=1, column=0, sticky="w", pady=(4, 0))

		self.chat_card = ttk.Frame(outer, style="Card.TFrame", padding=18)
		self.chat_card.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
		self.chat_card.rowconfigure(1, weight=1)
		self.chat_card.columnconfigure(0, weight=1)

		chat_header = ttk.Frame(self.chat_card, style="Card.TFrame")
		chat_header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
		chat_header.columnconfigure(0, weight=1)
		chat_header.columnconfigure(1, weight=1)

		ttk.Label(chat_header, text="Conversation", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(chat_header, textvariable=self.current_session_var, style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(14, 0))
		ttk.Label(chat_header, textvariable=self.connection_var, style="Muted.TLabel").grid(row=0, column=2, sticky="e")

		action_row = ttk.Frame(chat_header, style="Card.TFrame")
		action_row.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
		action_row.columnconfigure(0, weight=1)
		action_row.columnconfigure(1, weight=1)
		action_row.columnconfigure(2, weight=1)
		action_row.columnconfigure(3, weight=1)
		action_row.columnconfigure(4, weight=1)
		self.new_session_button = ttk.Button(action_row, text="New Session", style="Ghost.TButton", command=self.new_session)
		self.new_session_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
		self.save_session_button = ttk.Button(action_row, text="Save Session", style="Ghost.TButton", command=self.save_session)
		self.save_session_button.grid(row=0, column=1, sticky="ew", padx=4)
		self.load_session_button = ttk.Button(action_row, text="Load Session", style="Ghost.TButton", command=self.load_session)
		self.load_session_button.grid(row=0, column=2, sticky="ew", padx=4)
		self.export_chat_button = ttk.Button(action_row, text="Export Chat", style="Ghost.TButton", command=self.export_chat)
		self.export_chat_button.grid(row=0, column=3, sticky="ew", padx=4)
		self.compare_models_button = ttk.Button(action_row, text="Compare Models", style="Ghost.TButton", command=self.open_compare_dialog)
		self.compare_models_button.grid(row=0, column=4, sticky="ew", padx=(4, 0))

		self.chat_log = scrolledtext.ScrolledText(
			self.chat_card,
			wrap="word",
			bg="#101115",
			fg="#f3f4f6",
			insertbackground="#ffffff",
			relief="flat",
			borderwidth=0,
			padx=18,
			pady=18,
			font=("Segoe UI", 11),
			spacing1=4,
			spacing3=10,
		)
		self.chat_log.grid(row=1, column=0, sticky="nsew")
		self.chat_log.configure(state="disabled")
		self.chat_log.tag_configure("assistant_name", foreground="#ffffff", font=("Segoe UI Semibold", 11))
		self.chat_log.tag_configure("assistant_text", foreground="#d9dce2")
		self.chat_log.tag_configure("user_name", foreground="#9da3ae", font=("Segoe UI Semibold", 11))
		self.chat_log.tag_configure("user_text", foreground="#f8f8f8")
		self.chat_log.tag_configure("meta", foreground="#7f8590", font=("Segoe UI", 9))

		composer = ttk.Frame(self.chat_card, style="Card.TFrame")
		composer.grid(row=2, column=0, sticky="ew", pady=(14, 0))
		composer.columnconfigure(0, weight=1)

		self.prompt_box = tk.Text(
			composer,
			height=5,
			wrap="word",
			bg="#121318",
			fg="#f4f4f5",
			insertbackground="#ffffff",
			relief="flat",
			borderwidth=0,
			padx=16,
			pady=14,
			font=("Segoe UI", 11),
		)
		self.prompt_box.grid(row=0, column=0, columnspan=3, sticky="ew")
		self.prompt_box.bind("<Control-Return>", self._submit_event)

		self.send_button = ttk.Button(composer, text="Send", style="Dexter.TButton", command=self.send_prompt)
		self.send_button.grid(
			row=1, column=2, sticky="e", pady=(12, 0)
		)
		self.clear_button = ttk.Button(composer, text="Clear Chat", style="Ghost.TButton", command=self.clear_chat)
		self.clear_button.grid(
			row=1, column=1, sticky="e", padx=(0, 10), pady=(12, 0)
		)
		ttk.Label(
			composer,
			text="Ctrl+Enter sends. Shift+Enter adds a new line.",
			style="Muted.TLabel",
		).grid(row=1, column=0, sticky="w", pady=(12, 0))

		side_panel = ttk.Frame(outer, style="Panel.TFrame", padding=18)
		side_panel.grid(row=1, column=1, sticky="nsew")
		side_panel.columnconfigure(0, weight=1)

		ttk.Label(side_panel, text="Dexter Control", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(
			side_panel,
			text="Local model routing, tone, and runtime status.",
			style="Body.TLabel",
		).grid(row=1, column=0, sticky="w", pady=(6, 16))

		setup_card = ttk.Frame(side_panel, style="Card.TFrame", padding=14)
		setup_card.grid(row=2, column=0, sticky="ew")
		setup_card.columnconfigure(0, weight=1)
		ttk.Label(setup_card, text="Setup Checklist", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(
			setup_card,
			text="Dexter AI uses a local Ollama runtime and local models. Finish these steps once, then just open the app and chat.",
			style="Body.TLabel",
			wraplength=250,
		).grid(row=1, column=0, sticky="w", pady=(8, 10))
		ttk.Label(setup_card, textvariable=self.setup_install_var, style="Muted.TLabel").grid(row=2, column=0, sticky="w")
		ttk.Label(setup_card, textvariable=self.setup_runtime_var, style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(4, 0))
		ttk.Label(setup_card, textvariable=self.setup_models_var, style="Muted.TLabel").grid(row=4, column=0, sticky="w", pady=(4, 0))

		ttk.Label(side_panel, text="Provider", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(16, 0))
		self.provider_combo = ttk.Combobox(
			side_panel,
			textvariable=self.provider_var,
			state="readonly",
			style="Dexter.TCombobox",
			values=["Local Ollama", "OpenAI API"],
		)
		self.provider_combo.grid(row=4, column=0, sticky="ew", pady=(6, 12))
		self.provider_combo.bind("<<ComboboxSelected>>", self._on_provider_changed)
		self.model_combo = ttk.Combobox(
			side_panel,
			textvariable=self.model_var,
			state="readonly",
			style="Dexter.TCombobox",
			values=[self.settings.model],
		)
		ttk.Label(side_panel, text="Model", style="Muted.TLabel").grid(row=5, column=0, sticky="w")
		self.model_combo.grid(row=6, column=0, sticky="ew", pady=(6, 12))
		self.model_combo.bind("<<ComboboxSelected>>", lambda _event: self._save_settings())

		buttons = ttk.Frame(side_panel, style="Panel.TFrame")
		buttons.grid(row=7, column=0, sticky="ew", pady=(0, 16))
		buttons.columnconfigure(0, weight=1)
		buttons.columnconfigure(1, weight=1)
		self.refresh_button = ttk.Button(buttons, text="Refresh Models", style="Ghost.TButton", command=self.refresh_models)
		self.refresh_button.grid(
			row=0, column=0, sticky="ew", padx=(0, 6)
		)
		self.test_button = ttk.Button(buttons, text="Test Connection", style="Ghost.TButton", command=self.test_connection)
		self.test_button.grid(
			row=0, column=1, sticky="ew", padx=(6, 0)
		)
		self.start_ollama_button = ttk.Button(
			buttons,
			text="Start Ollama",
			style="Ghost.TButton",
			command=self.start_ollama,
		)
		self.start_ollama_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
		self.install_ollama_button = ttk.Button(
			buttons,
			text="Install Ollama",
			style="Ghost.TButton",
			command=self.install_ollama,
		)
		self.install_ollama_button.grid(row=2, column=0, sticky="ew", padx=(0, 6), pady=(10, 0))
		self.pull_models_button = ttk.Button(
			buttons,
			text="Pull Recommended",
			style="Ghost.TButton",
			command=self.pull_recommended_models,
		)
		self.pull_models_button.grid(row=2, column=1, sticky="ew", padx=(6, 0), pady=(10, 0))

		self.prefer_gpu_check = ttk.Checkbutton(
			side_panel,
			text="Prefer GPU runtime",
			variable=self.prefer_gpu_var,
			command=self._on_runtime_mode_changed,
		)
		self.prefer_gpu_check.grid(row=8, column=0, sticky="w", pady=(2, 0))
		self.runtime_mode_hint = ttk.Label(
			side_panel,
			text="When enabled, Dexter starts Ollama in GPU-first mode and only falls back to CPU if needed.",
			style="Muted.TLabel",
			wraplength=250,
		)
		self.runtime_mode_hint.grid(row=9, column=0, sticky="w", pady=(4, 16))

		capabilities_card = ttk.Frame(side_panel, style="Card.TFrame", padding=14)
		capabilities_card.grid(row=10, column=0, sticky="ew")
		capabilities_card.columnconfigure(0, weight=1)
		ttk.Label(capabilities_card, text="Cloud + Media", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(capabilities_card, textvariable=self.api_status_var, style="Muted.TLabel", wraplength=250).grid(
			row=1, column=0, sticky="w", pady=(8, 8)
		)
		capability_buttons = ttk.Frame(capabilities_card, style="Card.TFrame")
		capability_buttons.grid(row=2, column=0, sticky="ew")
		capability_buttons.columnconfigure(0, weight=1)
		capability_buttons.columnconfigure(1, weight=1)
		self.generate_image_button = ttk.Button(
			capability_buttons,
			text="Generate Image",
			style="Ghost.TButton",
			command=self.generate_image,
		)
		self.generate_image_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))
		self.transcribe_audio_button = ttk.Button(
			capability_buttons,
			text="Transcribe Audio",
			style="Ghost.TButton",
			command=self.transcribe_audio,
		)
		self.transcribe_audio_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))

		ttk.Label(side_panel, text="Temperature", style="Muted.TLabel").grid(row=11, column=0, sticky="w")
		temperature_row = ttk.Frame(side_panel, style="Panel.TFrame")
		temperature_row.grid(row=12, column=0, sticky="ew", pady=(6, 12))
		temperature_row.columnconfigure(0, weight=1)
		self.temperature_scale = ttk.Scale(
			temperature_row,
			from_=0.0,
			to=1.0,
			variable=self.temperature_var,
			orient="horizontal",
			style="Dexter.Horizontal.TScale",
			command=lambda _value: self._update_temperature_label(),
		)
		self.temperature_scale.grid(row=0, column=0, sticky="ew")
		self.temperature_label = ttk.Label(temperature_row, text="0.40", style="Body.TLabel")
		self.temperature_label.grid(row=0, column=1, sticky="e", padx=(12, 0))

		ttk.Label(side_panel, text="System Prompt", style="Muted.TLabel").grid(row=13, column=0, sticky="w")
		self.system_prompt_box = tk.Text(
			side_panel,
			height=8,
			wrap="word",
			bg="#121318",
			fg="#f4f4f5",
			insertbackground="#ffffff",
			relief="flat",
			borderwidth=0,
			padx=12,
			pady=12,
			font=("Segoe UI", 10),
		)
		self.system_prompt_box.grid(row=14, column=0, sticky="ew", pady=(6, 12))
		self.system_prompt_box.insert("1.0", self.settings.system_prompt)

		self.save_button = ttk.Button(side_panel, text="Save Settings", style="Dexter.TButton", command=self.save_settings_from_ui)
		self.save_button.grid(
			row=15, column=0, sticky="ew"
		)

		attachments_card = ttk.Frame(side_panel, style="Card.TFrame", padding=14)
		attachments_card.grid(row=16, column=0, sticky="ew", pady=(16, 0))
		attachments_card.columnconfigure(0, weight=1)
		ttk.Label(attachments_card, text="Attached Files", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(
			attachments_card,
			text="Dexter includes attached file contents in every new prompt until you remove them.",
			style="Body.TLabel",
			wraplength=250,
		).grid(row=1, column=0, sticky="w", pady=(8, 8))
		ttk.Label(
			attachments_card,
			textvariable=self.attachment_policy_var,
			style="Muted.TLabel",
			wraplength=250,
		).grid(row=2, column=0, sticky="w")
		self.attachments_label = ttk.Label(
			attachments_card,
			textvariable=self.attachments_var,
			style="Muted.TLabel",
			wraplength=250,
		)
		self.attachments_label.grid(row=3, column=0, sticky="w", pady=(10, 6))
		self.attachments_listbox = tk.Listbox(
			attachments_card,
			height=5,
			bg="#121318",
			fg="#f4f4f5",
			selectbackground="#2b2e36",
			selectforeground="#ffffff",
			relief="flat",
			borderwidth=0,
			highlightthickness=0,
			font=("Segoe UI", 9),
		)
		self.attachments_listbox.grid(row=4, column=0, sticky="ew")
		attachment_buttons = ttk.Frame(attachments_card, style="Card.TFrame")
		attachment_buttons.grid(row=5, column=0, sticky="ew", pady=(12, 0))
		attachment_buttons.columnconfigure(0, weight=1)
		attachment_buttons.columnconfigure(1, weight=1)
		attachment_buttons.columnconfigure(2, weight=1)
		self.attach_files_button = ttk.Button(
			attachment_buttons,
			text="Attach Files",
			style="Ghost.TButton",
			command=self.attach_files,
		)
		self.attach_files_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))
		self.remove_file_button = ttk.Button(
			attachment_buttons,
			text="Remove Selected",
			style="Ghost.TButton",
			command=self.remove_selected_file,
		)
		self.remove_file_button.grid(row=0, column=1, sticky="ew", padx=(6, 6))
		self.clear_files_button = ttk.Button(
			attachment_buttons,
			text="Clear Files",
			style="Ghost.TButton",
			command=self.clear_files,
		)
		self.clear_files_button.grid(row=0, column=2, sticky="ew", padx=(6, 0))

		status_card = ttk.Frame(side_panel, style="Card.TFrame", padding=14)
		status_card.grid(row=17, column=0, sticky="ew", pady=(16, 0))
		status_card.columnconfigure(0, weight=1)
		ttk.Label(status_card, text="Status", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
		self.activity_bar = ttk.Progressbar(status_card, mode="indeterminate")
		self.activity_bar.grid(row=1, column=0, sticky="ew", pady=(8, 0))
		ttk.Label(status_card, textvariable=self.operation_var, style="Muted.TLabel").grid(
			row=2, column=0, sticky="w", pady=(8, 0)
		)
		ttk.Label(status_card, textvariable=self.elapsed_var, style="Muted.TLabel").grid(
			row=3, column=0, sticky="w", pady=(2, 0)
		)
		ttk.Label(status_card, textvariable=self.status_var, style="Body.TLabel", wraplength=250).grid(
			row=4, column=0, sticky="w", pady=(8, 0)
		)
		ttk.Label(status_card, textvariable=self.runtime_guidance_var, style="Muted.TLabel", wraplength=250).grid(
			row=5, column=0, sticky="w", pady=(10, 0)
		)

	def _update_temperature_label(self) -> None:
		self.temperature_label.configure(text=f"{self.temperature_var.get():.2f}")

	def _update_current_session_label(self) -> None:
		label = self.current_session_name or "Unsaved"
		self.current_session_var.set(f"Session: {label}")

	def _render_history(self) -> None:
		self.chat_log.configure(state="normal")
		self.chat_log.delete("1.0", "end")
		for message in self.chat_messages:
			self._append_message_to_log(message)
		self.chat_log.configure(state="disabled")
		self.chat_log.see("end")
		self._update_temperature_label()

	def _append_message_to_log(self, message: ChatMessage) -> None:
		speaker = ASSISTANT_NAME if message.role == "assistant" else "You"
		name_tag = "assistant_name" if message.role == "assistant" else "user_name"
		text_tag = "assistant_text" if message.role == "assistant" else "user_text"
		self.chat_log.insert("end", f"{speaker}\n", name_tag)
		self.chat_log.insert("end", f"{message.content.strip()}\n", text_tag)
		self.chat_log.insert("end", f"{message.timestamp}\n\n", "meta")

	def _add_message(self, role: str, content: str) -> None:
		message = ChatMessage(role=role, content=content.strip())
		self.chat_messages.append(message)
		self.chat_messages = self.chat_messages[-MAX_HISTORY_MESSAGES:]
		self.chat_log.configure(state="normal")
		self._append_message_to_log(message)
		self.chat_log.configure(state="disabled")
		self.chat_log.see("end")
		self._save_settings()

	def _default_session_name(self) -> str:
		return datetime.now().strftime("Dexter Session %Y-%m-%d %H-%M")

	def _sanitize_session_name(self, name: str) -> str:
		cleaned = "".join(character if character.isalnum() or character in {"-", "_", " "} else "_" for character in name)
		cleaned = "_".join(cleaned.split())
		return cleaned or "dexter_session"

	def _session_path_for_name(self, name: str) -> Path:
		SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
		return SESSIONS_DIR / f"{self._sanitize_session_name(name)}.json"

	def _conversation_text(self) -> str:
		lines = [APP_NAME]
		lines.append(f"Exported: {datetime.now().isoformat(timespec='seconds')}")
		lines.append(f"Provider: {self.provider_var.get().strip() or DEFAULT_PROVIDER}")
		lines.append(f"Model: {self.model_var.get().strip()}")
		lines.append(f"Session: {self.current_session_name or 'Unsaved'}")
		lines.append("")
		for message in self.chat_messages:
			speaker = ASSISTANT_NAME if message.role == "assistant" else "You"
			lines.append(f"{speaker} [{message.timestamp}]")
			lines.append(message.content.strip())
			lines.append("")
		return "\n".join(lines).strip() + "\n"

	def _build_messages_for_prompt(self, prompt: str) -> list[dict[str, str]]:
		messages = self._build_api_messages()
		messages.append({"role": "user", "content": prompt.strip()})
		return messages

	def _run_chat_request(self, provider: str, model: str, messages: list[dict[str, str]], temperature: float) -> str:
		if provider == "Local Ollama":
			return self.client.chat(model, messages, temperature)
		return self._create_openai_client().chat(model, messages, temperature)

	def _normalize_startup_provider_selection(self) -> None:
		provider = self.provider_var.get().strip() or DEFAULT_PROVIDER
		if provider == "OpenAI API" and not self._get_openai_api_key():
			self.provider_var.set(DEFAULT_PROVIDER)
			if not self.model_var.get().strip() or self.model_var.get().strip() in OPENAI_CHAT_MODELS:
				self.model_var.set(DEFAULT_MODEL)
			self.settings.provider = DEFAULT_PROVIDER
			self.settings.model = self.model_var.get().strip()

	def _is_ollama_unreachable_error(self, error_text: str) -> bool:
		message = (error_text or "").lower()
		return "unable to reach ollama" in message or "connection refused" in message

	def _is_ollama_timeout_error(self, error_text: str) -> bool:
		message = (error_text or "").lower()
		return "timed out" in message or "timeout" in message

	def _is_ollama_socket_reset_error(self, error_text: str) -> bool:
		message = (error_text or "").lower()
		if "wsarecv" in message and "forcibly closed by the remote host" in message:
			return True
		if "connection reset by peer" in message:
			return True
		return "read tcp" in message and "closed" in message

	def _chat_local_with_retry_and_fallback(
		self,
		selected_model: str,
		messages: list[dict[str, str]],
		temperature: float,
	) -> str:
		try:
			return self.client.chat(selected_model, messages, temperature)
		except Exception as first_exc:
			first_error = str(first_exc)
			if self._is_ollama_unreachable_error(first_error):
				try:
					self._start_ollama_runtime()
					return self.client.chat(selected_model, messages, temperature)
				except Exception as restart_exc:
					raise RuntimeError(
						f"{first_error}\n\nDexter tried to auto-start Ollama, but it still failed: {restart_exc}"
					) from restart_exc

			if self._is_ollama_timeout_error(first_error):
				try:
					return self.client.chat(selected_model, messages, temperature)
				except Exception as retry_exc:
					retry_error = str(retry_exc)
					if not self._is_ollama_timeout_error(retry_error) or selected_model == FALLBACK_MODEL:
						raise

					if self.available_models and FALLBACK_MODEL not in self.available_models:
						raise RuntimeError(
							f"{retry_error}\n\nDexter retried once after an Ollama timeout, "
							f"but fallback model {FALLBACK_MODEL} is not installed."
						) from retry_exc

					try:
						fallback_reply = self.client.chat(FALLBACK_MODEL, messages, temperature)
					except Exception as fallback_exc:
						raise RuntimeError(
							f"{retry_error}\n\nDexter retried once and then tried fallback model "
							f"{FALLBACK_MODEL}, but it failed: {fallback_exc}"
						) from fallback_exc

					self.message_queue.put(("model_auto_fallback", (selected_model, FALLBACK_MODEL)))
					return fallback_reply

			if not self._is_ollama_socket_reset_error(first_error):
				raise

			# Retry once for transient local socket resets.
			try:
				return self.client.chat(selected_model, messages, temperature)
			except Exception as retry_exc:
				retry_error = str(retry_exc)
				if not self._is_ollama_socket_reset_error(retry_error) or selected_model == FALLBACK_MODEL:
					raise

				if self.available_models and FALLBACK_MODEL not in self.available_models:
					raise RuntimeError(
						f"{retry_error}\n\nDexter retried once after a transient Ollama connection reset, "
						f"but fallback model {FALLBACK_MODEL} is not installed."
					) from retry_exc

				try:
					fallback_reply = self.client.chat(FALLBACK_MODEL, messages, temperature)
				except Exception as fallback_exc:
					raise RuntimeError(
						f"{retry_error}\n\nDexter retried once and then tried fallback model "
						f"{FALLBACK_MODEL}, but it failed: {fallback_exc}"
					) from fallback_exc

				self.message_queue.put(("model_auto_fallback", (selected_model, FALLBACK_MODEL)))
				return fallback_reply

	def _render_attachments(self) -> None:
		if not self.attached_files:
			self.attachments_var.set("No files attached")
			self.attachments_listbox.delete(0, "end")
			self.remove_file_button.configure(state="disabled")
			return

		total_bytes = 0
		truncated_count = 0
		self.attachments_listbox.delete(0, "end")
		for path in self.attached_files:
			try:
				size = path.stat().st_size
			except OSError:
				size = 0
			total_bytes += size
			truncated = size > MAX_FILE_BYTES
			if truncated:
				truncated_count += 1
			suffix = " (trimmed)" if truncated else ""
			self.attachments_listbox.insert("end", f"{path.name} - {size // 1024 or 1} KB{suffix}")

		summary = [f"{len(self.attached_files)} file(s) attached", f"{max(total_bytes // 1024, 1)} KB selected"]
		if truncated_count:
			summary.append(f"{truncated_count} file(s) exceed the per-file limit")
		self.attachments_var.set(" | ".join(summary))
		self.remove_file_button.configure(state="normal")
		self.attachment_policy_var.set(
			"Attached files stay active for every prompt until removed or cleared. Large files are trimmed before sending."
		)

	def _update_setup_checklist(self, *, models: list[str] | None = None, error: str | None = None) -> None:
		install_ok = self._resolve_ollama_cli() is not None
		runtime_ok = error is None and models is not None
		models_ok = bool(models) and all(model in models for model in RECOMMENDED_MODELS)
		self.setup_install_var.set(f"{'[OK]' if install_ok else '[ ]'} Install Ollama")
		self.setup_runtime_var.set(f"{'[OK]' if runtime_ok else '[ ]'} Start local runtime")
		self.setup_models_var.set(f"{'[OK]' if models_ok else '[ ]'} Install recommended models")

	def _begin_activity(self, operation: str, status: str, guidance: str) -> None:
		self.active_operation = operation
		self.operation_started_at = time.time()
		if operation == "chat":
			self.chat_failed = False
		self.operation_var.set(status)
		self.status_var.set(status)
		self.runtime_guidance_var.set(guidance)
		self.elapsed_var.set("Elapsed: 0s")
		self.activity_bar.start(10)
		self._set_busy(True)
		self._tick_activity_elapsed()

	def _tick_activity_elapsed(self) -> None:
		if not self.active_operation or self.operation_started_at is None:
			return
		elapsed = int(time.time() - self.operation_started_at)
		self.elapsed_var.set(f"Elapsed: {elapsed}s")
		self.root.after(500, self._tick_activity_elapsed)

	def _end_activity(self, status: str | None = None) -> None:
		self.active_operation = None
		self.operation_started_at = None
		self.activity_bar.stop()
		self.operation_var.set("Idle")
		self.elapsed_var.set("")
		if status:
			self.status_var.set(status)
		self._set_busy(False)

	def _build_attachment_context(self) -> str:
		if not self.attached_files:
			return ""

		chunks: list[str] = []
		total_size = 0
		for file_path in self.attached_files:
			if not file_path.exists():
				continue
			try:
				text = file_path.read_text(encoding="utf-8", errors="replace")
			except OSError as exc:
				chunks.append(f"File: {file_path}\n[Unable to read file: {exc}]")
				continue

			text = text.strip()
			if not text:
				chunks.append(f"File: {file_path}\n[File is empty]")
				continue

			encoded_length = len(text.encode("utf-8", errors="ignore"))
			if encoded_length > MAX_FILE_BYTES:
				text = text.encode("utf-8", errors="ignore")[:MAX_FILE_BYTES].decode("utf-8", errors="ignore")
				text += "\n\n[Truncated for context size]"
				encoded_length = len(text.encode("utf-8", errors="ignore"))

			if total_size + encoded_length > MAX_TOTAL_ATTACHMENT_BYTES:
				remaining = MAX_TOTAL_ATTACHMENT_BYTES - total_size
				if remaining <= 0:
					break
				text = text.encode("utf-8", errors="ignore")[:remaining].decode("utf-8", errors="ignore")
				text += "\n\n[Global attachment limit reached]"
				encoded_length = len(text.encode("utf-8", errors="ignore"))

			total_size += encoded_length
			chunks.append(f"File: {file_path}\n{text}")

		if not chunks:
			return ""

		return (
			"Attached local files are included below. Use them as user-provided context. "
			"If the files are truncated, say so and avoid inventing missing content.\n\n"
			+ "\n\n---\n\n".join(chunks)
		)

	def _build_api_messages(self) -> list[dict[str, str]]:
		messages = [{"role": "system", "content": self.system_prompt_box.get("1.0", "end").strip()}]
		attachment_context = self._build_attachment_context()
		if attachment_context:
			messages.append({"role": "system", "content": attachment_context})
		for message in self.chat_messages:
			if message.role not in {"user", "assistant"}:
				continue
			messages.append({"role": message.role, "content": message.content})
		return messages

	def _load_dotenv_file(self) -> None:
		if load_dotenv is not None and DOTENV_PATH.exists():
			load_dotenv(DOTENV_PATH, override=True)

	def _get_openai_api_key(self) -> str:
		self._load_dotenv_file()
		return os.environ.get("OPENAI_API_KEY", "").strip()

	def _ffmpeg_ready(self) -> bool:
		return shutil.which("ffmpeg") is not None

	def _refresh_provider_ui(self) -> None:
		provider = self.provider_var.get().strip() or DEFAULT_PROVIDER
		if provider not in self.provider_models:
			provider = DEFAULT_PROVIDER
			self.provider_var.set(provider)
		values = self.available_models if provider == "Local Ollama" and self.available_models else self.provider_models[provider]
		self.model_combo.configure(values=values)
		if self.model_var.get() not in values:
			self.model_var.set(values[0])
		self._update_api_status()
		self._update_current_session_label()

	def _update_api_status(self) -> None:
		api_key = self._get_openai_api_key()
		ffmpeg_ready = self._ffmpeg_ready()
		if api_key:
			api_state = "OpenAI key detected via .env"
		else:
			api_state = "No OPENAI_API_KEY found in project .env"
		ffmpeg_state = "ffmpeg ready" if ffmpeg_ready else "ffmpeg not visible in this shell yet"
		self.api_status_var.set(f"{api_state} | Whisper: {ffmpeg_state}")

	def _on_provider_changed(self, _event: tk.Event | None = None) -> None:
		self._refresh_provider_ui()
		self._save_settings()

	def _on_runtime_mode_changed(self) -> None:
		mode = "GPU-first" if self.prefer_gpu_var.get() else "CPU-safe"
		self.status_var.set(f"Runtime preference set to {mode}")
		self._save_settings()

	def _create_openai_client(self) -> HostedOpenAIClient:
		api_key = self._get_openai_api_key()
		if not api_key:
			raise RuntimeError("OPENAI_API_KEY is missing. Add it to the project .env file first.")
		return HostedOpenAIClient(api_key)

	def _transcript_path_for(self, source_path: Path) -> Path:
		TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
		stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
		return TRANSCRIPTS_DIR / f"{source_path.stem}_{stamp}.txt"

	def _image_path(self) -> Path:
		IMAGES_DIR.mkdir(parents=True, exist_ok=True)
		stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
		return IMAGES_DIR / f"dexter_image_{stamp}.png"

	def _export_path(self) -> Path:
		EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
		stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
		return EXPORTS_DIR / f"dexter_chat_{stamp}.txt"

	def _resolve_ollama_cli(self) -> Path | None:
		if OLLAMA_EXE_PATH.exists():
			return OLLAMA_EXE_PATH
		cli_path = shutil.which("ollama")
		return Path(cli_path) if cli_path else None

	def _is_ollama_memory_error(self, error_text: str) -> bool:
		message = (error_text or "").lower()
		return "requires more system memory" in message or "is available" in message and "system memory" in message

	def _handle_chat_error(self, error_text: str) -> str:
		if self.provider_var.get().strip() != "Local Ollama":
			self.runtime_guidance_var.set("Review the runtime error in the conversation and try again.")
			return error_text

		if not self._is_ollama_memory_error(error_text):
			self.runtime_guidance_var.set("Review the runtime error in the conversation and try again once the local model is ready.")
			return error_text

		selected_model = self.model_var.get().strip()
		fallback_available = FALLBACK_MODEL in self.available_models
		if fallback_available and selected_model != FALLBACK_MODEL:
			self.model_var.set(FALLBACK_MODEL)
			self.status_var.set(f"{selected_model} did not fit in memory")
			self.runtime_guidance_var.set(
				f"{selected_model} needs more memory than Ollama has available right now. Dexter switched to {FALLBACK_MODEL}. Send the prompt again with the smaller model."
			)
			self._save_settings()
			return (
				f"{error_text}\n\nDexter switched the selected model to {FALLBACK_MODEL}. "
				"Send the prompt again with the smaller local model."
			)

		self.status_var.set("Selected model does not fit available memory")
		self.runtime_guidance_var.set(
			f"{selected_model} needs more memory than Ollama has available right now. Choose {FALLBACK_MODEL} or close other apps and try again."
		)
		return error_text

	def _set_runtime_guidance(self, *, models: list[str] | None = None, error: str | None = None) -> None:
		self._update_setup_checklist(models=models, error=error)
		self._update_api_status()
		if not self._resolve_ollama_cli():
			self.connection_var.set("Ollama not installed")
			self.status_var.set("Install Ollama to use Dexter AI")
			self.runtime_guidance_var.set("Use Install Ollama, then Start Ollama, then pull the recommended models.")
			return

		if error:
			self.connection_var.set("Ollama unavailable")
			self.status_var.set("Ollama is installed but not ready")
			self.runtime_guidance_var.set("Use Start Ollama. If it still fails, open the Ollama app directly and try Refresh Models again.")
			return

		if models is None:
			self.connection_var.set("Checking Ollama...")
			self.status_var.set("Checking local runtime")
			self.runtime_guidance_var.set("Dexter is checking whether Ollama is running and which models are available.")
			return

		missing_models = [model for model in RECOMMENDED_MODELS if model not in models]
		if not models:
			self.connection_var.set("Ollama connected")
			self.status_var.set("No local models installed yet")
			self.runtime_guidance_var.set("Use Pull Recommended to install the baseline models for Dexter AI.")
		elif missing_models:
			self.connection_var.set("Ollama connected")
			self.status_var.set(f"{len(models)} model(s) installed")
			self.runtime_guidance_var.set("Recommended models missing: " + ", ".join(missing_models))
		else:
			self.connection_var.set("Ollama connected")
			self.status_var.set(f"Ready with {len(models)} model(s)")
			self.runtime_guidance_var.set("Choose a model and start chatting with Dexter.")

	def install_ollama(self) -> None:
		opened = webbrowser.open(OLLAMA_DOWNLOAD_URL)
		if opened:
			self.status_var.set("Opened Ollama download page")
			self.runtime_guidance_var.set("Install Ollama, then return here and click Start Ollama or Refresh Models.")
		else:
			messagebox.showinfo(APP_NAME, f"Open this URL to install Ollama:\n\n{OLLAMA_DOWNLOAD_URL}")

	def pull_recommended_models(self) -> None:
		if self.worker_thread and self.worker_thread.is_alive():
			messagebox.showinfo(APP_NAME, "Wait for the current response to finish before pulling models.")
			return
		self._begin_activity(
			"pull-models",
			"Preparing recommended models...",
			"Dexter will start Ollama if needed, then pull the recommended local models.",
		)

		def worker() -> None:
			try:
				self._start_ollama_runtime()
				cli_path = self._resolve_ollama_cli()
				if not cli_path:
					raise RuntimeError("Ollama is not installed. Install it first, then pull models.")

				for model in RECOMMENDED_MODELS:
					self.message_queue.put(("pull_status", f"Pulling {model}..."))
					completed = subprocess.run(
						[str(cli_path), "pull", model],
						capture_output=True,
						text=True,
						check=False,
					)
					if completed.returncode != 0:
						error_text = (completed.stderr or completed.stdout or "Unknown pull error").strip()
						raise RuntimeError(f"Failed to pull {model}: {error_text}")

				self.message_queue.put(("pull_complete", None))
			except Exception as exc:
				self.message_queue.put(("pull_error", str(exc)))

		threading.Thread(target=worker, daemon=True).start()

	def attach_files(self) -> None:
		if self.active_operation:
			messagebox.showinfo(APP_NAME, "Wait for the current operation to finish before changing attached files.")
			return
		selected_paths = filedialog.askopenfilenames(
			title="Attach Files For Dexter",
			filetypes=[
				(
					"Supported files",
					"*.py *.txt *.md *.json *.csv *.tsv *.js *.html *.css *.yaml *.yml *.xml *.ini *.cfg *.ps1 *.bat *.log *.sql",
				),
				("All files", "*.*"),
			],
		)
		if not selected_paths:
			return

		added = 0
		skipped: list[str] = []
		current = {path.resolve() for path in self.attached_files}
		for raw_path in selected_paths:
			path = Path(raw_path)
			try:
				resolved = path.resolve()
			except OSError:
				skipped.append(path.name)
				continue
			if resolved.suffix.lower() not in SUPPORTED_ATTACHMENT_SUFFIXES:
				skipped.append(path.name)
				continue
			if resolved in current:
				continue
			self.attached_files.append(resolved)
			current.add(resolved)
			added += 1

		self._render_attachments()
		self._save_settings()
		if added:
			self.status_var.set(f"Attached {added} file(s) for prompt context")
		if skipped:
			messagebox.showinfo(
				APP_NAME,
				"Some files were skipped because they are unsupported text formats:\n\n" + "\n".join(skipped[:8]),
			)

	def clear_files(self) -> None:
		if not self.attached_files:
			return
		confirmed = messagebox.askyesno(APP_NAME, f"Clear all {len(self.attached_files)} attached file(s) from Dexter's prompt context?")
		if not confirmed:
			return
		self.attached_files.clear()
		self._render_attachments()
		self._save_settings()
		self.status_var.set("Attached files cleared")

	def remove_selected_file(self) -> None:
		selection = self.attachments_listbox.curselection()
		if not selection:
			messagebox.showinfo(APP_NAME, "Select a file first.")
			return
		index = selection[0]
		removed = self.attached_files.pop(index)
		self._render_attachments()
		self._save_settings()
		self.status_var.set(f"Removed {removed.name} from prompt context")

	def new_session(self) -> None:
		if self.active_operation:
			messagebox.showinfo(APP_NAME, "Wait for the current operation to finish before starting a new session.")
			return
		if len(self.chat_messages) > 1 or self.attached_files:
			confirmed = messagebox.askyesno(APP_NAME, "Start a new session and clear the current conversation and attachments?")
			if not confirmed:
				return
		self.current_session_name = ""
		self.chat_messages = [
			ChatMessage(
				role="assistant",
				content="New session started. Dexter is ready for the next task.",
			)
		]
		self.attached_files.clear()
		self._render_history()
		self._render_attachments()
		self._update_current_session_label()
		self._save_settings()
		self.status_var.set("New session started")

	def save_session(self) -> None:
		default_name = self.current_session_name or self._default_session_name()
		name = simpledialog.askstring(APP_NAME, "Save session as:", initialvalue=default_name)
		if not name:
			return
		self.current_session_name = name.strip()
		session_payload = {
			"session_name": self.current_session_name,
			"saved_at": datetime.now().isoformat(timespec="seconds"),
			"provider": self.provider_var.get().strip() or DEFAULT_PROVIDER,
			"model": self.model_var.get().strip(),
			"system_prompt": self.system_prompt_box.get("1.0", "end").strip(),
			"temperature": round(self.temperature_var.get(), 2),
			"attached_files": [str(path) for path in self.attached_files if path.exists()],
			"messages": [asdict(message) for message in self.chat_messages],
		}
		session_path = self._session_path_for_name(self.current_session_name)
		session_path.write_text(json.dumps(session_payload, indent=2), encoding="utf-8")
		self._update_current_session_label()
		self._save_settings()
		self.status_var.set(f"Saved session to {session_path.name}")

	def load_session(self) -> None:
		SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
		session_path = filedialog.askopenfilename(
			title="Load Dexter Session",
			initialdir=str(SESSIONS_DIR),
			filetypes=[("Dexter sessions", "*.json"), ("All files", "*.*")],
		)
		if not session_path:
			return
		payload = json.loads(Path(session_path).read_text(encoding="utf-8"))
		self.current_session_name = payload.get("session_name", Path(session_path).stem)
		self.provider_var.set(payload.get("provider", DEFAULT_PROVIDER))
		self.model_var.set(payload.get("model", DEFAULT_MODEL))
		self.temperature_var.set(float(payload.get("temperature", 0.4)))
		self.system_prompt_box.delete("1.0", "end")
		self.system_prompt_box.insert("1.0", payload.get("system_prompt", self.settings.system_prompt))
		self.chat_messages = [ChatMessage(**entry) for entry in payload.get("messages", [])] or [
			ChatMessage(role="assistant", content="Loaded session. Dexter is ready.")
		]
		self.attached_files = [Path(path) for path in payload.get("attached_files", []) if Path(path).exists()]
		self._refresh_provider_ui()
		self._render_history()
		self._render_attachments()
		self._update_current_session_label()
		self._save_settings()
		self.status_var.set(f"Loaded session {self.current_session_name}")

	def export_chat(self) -> None:
		EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
		target_path = filedialog.asksaveasfilename(
			title="Export Dexter Chat",
			initialdir=str(EXPORTS_DIR),
			initialfile=self._export_path().name,
			defaultextension=".txt",
			filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
		)
		if not target_path:
			return
		Path(target_path).write_text(self._conversation_text(), encoding="utf-8")
		self.status_var.set(f"Exported chat to {Path(target_path).name}")

	def open_compare_dialog(self) -> None:
		base_prompt = self.prompt_box.get("1.0", "end").strip()
		if not base_prompt:
			base_prompt = simpledialog.askstring(APP_NAME, "Enter the prompt to compare models with:") or ""
		if not base_prompt.strip():
			return

		primary_provider = self.provider_var.get().strip() or DEFAULT_PROVIDER
		primary_model = self.model_var.get().strip()
		compare_window = tk.Toplevel(self.root)
		compare_window.title("Model Comparison")
		compare_window.geometry("1180x760")
		compare_window.configure(bg="#0c0c0e")

		secondary_provider_var = tk.StringVar(value="OpenAI API" if primary_provider == "Local Ollama" else "Local Ollama")
		secondary_model_var = tk.StringVar(value="")

		container = ttk.Frame(compare_window, style="Root.TFrame", padding=18)
		container.pack(fill="both", expand=True)
		container.columnconfigure(0, weight=1)
		container.rowconfigure(2, weight=1)

		ttk.Label(container, text="Model Comparison", style="Title.TLabel").grid(row=0, column=0, sticky="w")
		ttk.Label(container, text=f"Primary: {primary_provider} / {primary_model}", style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 12))

		control_frame = ttk.Frame(container, style="Card.TFrame", padding=14)
		control_frame.grid(row=2, column=0, sticky="nsew")
		control_frame.columnconfigure(0, weight=1)
		control_frame.columnconfigure(1, weight=1)
		control_frame.columnconfigure(2, weight=1)
		control_frame.columnconfigure(3, weight=1)

		ttk.Label(control_frame, text="Secondary Provider", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
		secondary_provider_combo = ttk.Combobox(
			control_frame,
			textvariable=secondary_provider_var,
			state="readonly",
			style="Dexter.TCombobox",
			values=["Local Ollama", "OpenAI API"],
		)
		secondary_provider_combo.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(6, 0))

		ttk.Label(control_frame, text="Secondary Model", style="Muted.TLabel").grid(row=0, column=1, sticky="w")
		secondary_model_combo = ttk.Combobox(
			control_frame,
			textvariable=secondary_model_var,
			state="readonly",
			style="Dexter.TCombobox",
			values=[],
		)
		secondary_model_combo.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=(6, 0))

		def refresh_secondary_models(_event: tk.Event | None = None) -> None:
			provider = secondary_provider_var.get().strip() or DEFAULT_PROVIDER
			values = self.available_models if provider == "Local Ollama" and self.available_models else self.provider_models.get(provider, [])
			secondary_model_combo.configure(values=values)
			if values:
				secondary_model_var.set(values[0])

		secondary_provider_combo.bind("<<ComboboxSelected>>", refresh_secondary_models)
		refresh_secondary_models()

		compare_button = ttk.Button(control_frame, text="Run Comparison", style="Dexter.TButton")
		compare_button.grid(row=1, column=2, sticky="ew", padx=(0, 8), pady=(6, 0))
		ttk.Label(control_frame, text="Results stay outside the main chat and do not modify the current conversation.", style="Muted.TLabel", wraplength=250).grid(row=1, column=3, sticky="w", pady=(6, 0))

		results_frame = ttk.Frame(container, style="Root.TFrame")
		results_frame.grid(row=3, column=0, sticky="nsew", pady=(16, 0))
		results_frame.columnconfigure(0, weight=1)
		results_frame.columnconfigure(1, weight=1)
		results_frame.rowconfigure(1, weight=1)

		left_title = ttk.Label(results_frame, text=f"{primary_provider} / {primary_model}", style="CardTitle.TLabel")
		left_title.grid(row=0, column=0, sticky="w")
		right_title = ttk.Label(results_frame, text="Secondary result", style="CardTitle.TLabel")
		right_title.grid(row=0, column=1, sticky="w", padx=(12, 0))

		left_text = scrolledtext.ScrolledText(results_frame, wrap="word", bg="#101115", fg="#f3f4f6", insertbackground="#ffffff", relief="flat", borderwidth=0, padx=14, pady=14, font=("Segoe UI", 10))
		left_text.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
		right_text = scrolledtext.ScrolledText(results_frame, wrap="word", bg="#101115", fg="#f3f4f6", insertbackground="#ffffff", relief="flat", borderwidth=0, padx=14, pady=14, font=("Segoe UI", 10))
		right_text.grid(row=1, column=1, sticky="nsew", padx=(6, 0))

		def run_compare() -> None:
			secondary_provider = secondary_provider_var.get().strip() or DEFAULT_PROVIDER
			secondary_model = secondary_model_var.get().strip()
			if not secondary_model:
				messagebox.showerror(APP_NAME, "Choose a secondary model first.", parent=compare_window)
				return
			compare_button.configure(state="disabled")
			left_text.delete("1.0", "end")
			right_text.delete("1.0", "end")
			self._begin_activity(
				"compare",
				"Comparing models...",
				"Dexter is sending the same prompt to both models and will show the outputs side by side.",
			)
			messages = self._build_messages_for_prompt(base_prompt)
			temperature = round(self.temperature_var.get(), 2)

			def worker() -> None:
				try:
					primary_reply = self._run_chat_request(primary_provider, primary_model, messages, temperature)
					secondary_reply = self._run_chat_request(secondary_provider, secondary_model, messages, temperature)

					def apply_results() -> None:
						if compare_window.winfo_exists():
							left_text.insert("1.0", primary_reply)
							right_title.configure(text=f"{secondary_provider} / {secondary_model}")
							right_text.insert("1.0", secondary_reply)
						compare_button.configure(state="normal")
						self._end_activity("Comparison complete")

					self.root.after(0, apply_results)
				except Exception as exc:
					def apply_error() -> None:
						if compare_window.winfo_exists():
							compare_button.configure(state="normal")
						self._end_activity("Comparison failed")
						messagebox.showerror(APP_NAME, str(exc), parent=compare_window)

					self.root.after(0, apply_error)

			threading.Thread(target=worker, daemon=True).start()

		compare_button.configure(command=run_compare)

	def start_ollama(self) -> None:
		self.connection_var.set("Starting local runtime...")
		self._begin_activity(
			"start-ollama",
			"Starting Ollama...",
			"Dexter is trying the installed Ollama app first, then a GPU-first local server, with CPU only as a last fallback.",
		)

		def worker() -> None:
			try:
				self._start_ollama_runtime()
				self.message_queue.put(("ollama_started", None))
			except Exception as exc:
				self.message_queue.put(("ollama_start_error", str(exc)))

		threading.Thread(target=worker, daemon=True).start()

	def _start_ollama_runtime(self) -> None:
		if self._ollama_api_ready(timeout_seconds=2.0):
			return

		if OLLAMA_APP_PATH.exists():
			subprocess.Popen([str(OLLAMA_APP_PATH)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
			if self._ollama_api_ready(timeout_seconds=12.0):
				return

		if not OLLAMA_EXE_PATH.exists():
			raise RuntimeError("Ollama is not installed. Install it first, then try again.")

		if not self.prefer_gpu_var.get():
			cpu_env = os.environ.copy()
			cpu_env["OLLAMA_LLM_LIBRARY"] = "cpu"
			subprocess.Popen(
				[str(OLLAMA_EXE_PATH), "serve"],
				stdout=subprocess.DEVNULL,
				stderr=subprocess.DEVNULL,
				creationflags=subprocess.CREATE_NO_WINDOW,
				env=cpu_env,
			)
			if not self._ollama_api_ready(timeout_seconds=20.0):
				raise RuntimeError(
					"Ollama started in CPU-safe mode but the API did not become ready. Open the Ollama app directly and try again."
				)
			return

		gpu_env = os.environ.copy()
		gpu_env["OLLAMA_VULKAN"] = "1"
		subprocess.Popen(
			[str(OLLAMA_EXE_PATH), "serve"],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
			env=gpu_env,
		)
		if self._ollama_api_ready(timeout_seconds=20.0):
			return

		default_env = os.environ.copy()
		subprocess.Popen(
			[str(OLLAMA_EXE_PATH), "serve"],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
			env=default_env,
		)
		if self._ollama_api_ready(timeout_seconds=12.0):
			return

		cpu_env = os.environ.copy()
		cpu_env["OLLAMA_LLM_LIBRARY"] = "cpu"
		subprocess.Popen(
			[str(OLLAMA_EXE_PATH), "serve"],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
			env=cpu_env,
		)
		if not self._ollama_api_ready(timeout_seconds=20.0):
			raise RuntimeError(
				"Ollama started but the API did not become ready. Open the Ollama app directly and try again."
			)

	def _ollama_api_ready(self, timeout_seconds: float) -> bool:
		deadline = time.time() + timeout_seconds
		while time.time() < deadline:
			try:
				self.client.list_models()
				return True
			except Exception:
				time.sleep(0.5)
		return False

	def _submit_event(self, _event: tk.Event) -> str:
		self.send_prompt()
		return "break"

	def send_prompt(self) -> None:
		if self.active_operation:
			messagebox.showinfo(APP_NAME, "Wait for the current operation to finish first.")
			return
		if self.worker_thread and self.worker_thread.is_alive():
			messagebox.showinfo(APP_NAME, "Dexter is still working on the previous response.")
			return

		prompt = self.prompt_box.get("1.0", "end").strip()
		if not prompt:
			return

		selected_model = self.model_var.get().strip()
		if not selected_model:
			messagebox.showerror(APP_NAME, "Choose a model before sending a prompt.")
			return
		provider = self.provider_var.get().strip() or DEFAULT_PROVIDER
		if provider == "Local Ollama":
			if not self.available_models:
				messagebox.showerror(APP_NAME, "No installed local models are available yet. Use Pull Recommended first.")
				return
			if selected_model not in self.available_models:
				messagebox.showerror(
					APP_NAME,
					f"{selected_model} is not installed locally. Use Pull Recommended or choose an installed model.",
				)
				return
		else:
			if not self._get_openai_api_key():
				messagebox.showerror(APP_NAME, "OPENAI_API_KEY is missing. Add it to the project .env file first.")
				return

		self._add_message("user", prompt)
		self.prompt_box.delete("1.0", "end")
		self._begin_activity(
			"chat",
			f"Dexter is thinking with {selected_model}...",
			"Dexter is sending your prompt, attached file context, and conversation history to the local model.",
		)

		payload_messages = self._build_api_messages()
		temperature = round(self.temperature_var.get(), 2)

		def worker() -> None:
			try:
				if provider == "Local Ollama":
					reply = self._chat_local_with_retry_and_fallback(selected_model, payload_messages, temperature)
				else:
					reply = self._create_openai_client().chat(selected_model, payload_messages, temperature)
				self.message_queue.put(("assistant_reply", reply))
			except Exception as exc:
				self.message_queue.put(("error", str(exc)))
			finally:
				self.message_queue.put(("done", None))

		self.worker_thread = threading.Thread(target=worker, daemon=True)
		self.worker_thread.start()

	def clear_chat(self) -> None:
		if self.worker_thread and self.worker_thread.is_alive():
			messagebox.showinfo(APP_NAME, "Wait for the current response to finish before clearing the chat.")
			return

		self.chat_messages = [
			ChatMessage(
				role="assistant",
				content="Conversation cleared. Dexter is ready for the next task.",
			)
		]
		self._render_history()
		self.status_var.set("Conversation cleared")
		self._save_settings()

	def refresh_models(self) -> None:
		if self.active_operation and self.active_operation not in {"refresh-models", "start-ollama", "pull-models"}:
			return
		self._begin_activity(
			"refresh-models",
			"Refreshing Ollama models...",
			"Dexter is checking which local models are installed and ready.",
		)
		self._set_runtime_guidance(models=None)

		def worker() -> None:
			try:
				models = self.client.list_models()
				self.message_queue.put(("models", models))
			except Exception as exc:
				self.message_queue.put(("models_error", str(exc)))

		threading.Thread(target=worker, daemon=True).start()

	def test_connection(self) -> None:
		self.refresh_models()

	def generate_image(self) -> None:
		prompt = simpledialog.askstring(APP_NAME, "Describe the image Dexter should generate:")
		if not prompt:
			return
		self._begin_activity(
			"image",
			"Generating image...",
			"Dexter is sending your image prompt to OpenAI and saving the result locally.",
		)

		def worker() -> None:
			try:
				image_bytes = self._create_openai_client().generate_image(prompt)
				output_path = self._image_path()
				output_path.write_bytes(image_bytes)
				self.message_queue.put(("image_complete", str(output_path)))
			except Exception as exc:
				self.message_queue.put(("image_error", str(exc)))

		threading.Thread(target=worker, daemon=True).start()

	def transcribe_audio(self) -> None:
		file_path = filedialog.askopenfilename(
			title="Select Audio For Whisper",
			filetypes=[("Audio files", "*.mp3 *.wav *.m4a *.mp4 *.aac *.flac *.ogg"), ("All files", "*.*")],
		)
		if not file_path:
			return
		if whisper is None:
			messagebox.showerror(APP_NAME, "openai-whisper is not installed in the active environment.")
			return
		if not self._ffmpeg_ready():
			messagebox.showerror(APP_NAME, "ffmpeg is not visible in this terminal session yet. Restart VS Code terminals and try again.")
			return
		self._begin_activity(
			"transcribe",
			"Transcribing audio...",
			"Dexter is using the local Whisper model to create a transcript and save it to disk.",
		)

		def worker() -> None:
			try:
				if self.whisper_model is None:
					self.whisper_model = whisper.load_model(WHISPER_MODEL_NAME)
				result = self.whisper_model.transcribe(file_path)
				transcript = result.get("text", "").strip()
				if not transcript:
					raise RuntimeError("Whisper returned an empty transcript.")
				output_path = self._transcript_path_for(Path(file_path))
				output_path.write_text(transcript, encoding="utf-8")
				self.message_queue.put(("transcription_complete", str(output_path)))
			except Exception as exc:
				self.message_queue.put(("transcription_error", str(exc)))

		threading.Thread(target=worker, daemon=True).start()

	def save_settings_from_ui(self) -> None:
		self._save_settings()
		self.status_var.set("Settings saved")

	def _save_settings(self) -> None:
		SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
		self.settings.provider = self.provider_var.get().strip() or DEFAULT_PROVIDER
		self.settings.model = self.model_var.get().strip() or DEFAULT_MODEL
		self.settings.prefer_gpu = bool(self.prefer_gpu_var.get())
		self.settings.current_session = self.current_session_name
		self.settings.system_prompt = self.system_prompt_box.get("1.0", "end").strip()
		self.settings.temperature = round(self.temperature_var.get(), 2)
		self.settings.window_geometry = self.root.geometry()
		self.settings.history = [asdict(message) for message in self.chat_messages]
		self.settings.attached_files = [str(path) for path in self.attached_files if path.exists()]
		SETTINGS_PATH.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")

	def _load_settings(self) -> AppSettings:
		if not SETTINGS_PATH.exists():
			return AppSettings()
		try:
			payload = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
			return AppSettings(**payload)
		except Exception as exc:
			self._startup_warnings.append(
				f"Settings file could not be loaded and was reset to defaults.\nPath: {SETTINGS_PATH}\nReason: {exc}"
			)
			return AppSettings()

	def _poll_queue(self) -> None:
		processed = 0
		while processed < MAX_QUEUE_EVENTS_PER_TICK:
			try:
				event_type, payload = self.message_queue.get_nowait()
			except queue.Empty:
				break
			processed += 1

			if event_type == "assistant_reply":
				self._add_message("assistant", str(payload))
			elif event_type == "error":
				message = self._handle_chat_error(str(payload))
				self._add_message("assistant", f"I hit a runtime problem: {message}")
				self.chat_failed = True
				if not self.status_var.get().strip() or self.status_var.get() == "Idle":
					self.status_var.set("Request failed")
			elif event_type == "model_auto_fallback":
				from_model, to_model = payload
				self.model_var.set(str(to_model))
				self.status_var.set(f"Switched from {from_model} to {to_model} after a runtime reset")
				self.runtime_guidance_var.set(
					f"Dexter auto-retried your prompt, then switched to {to_model} after a transient Ollama socket reset."
				)
				self._save_settings()
			elif event_type == "done":
				self._end_activity("Request failed" if self.chat_failed else "Response complete")
			elif event_type == "models":
				models = list(payload)
				self.available_models = models
				if not models:
					models = [DEFAULT_MODEL, FALLBACK_MODEL]
				self._set_runtime_guidance(models=self.available_models)
				self.model_combo.configure(values=models)
				if self.model_var.get() not in models:
					preferred = DEFAULT_MODEL if DEFAULT_MODEL in models else models[0]
					self.model_var.set(preferred)
					self._save_settings()
				self._refresh_provider_ui()
				self._end_activity(None)
			elif event_type == "models_error":
				self.available_models = []
				self._set_runtime_guidance(error=str(payload))
				self.model_combo.configure(values=[DEFAULT_MODEL, FALLBACK_MODEL])
				if not self.model_var.get().strip():
					self.model_var.set(DEFAULT_MODEL)
				self._refresh_provider_ui()
				self._end_activity(None)
			elif event_type == "ollama_started":
				self.runtime_guidance_var.set("Refreshing installed models and verifying readiness.")
				self.refresh_models()
			elif event_type == "ollama_start_error":
				self._set_runtime_guidance(error=str(payload))
				self._end_activity(None)
				messagebox.showerror(APP_NAME, str(payload))
			elif event_type == "pull_status":
				self.status_var.set(str(payload))
				self.operation_var.set(str(payload))
			elif event_type == "pull_complete":
				self.runtime_guidance_var.set("Refreshing the model list so Dexter can use the newly installed models.")
				self.refresh_models()
			elif event_type == "pull_error":
				self.runtime_guidance_var.set(str(payload))
				self._end_activity("Model pull failed")
				messagebox.showerror(APP_NAME, str(payload))
			elif event_type == "image_complete":
				self._end_activity("Image generation complete")
				self._add_message("assistant", f"Image saved to {payload}")
			elif event_type == "image_error":
				self._end_activity("Image generation failed")
				messagebox.showerror(APP_NAME, str(payload))
			elif event_type == "transcription_complete":
				self._end_activity("Transcription complete")
				self._add_message("assistant", f"Transcript saved to {payload}")
			elif event_type == "transcription_error":
				self._end_activity("Transcription failed")
				messagebox.showerror(APP_NAME, str(payload))

		next_delay_ms = 20 if not self.message_queue.empty() else 120
		self.root.after(next_delay_ms, self._poll_queue)

	def _set_busy(self, is_busy: bool) -> None:
		state = "disabled" if is_busy else "normal"
		text_state = "disabled" if is_busy else "normal"
		for widget in (
			self.send_button,
			self.clear_button,
			self.new_session_button,
			self.save_session_button,
			self.load_session_button,
			self.export_chat_button,
			self.compare_models_button,
			self.refresh_button,
			self.test_button,
			self.start_ollama_button,
			self.install_ollama_button,
			self.pull_models_button,
			self.prefer_gpu_check,
			self.generate_image_button,
			self.transcribe_audio_button,
			self.save_button,
			self.attach_files_button,
			self.clear_files_button,
		):
			widget.configure(state=state)
		self.provider_combo.configure(state="disabled" if is_busy else "readonly")
		self.model_combo.configure(state="disabled" if is_busy else "readonly")
		self.attachments_listbox.configure(state=text_state)
		if is_busy:
			self.remove_file_button.configure(state="disabled")
		else:
			remove_state = "normal" if self.attached_files else "disabled"
			self.remove_file_button.configure(state=remove_state)
		self.prompt_box.configure(state=text_state)
		self.system_prompt_box.configure(state=text_state)
		self.temperature_scale.configure(state=state)
		if not is_busy:
			self.prompt_box.focus_set()

	def on_close(self) -> None:
		self._save_settings()
		self.root.destroy()


def main() -> None:
	root = tk.Tk()
	DexterAIApp(root)
	root.mainloop()


if __name__ == "__main__":
	main()
