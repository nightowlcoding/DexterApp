# STEP 1: Import dependencies.
# Standard library utilities for exporting data, timestamps, and file checks.
import csv
from datetime import datetime
import os

# Tkinter GUI toolkit and themed widgets.
import tkinter as tk
from tkinter import ttk, messagebox, filedialog


# STEP 2: Define app-level constants.
# App branding constants.
APP_TITLE = "Night Owl 3D Calculator"
LOGO_PATH = r"C:\Users\arnol\OneDrive\Documents\Images\Night Owl 3D.png"


# STEP 3: Core pricing and profitability calculation helpers.
# -----------------------------
# Core cost calculation helpers
# -----------------------------
def calculate_filament_cost(spool_cost, spool_weight_grams, used_grams):
	# Convert spool pricing into per-print filament cost.
	if spool_weight_grams <= 0:
		raise ValueError("Spool weight must be greater than 0.")
	if spool_cost < 0 or used_grams < 0:
		raise ValueError("Filament cost values cannot be negative.")

	cost_per_gram = spool_cost / spool_weight_grams
	return cost_per_gram * used_grams


def calculate_totals(data):
	# Compute all per-unit and batch costs, then derive profitability metrics.
	filament_cost = calculate_filament_cost(
		data["spool_cost"],
		data["spool_weight_grams"],
		data["used_grams"],
	)

	time_cost = data["print_hours"] * data["machine_hourly_cost"]
	labor_cost = (data["labor_minutes"] / 60.0) * data["labor_hourly_cost"]
	hardware_cost = data["hardware_cost"]
	packaging_cost = data["packaging_cost"]

	if any(value < 0 for value in [time_cost, labor_cost, hardware_cost, packaging_cost]):
		raise ValueError("Cost values cannot be negative.")

	unit_cost = filament_cost + time_cost + labor_cost + hardware_cost + packaging_cost
	if data["batch_qty"] <= 0:
		raise ValueError("Batch quantity must be greater than 0.")

	total_batch_cost = unit_cost * data["batch_qty"]
	sale_price = data["sale_price"]
	if sale_price < 0:
		raise ValueError("Sale price cannot be negative.")

	profit = sale_price - unit_cost
	margin_percent = (profit / sale_price * 100) if sale_price > 0 else 0.0
	markup_percent = (profit / unit_cost * 100) if unit_cost > 0 else 0.0
	price_incl_tax = sale_price * (1 + data["sales_tax_percent"] / 100.0)

	return {
		"filament_cost": filament_cost,
		"time_cost": time_cost,
		"labor_cost": labor_cost,
		"hardware_cost": hardware_cost,
		"packaging_cost": packaging_cost,
		"unit_cost": unit_cost,
		"total_batch_cost": total_batch_cost,
		"sale_price": sale_price,
		"price_incl_tax": price_incl_tax,
		"profit": profit,
		"margin_percent": margin_percent,
		"markup_percent": markup_percent,
	}


def recommended_sale_price(unit_cost, desired_margin_percent):
	# Back-calculate sale price needed to hit a target margin percent.
	if desired_margin_percent >= 100:
		raise ValueError("Desired margin must be less than 100%.")
	if desired_margin_percent < 0:
		raise ValueError("Desired margin cannot be negative.")
	if unit_cost < 0:
		raise ValueError("Unit cost cannot be negative.")
	return unit_cost / (1 - desired_margin_percent / 100)


class NightOwl3DCalculatorApp:
	# STEP 4: Build and manage the GUI application.
	# Main desktop application class (UI + state + export actions).
	def __init__(self, root):
		# Window setup and persistent state for latest calculation/export.
		self.root = root
		self.root.title(APP_TITLE)
		screen_width = self.root.winfo_screenwidth()
		screen_height = self.root.winfo_screenheight()
		start_width = min(860, max(720, screen_width - 80))
		start_height = min(820, max(560, screen_height - 140))
		self.root.geometry(f"{start_width}x{start_height}")
		self.root.minsize(680, 540)

		self.logo_image = None
		self.scroll_canvas = None
		self.entries = {}
		self.text_entries = {}
		self.output_vars = {}
		self.status_var = tk.StringVar(value="Ready")
		self.quick_result_var = tk.StringVar(value="Press Calculate to generate pricing results.")
		self.is_dark_mode = False
		self.theme_btn = None
		self.last_quote_meta = None
		self.last_input_data = None
		self.last_results_data = None
		self.last_suggested_price = None

		self._configure_styles()
		self._apply_theme()
		self._build_ui()

	def _configure_styles(self):
		# STEP 4A: Register reusable ttk styles (fonts, paddings, card styles).
		# One-time style definitions (fonts, paddings, reusable style names).
		style = ttk.Style()
		available = style.theme_names()
		if "clam" in available:
			style.theme_use("clam")

		style.configure("App.TFrame", padding=10)
		style.configure("Card.TLabelframe", padding=8)
		style.configure("Card.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
		style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"))
		style.configure("Subtitle.TLabel", font=("Segoe UI", 9))
		style.configure("ResultLabel.TLabel", font=("Segoe UI", 9))
		style.configure("ResultValue.TLabel", font=("Segoe UI", 9, "bold"))
		style.configure("Footer.TLabel", font=("Segoe UI", 9))
		style.configure("TButton", padding=(8, 4))

	def _apply_theme(self):
		# STEP 4B: Apply current theme colors (light/dark) to widgets.
		# Apply light/dark color palette to all ttk components.
		style = ttk.Style()

		if self.is_dark_mode:
			bg = "#0F172A"
			card_bg = "#111827"
			text = "#E5E7EB"
			muted_text = "#94A3B8"
			entry_bg = "#1F2937"
			entry_fg = "#E5E7EB"
			accent = "#334155"
		else:
			bg = "#F8FAFC"
			card_bg = "#FFFFFF"
			text = "#0F172A"
			muted_text = "#475569"
			entry_bg = "#FFFFFF"
			entry_fg = "#111827"
			accent = "#E2E8F0"

		self.root.configure(bg=bg)

		style.configure(".", background=bg, foreground=text)
		style.configure("TFrame", background=bg)
		style.configure("TLabel", background=bg, foreground=text)
		style.configure("Title.TLabel", background=bg, foreground=text)
		style.configure("Subtitle.TLabel", background=bg, foreground=muted_text)
		style.configure("Footer.TLabel", background=bg, foreground=muted_text)

		style.configure(
			"TButton",
			background=accent,
			foreground=text,
			bordercolor=accent,
			focuscolor=accent,
		)
		style.map(
			"TButton",
			background=[("active", accent), ("pressed", accent)],
			foreground=[("disabled", muted_text), ("active", text)],
		)

		style.configure("Card.TLabelframe", background=card_bg, bordercolor=accent)
		style.configure("Card.TLabelframe.Label", background=card_bg, foreground=text)
		style.configure("TLabelframe", background=card_bg, bordercolor=accent)
		style.configure("TLabelframe.Label", background=card_bg, foreground=text)

		style.configure("ResultLabel.TLabel", background=card_bg, foreground=text)
		style.configure("ResultValue.TLabel", background=card_bg, foreground=text)

		style.configure(
			"TEntry",
			fieldbackground=entry_bg,
			background=entry_bg,
			foreground=entry_fg,
			insertcolor=entry_fg,
		)

		if self.theme_btn is not None:
			self.theme_btn.configure(text="Light Mode" if self.is_dark_mode else "Dark Mode")

		if self.scroll_canvas is not None:
			self.scroll_canvas.configure(bg=bg, highlightthickness=0)

	def toggle_theme(self):
		# STEP 4C: User action to switch between light and dark modes.
		# Flip theme mode and refresh widget colors.
		self.is_dark_mode = not self.is_dark_mode
		self._apply_theme()
		mode = "Dark mode enabled" if self.is_dark_mode else "Light mode enabled"
		self.status_var.set(mode)

	def _build_ui(self):
		# STEP 4D: Construct visible UI sections and controls.
		# Build all visible GUI sections: header, inputs, actions, results, footer.
		root_layout = ttk.Frame(self.root)
		root_layout.pack(fill="both", expand=True)

		canvas = tk.Canvas(root_layout, borderwidth=0, highlightthickness=0)
		scrollbar = ttk.Scrollbar(root_layout, orient="vertical", command=canvas.yview)
		canvas.configure(yscrollcommand=scrollbar.set)

		scrollbar.pack(side="right", fill="y")
		canvas.pack(side="left", fill="both", expand=True)

		main = ttk.Frame(canvas, style="App.TFrame")
		canvas_window = canvas.create_window((0, 0), window=main, anchor="nw")
		self.scroll_canvas = canvas

		def _on_main_configure(_event):
			canvas.configure(scrollregion=canvas.bbox("all"))

		def _on_canvas_configure(event):
			canvas.itemconfigure(canvas_window, width=event.width)

		def _on_mousewheel(event):
			canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

		main.bind("<Configure>", _on_main_configure)
		canvas.bind("<Configure>", _on_canvas_configure)
		canvas.bind_all("<MouseWheel>", _on_mousewheel)

		header = ttk.Frame(main)
		header.pack(fill="x", pady=(0, 8))

		self._add_logo(header)

		title_lbl = ttk.Label(header, text=APP_TITLE, style="Title.TLabel")
		title_lbl.pack(anchor="w", pady=(2, 0))

		subtitle = ttk.Label(
			header,
			text="Filament • Time • Sales Price • Profit Margin",
			style="Subtitle.TLabel",
		)
		subtitle.pack(anchor="w", pady=(4, 0))

		input_card = ttk.LabelFrame(main, text="Quote Inputs", style="Card.TLabelframe")
		input_card.pack(fill="x", pady=(0, 8))
		input_card.columnconfigure(1, weight=1)

		text_fields = [
			("quote_name", "Quote Name", "Night Owl Quote"),
			("customer_name", "Customer Name", ""),
		]

		for row_index, (key, label, default) in enumerate(text_fields):
			label_widget = ttk.Label(input_card, text=label)
			label_widget.grid(row=row_index, column=0, sticky="w", padx=(0, 8), pady=3)

			entry = ttk.Entry(input_card, width=30)
			entry.insert(0, default)
			entry.grid(row=row_index, column=1, sticky="ew", pady=3)
			self.text_entries[key] = entry

		fields = [
			("spool_cost", "Filament spool cost ($)", "21.99"),
			("spool_weight_grams", "Spool weight (grams)", "1000"),
			("used_grams", "Filament used (grams)", "120"),
			("print_hours", "Print time (hours)", "5"),
			("machine_hourly_cost", "Machine/electricity ($ per hour)", "0.40"),
			("labor_minutes", "Labor time (minutes)", "0"),
			("labor_hourly_cost", "Labor rate ($ per hour)", "0"),
			("hardware_cost", "Hardware cost ($)", "0"),
			("packaging_cost", "Packaging cost ($)", "0"),
			("sales_tax_percent", "Sales tax (%)", "0"),
			("batch_qty", "Batch quantity", "1"),
			("sale_price", "Sale price per unit ($)", "0"),
			("desired_margin", "Desired margin % (optional)", "40"),
		]

		for row_index, (key, label, default) in enumerate(fields, start=len(text_fields)):
			label_widget = ttk.Label(input_card, text=label)
			label_widget.grid(row=row_index, column=0, sticky="w", padx=(0, 8), pady=3)

			entry = ttk.Entry(input_card, width=30)
			entry.insert(0, default)
			entry.grid(row=row_index, column=1, sticky="ew", pady=3)
			self.entries[key] = entry

		button_row = ttk.Frame(main)
		button_row.pack(fill="x", pady=(0, 8))

		calc_btn = ttk.Button(button_row, text="Calculate", command=self.calculate)
		calc_btn.pack(side="left")

		clear_btn = ttk.Button(button_row, text="Clear Results", command=self.clear_results)
		clear_btn.pack(side="left", padx=(8, 0))

		export_csv_btn = ttk.Button(button_row, text="Export CSV", command=self.export_csv)
		export_csv_btn.pack(side="left", padx=(8, 0))

		export_pdf_btn = ttk.Button(button_row, text="Export PDF", command=self.export_pdf)
		export_pdf_btn.pack(side="left", padx=(8, 0))

		self.theme_btn = ttk.Button(button_row, text="Dark Mode", command=self.toggle_theme)
		self.theme_btn.pack(side="right")

		quick_result_label = ttk.Label(
			main,
			textvariable=self.quick_result_var,
			style="Subtitle.TLabel",
			anchor="w",
		)
		quick_result_label.pack(fill="x", pady=(0, 6))

		results_card = ttk.LabelFrame(main, text="Quote Results", style="Card.TLabelframe")
		results_card.pack(fill="x", expand=False)
		results_card.columnconfigure(1, weight=1)

		result_fields = [
			("Filament Cost", "filament_cost"),
			("Time Cost", "time_cost"),
			("Labor Cost", "labor_cost"),
			("Hardware Cost", "hardware_cost"),
			("Packaging Cost", "packaging_cost"),
			("Total Unit Cost", "unit_cost"),
			("Batch Total Cost", "total_batch_cost"),
			("Sale Price", "sale_price"),
			("Sale Price incl. Tax", "price_incl_tax"),
			("Profit", "profit"),
			("Profit Margin", "margin_percent"),
			("Markup on Cost", "markup_percent"),
			("Suggested Price (Target Margin)", "suggested_price"),
		]

		for row_index, (label, key) in enumerate(result_fields):
			ttk.Label(results_card, text=label, style="ResultLabel.TLabel").grid(
				row=row_index,
				column=0,
				sticky="w",
				pady=2,
			)
			var = tk.StringVar(value="-")
			ttk.Label(results_card, textvariable=var, style="ResultValue.TLabel").grid(
				row=row_index,
				column=1,
				sticky="e",
				pady=2,
			)
			self.output_vars[key] = var

		status_bar = ttk.Label(main, textvariable=self.status_var, style="Footer.TLabel", anchor="w")
		status_bar.pack(fill="x", pady=(6, 2))

	def _add_logo(self, parent):
		# STEP 4E: Render logo in app header (with fallback text).
		# Try rendering brand logo; fall back to placeholder text if loading fails.
		try:
			loaded_logo = tk.PhotoImage(file=LOGO_PATH)
			max_logo_width = 120
			max_logo_height = 80

			logo_width = loaded_logo.width()
			logo_height = loaded_logo.height()
			scale_x = max(1, (logo_width + max_logo_width - 1) // max_logo_width)
			scale_y = max(1, (logo_height + max_logo_height - 1) // max_logo_height)
			scale_factor = max(scale_x, scale_y)
			self.logo_image = loaded_logo.subsample(scale_factor, scale_factor)

			logo_label = ttk.Label(parent, image=self.logo_image)
			logo_label.pack(anchor="w", pady=(0, 4))
		except Exception:
			logo_text = ttk.Label(parent, text="[Night Owl 3D Logo]", font=("Segoe UI", 10, "italic"))
			logo_text.pack(anchor="w", pady=(0, 4))

	def _get_float(self, key, allow_blank=False, default=0.0):
		# STEP 4F: Parse and validate a numeric entry value.
		# Parse numeric Entry values with optional blank/default behavior.
		text = self.entries[key].get().strip()
		if allow_blank and text == "":
			return default
		try:
			return float(text)
		except ValueError as error:
			raise ValueError(f"Invalid number for '{key}'.") from error

	def _read_inputs(self):
		# STEP 4G: Gather all numeric form inputs into a validated dictionary.
		# Read and validate all numeric calculator inputs from the form.
		data = {
			"spool_cost": self._get_float("spool_cost"),
			"spool_weight_grams": self._get_float("spool_weight_grams"),
			"used_grams": self._get_float("used_grams"),
			"print_hours": self._get_float("print_hours"),
			"machine_hourly_cost": self._get_float("machine_hourly_cost"),
			"labor_minutes": self._get_float("labor_minutes"),
			"labor_hourly_cost": self._get_float("labor_hourly_cost"),
			"hardware_cost": self._get_float("hardware_cost"),
			"packaging_cost": self._get_float("packaging_cost"),
			"sales_tax_percent": self._get_float("sales_tax_percent"),
			"batch_qty": self._get_float("batch_qty"),
			"sale_price": self._get_float("sale_price"),
			"desired_margin": self._get_float("desired_margin", allow_blank=True, default=0.0),
		}

		if data["sales_tax_percent"] < 0:
			raise ValueError("Sales tax cannot be negative.")

		return data

	def _read_quote_meta(self):
		# STEP 4H: Gather text metadata used for exports.
		# Read quote/customer text fields used for export metadata.
		quote_name = self.text_entries["quote_name"].get().strip()
		customer_name = self.text_entries["customer_name"].get().strip()

		if not quote_name:
			quote_name = "Night Owl Quote"

		return {
			"quote_name": quote_name,
			"customer_name": customer_name,
		}

	def calculate(self):
		# STEP 4I: Run calculations and update the results panel/state cache.
		# Primary action: compute totals and push formatted values into results panel.
		try:
			quote_meta = self._read_quote_meta()
			data = self._read_inputs()
			results = calculate_totals(data)
			self.output_vars["filament_cost"].set(f"${results['filament_cost']:.2f}")
			self.output_vars["time_cost"].set(f"${results['time_cost']:.2f}")
			self.output_vars["labor_cost"].set(f"${results['labor_cost']:.2f}")
			self.output_vars["hardware_cost"].set(f"${results['hardware_cost']:.2f}")
			self.output_vars["packaging_cost"].set(f"${results['packaging_cost']:.2f}")
			self.output_vars["unit_cost"].set(f"${results['unit_cost']:.2f}")
			self.output_vars["total_batch_cost"].set(f"${results['total_batch_cost']:.2f}")
			self.output_vars["sale_price"].set(f"${results['sale_price']:.2f}")
			self.output_vars["price_incl_tax"].set(f"${results['price_incl_tax']:.2f}")
			self.output_vars["profit"].set(f"${results['profit']:.2f}")
			self.output_vars["margin_percent"].set(f"{results['margin_percent']:.2f}%")
			self.output_vars["markup_percent"].set(f"{results['markup_percent']:.2f}%")

			suggested = recommended_sale_price(results["unit_cost"], data["desired_margin"])
			self.output_vars["suggested_price"].set(f"${suggested:.2f} @ {data['desired_margin']:.2f}%")

			self.last_quote_meta = quote_meta
			self.last_input_data = data
			self.last_results_data = results
			self.last_suggested_price = suggested
			self.quick_result_var.set(
				f"Unit Cost: ${results['unit_cost']:.2f} | Profit: ${results['profit']:.2f} | Margin: {results['margin_percent']:.2f}%"
			)
			self.status_var.set(f"Calculated at {datetime.now().strftime('%I:%M %p')}")
		except ValueError as error:
			self.status_var.set("Calculation failed: check inputs")
			self.quick_result_var.set(f"Input error: {error}")
			messagebox.showerror(APP_TITLE, str(error))
		except Exception as error:
			self.status_var.set("Calculation failed: unexpected error")
			self.quick_result_var.set(f"Unexpected error: {error}")
			messagebox.showerror(APP_TITLE, f"Unexpected error during calculation:\n{error}")

	def clear_results(self):
		# STEP 4J: Clear result outputs and cached export data.
		# Reset only the output panel and cached export state.
		for var in self.output_vars.values():
			var.set("-")
		self.last_quote_meta = None
		self.last_input_data = None
		self.last_results_data = None
		self.last_suggested_price = None
		self.quick_result_var.set("Press Calculate to generate pricing results.")
		self.status_var.set("Results cleared")

	def _quote_rows(self):
		# STEP 5: Build normalized quote rows for CSV/PDF output.
		# Build a tabular data snapshot shared by CSV and PDF exports.
		if self.last_quote_meta is None or self.last_input_data is None or self.last_results_data is None:
			raise ValueError("Please click Calculate before exporting.")

		meta = self.last_quote_meta
		data = self.last_input_data
		results = self.last_results_data
		timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

		return [
			["App", APP_TITLE],
			["Quote Name", meta["quote_name"]],
			["Customer Name", meta["customer_name"] if meta["customer_name"] else "N/A"],
			["Created", timestamp],
			["Logo Path", LOGO_PATH],
			[],
			["INPUTS"],
			["Filament Spool Cost", f"{data['spool_cost']:.2f}"],
			["Spool Weight (g)", f"{data['spool_weight_grams']:.2f}"],
			["Filament Used (g)", f"{data['used_grams']:.2f}"],
			["Print Time (hours)", f"{data['print_hours']:.2f}"],
			["Machine Cost Per Hour", f"{data['machine_hourly_cost']:.2f}"],
			["Labor Time (min)", f"{data['labor_minutes']:.2f}"],
			["Labor Rate Per Hour", f"{data['labor_hourly_cost']:.2f}"],
			["Hardware Cost", f"{data['hardware_cost']:.2f}"],
			["Packaging Cost", f"{data['packaging_cost']:.2f}"],
			["Sales Tax (%)", f"{data['sales_tax_percent']:.2f}"],
			["Batch Quantity", f"{data['batch_qty']:.2f}"],
			["Sale Price", f"{data['sale_price']:.2f}"],
			["Desired Margin (%)", f"{data['desired_margin']:.2f}"],
			[],
			["RESULTS"],
			["Filament Cost", f"{results['filament_cost']:.2f}"],
			["Time Cost", f"{results['time_cost']:.2f}"],
			["Labor Cost", f"{results['labor_cost']:.2f}"],
			["Hardware Cost", f"{results['hardware_cost']:.2f}"],
			["Packaging Cost", f"{results['packaging_cost']:.2f}"],
			["Unit Cost", f"{results['unit_cost']:.2f}"],
			["Batch Total Cost", f"{results['total_batch_cost']:.2f}"],
			["Sale Price", f"{results['sale_price']:.2f}"],
			["Sale Price incl Tax", f"{results['price_incl_tax']:.2f}"],
			["Profit", f"{results['profit']:.2f}"],
			["Profit Margin (%)", f"{results['margin_percent']:.2f}"],
			["Markup (%)", f"{results['markup_percent']:.2f}"],
			["Suggested Price", f"{self.last_suggested_price:.2f}"],
		]

	def export_csv(self):
		# STEP 6: Export quote data to CSV format.
		# Export current quote snapshot as CSV.
		try:
			rows = self._quote_rows()
		except ValueError as error:
			messagebox.showwarning(APP_TITLE, str(error))
			return

		default_name = f"night_owl_3d_quote_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
		file_path = filedialog.asksaveasfilename(
			title="Save Quote CSV",
			defaultextension=".csv",
			initialfile=default_name,
			filetypes=[("CSV Files", "*.csv")],
		)
		if not file_path:
			return

		try:
			with open(file_path, "w", newline="", encoding="utf-8") as csv_file:
				writer = csv.writer(csv_file)
				writer.writerows(rows)
			messagebox.showinfo(APP_TITLE, f"CSV exported successfully:\n{file_path}")
			self.status_var.set(f"CSV exported: {os.path.basename(file_path)}")
		except OSError as error:
			messagebox.showerror(APP_TITLE, f"Could not save CSV file:\n{error}")

	def export_pdf(self):
		# STEP 7: Export quote data to a styled PDF report.
		# Export current quote snapshot as styled PDF report.
		try:
			rows = self._quote_rows()
		except ValueError as error:
			messagebox.showwarning(APP_TITLE, str(error))
			return

		meta = self.last_quote_meta or {"quote_name": "Night Owl Quote", "customer_name": ""}

		default_name = f"night_owl_3d_quote_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
		file_path = filedialog.asksaveasfilename(
			title="Save Quote PDF",
			defaultextension=".pdf",
			initialfile=default_name,
			filetypes=[("PDF Files", "*.pdf")],
		)
		if not file_path:
			return

		try:
			from reportlab.lib.pagesizes import letter
			from reportlab.lib import colors
			from reportlab.pdfgen import canvas
			from reportlab.lib.utils import ImageReader
		except ImportError:
			messagebox.showerror(
				APP_TITLE,
				"PDF export needs the 'reportlab' package.\nInstall with: pip install reportlab",
			)
			return

		try:
			pdf = canvas.Canvas(file_path, pagesize=letter)
			page_width, page_height = letter
			left_margin = 40
			right_margin = page_width - 40
			header_height = 94
			line_height = 15
			table_gap = 8

			customer_display = meta["customer_name"] if meta["customer_name"] else "N/A"

			def draw_header():
				# STEP 7A: Draw branded page header on each PDF page.
				# Branded top header used on every PDF page.
				pdf.setFillColor(colors.HexColor("#0F172A"))
				pdf.rect(0, page_height - header_height, page_width, header_height, stroke=0, fill=1)

				if os.path.exists(LOGO_PATH):
					pdf.drawImage(
						ImageReader(LOGO_PATH),
						left_margin,
						page_height - 80,
						width=90,
						height=50,
						preserveAspectRatio=True,
						mask="auto",
					)
					text_x = 145
				else:
					text_x = left_margin

				pdf.setFillColor(colors.white)
				pdf.setFont("Helvetica-Bold", 16)
				pdf.drawString(text_x, page_height - 42, APP_TITLE)

				pdf.setFont("Helvetica", 9)
				pdf.drawString(text_x, page_height - 58, f"Quote: {meta['quote_name']}")
				pdf.drawString(text_x, page_height - 72, f"Customer: {customer_display}")

				pdf.drawRightString(
					right_margin,
					page_height - 58,
					f"Created: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
				)
				pdf.drawRightString(right_margin, page_height - 72, "Night Owl 3D Quote")

				pdf.setFillColor(colors.black)
				return page_height - header_height - 18

			def draw_section(title, items, start_y):
				# STEP 7B: Draw one section table and handle page overflow.
				# Draw a titled key/value section with auto page-break handling.
				y_pos = start_y
				needed_height = 22 + (len(items) * line_height) + 12
				if y_pos - needed_height < 44:
					pdf.showPage()
					y_pos = draw_header()

				pdf.setFillColor(colors.HexColor("#E2E8F0"))
				pdf.rect(left_margin, y_pos, right_margin - left_margin, 18, stroke=0, fill=1)
				pdf.setFillColor(colors.HexColor("#0F172A"))
				pdf.setFont("Helvetica-Bold", 10)
				pdf.drawString(left_margin + 8, y_pos + 5, title)

				y_pos -= 14
				pdf.setFillColor(colors.black)
				pdf.setFont("Helvetica", 10)
				for label, value in items:
					y_pos -= line_height
					pdf.drawString(left_margin + 6, y_pos, label)
					pdf.drawRightString(right_margin - 6, y_pos, value)

				return y_pos - table_gap

			input_items = [
				("Filament Spool Cost", f"${self.last_input_data['spool_cost']:.2f}"),
				("Spool Weight (g)", f"{self.last_input_data['spool_weight_grams']:.2f}"),
				("Filament Used (g)", f"{self.last_input_data['used_grams']:.2f}"),
				("Print Time (hours)", f"{self.last_input_data['print_hours']:.2f}"),
				("Machine Cost Per Hour", f"${self.last_input_data['machine_hourly_cost']:.2f}"),
				("Labor Time (min)", f"{self.last_input_data['labor_minutes']:.2f}"),
				("Labor Rate Per Hour", f"${self.last_input_data['labor_hourly_cost']:.2f}"),
				("Hardware Cost", f"${self.last_input_data['hardware_cost']:.2f}"),
				("Packaging Cost", f"${self.last_input_data['packaging_cost']:.2f}"),
				("Sales Tax (%)", f"{self.last_input_data['sales_tax_percent']:.2f}%"),
				("Batch Quantity", f"{self.last_input_data['batch_qty']:.2f}"),
				("Sale Price", f"${self.last_input_data['sale_price']:.2f}"),
				("Desired Margin", f"{self.last_input_data['desired_margin']:.2f}%"),
			]

			result_items = [
				("Filament Cost", f"${self.last_results_data['filament_cost']:.2f}"),
				("Time Cost", f"${self.last_results_data['time_cost']:.2f}"),
				("Labor Cost", f"${self.last_results_data['labor_cost']:.2f}"),
				("Hardware Cost", f"${self.last_results_data['hardware_cost']:.2f}"),
				("Packaging Cost", f"${self.last_results_data['packaging_cost']:.2f}"),
				("Total Unit Cost", f"${self.last_results_data['unit_cost']:.2f}"),
				("Batch Total Cost", f"${self.last_results_data['total_batch_cost']:.2f}"),
				("Sale Price", f"${self.last_results_data['sale_price']:.2f}"),
				("Sale Price incl. Tax", f"${self.last_results_data['price_incl_tax']:.2f}"),
				("Profit", f"${self.last_results_data['profit']:.2f}"),
				("Profit Margin", f"{self.last_results_data['margin_percent']:.2f}%"),
				("Markup on Cost", f"{self.last_results_data['markup_percent']:.2f}%"),
				("Suggested Price", f"${self.last_suggested_price:.2f}"),
			]

			y = draw_header()
			y = draw_section("INPUTS", input_items, y)
			y = draw_section("RESULTS", result_items, y)

			if y < 64:
				pdf.showPage()
				y = draw_header()

			pdf.setFont("Helvetica-Oblique", 8)
			pdf.setFillColor(colors.HexColor("#475569"))
			pdf.drawString(left_margin, 28, "Generated by Night Owl 3D Calculator")
			pdf.drawRightString(right_margin, 28, f"{os.path.basename(file_path)}")

			pdf.save()
			messagebox.showinfo(APP_TITLE, f"PDF exported successfully:\n{file_path}")
			self.status_var.set(f"PDF exported: {os.path.basename(file_path)}")
		except OSError as error:
			messagebox.showerror(APP_TITLE, f"Could not save PDF file:\n{error}")


# STEP 8: App entry point.
# App entry point.
def main():
	root = tk.Tk()
	app = NightOwl3DCalculatorApp(root)
	root.mainloop()


if __name__ == "__main__":
	main()
