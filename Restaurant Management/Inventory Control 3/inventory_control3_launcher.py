import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.error
import urllib.request
import webbrowser

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None


APP_DIR = os.path.dirname(os.path.abspath(__file__))
APP_FILE = os.path.join(APP_DIR, 'app.py')
APP_URL = 'http://127.0.0.1:5003/'
STARTUP_TIMEOUT_SECONDS = 90
CHECK_INTERVAL_SECONDS = 0.5
LOG_FILE = os.path.join(APP_DIR, 'data', 'launcher.log')
ICON_FILE = os.path.join(APP_DIR, 'inventory_control3_icon.ico')
ICON_PREVIEW_FILE = os.path.join(APP_DIR, 'inventory_control3_icon_preview.png')


def _server_python_executable():
    current_executable = sys.executable
    executable_dir = os.path.dirname(current_executable)
    python_executable = os.path.join(executable_dir, 'python.exe')
    if os.path.exists(python_executable):
        return python_executable
    return current_executable


def _server_is_ready():
    try:
        with urllib.request.urlopen(APP_URL, timeout=2) as response:
            return response.status < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _start_server():
    if not os.path.exists(APP_FILE):
        raise FileNotFoundError(f'Could not find app.py at {APP_FILE}')

    if _server_is_ready():
        return None, None, True

    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    log_handle = open(LOG_FILE, 'a', encoding='utf-8')
    log_handle.write(f'\n[{time.strftime("%Y-%m-%d %H:%M:%S")}] Starting Inventory Control 3\n')
    log_handle.flush()

    process = subprocess.Popen(
        [_server_python_executable(), APP_FILE],
        cwd=APP_DIR,
        stdout=log_handle,
        stderr=log_handle,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    return process, log_handle, False


class SplashScreen:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('Inventory Control 3')
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.root.configure(bg='#0f172a')
        self.root.resizable(False, False)
        try:
            self.root.attributes('-alpha', 0.0)
        except tk.TclError:
            pass
        if os.path.exists(ICON_FILE):
            try:
                self.root.iconbitmap(ICON_FILE)
            except tk.TclError:
                pass

        width = 560
        height = 390
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        left = int((screen_width - width) / 2)
        top = int((screen_height - height) / 2)
        self.root.geometry(f'{width}x{height}+{left}+{top}')

        outer = tk.Frame(self.root, bg='#0f172a', bd=0, highlightthickness=0)
        outer.pack(fill='both', expand=True)

        glow = tk.Frame(outer, bg='#0b1220', bd=0, highlightthickness=0)
        glow.place(relx=0.5, rely=0.5, anchor='center', width=478, height=296, y=10)

        card = tk.Frame(
            outer,
            bg='#111827',
            bd=0,
            highlightbackground='#334155',
            highlightthickness=1,
            padx=34,
            pady=30,
        )
        card.place(relx=0.5, rely=0.5, anchor='center', width=470, height=288)

        accent = tk.Frame(card, bg='#1d4ed8', height=4, bd=0, highlightthickness=0)
        accent.place(x=0, y=0, relwidth=1)

        badge = tk.Label(
            card,
            text='Launching Inventory Control 3',
            font=('Segoe UI', 10, 'bold'),
            fg='#93c5fd',
            bg='#111827',
        )
        badge.pack(anchor='center')

        self.logo_image = self._load_logo_image()
        if self.logo_image is not None:
            logo = tk.Label(card, image=self.logo_image, bg='#111827', bd=0)
            logo.pack(pady=(16, 10))

        title = tk.Label(
            card,
            text='Inventory Control 3',
            font=('Segoe UI Semibold', 24),
            fg='#f8fafc',
            bg='#111827',
        )
        title.pack(anchor='center', pady=(0, 4))

        brand = tk.Label(
            card,
            text='Restaurant Operations Dashboard',
            font=('Segoe UI', 10, 'bold'),
            fg='#60a5fa',
            bg='#111827',
        )
        brand.pack(anchor='center', pady=(0, 8))

        subtitle = tk.Label(
            card,
            text='Preparing inventory data, local services, and your browser session.',
            font=('Segoe UI', 11),
            fg='#94a3b8',
            bg='#111827',
        )
        subtitle.pack(anchor='center', pady=(0, 22))

        self.phase_var = tk.StringVar(value='Step 1 of 4  •  Server check')
        phase = tk.Label(
            card,
            textvariable=self.phase_var,
            font=('Segoe UI', 9, 'bold'),
            fg='#93c5fd',
            bg='#111827',
        )
        phase.pack(anchor='center', pady=(0, 8))

        self.status_var = tk.StringVar(value='Starting server...')
        status = tk.Label(
            card,
            textvariable=self.status_var,
            font=('Segoe UI', 10),
            fg='#cbd5e1',
            bg='#111827',
        )
        status.pack(anchor='center')

        steps_frame = tk.Frame(card, bg='#111827')
        steps_frame.pack(fill='x', pady=(22, 0))

        self.step_labels = []
        for step_name in ('Check', 'Start', 'Warm up', 'Open'):
            step_label = tk.Label(
                steps_frame,
                text=step_name,
                font=('Segoe UI', 9, 'bold'),
                fg='#475569',
                bg='#0f172a',
                padx=10,
                pady=6,
                width=9,
            )
            step_label.pack(side='left', expand=True, fill='x', padx=4)
            self.step_labels.append(step_label)

        footer = tk.Label(
            card,
            text='Secure local launch sequence',
            font=('Segoe UI', 8, 'bold'),
            fg='#64748b',
            bg='#111827',
        )
        footer.pack(anchor='center', pady=(14, 0))

        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure(
            'Launcher.Horizontal.TProgressbar',
            troughcolor='#1e293b',
            background='#22c55e',
            bordercolor='#1e293b',
            lightcolor='#22c55e',
            darkcolor='#22c55e',
            thickness=12,
        )

        self.progress_var = tk.DoubleVar(value=8)
        self.progress = ttk.Progressbar(
            outer,
            style='Launcher.Horizontal.TProgressbar',
            orient='horizontal',
            mode='determinate',
            maximum=100,
            variable=self.progress_var,
        )
        self.progress.pack(side='bottom', fill='x')
        self._apply_stage_ui(1)
        self._fade_in()

    def _load_logo_image(self):
        if Image is not None and ImageTk is not None and os.path.exists(ICON_FILE):
            try:
                image = Image.open(ICON_FILE)
                image.thumbnail((96, 96), Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(image)
            except Exception:
                pass

        if not os.path.exists(ICON_PREVIEW_FILE):
            return None

        try:
            image = tk.PhotoImage(file=ICON_PREVIEW_FILE)
        except tk.TclError:
            return None

        scale = max(1, (max(image.width(), image.height()) + 95) // 96)
        if scale > 1:
            image = image.subsample(scale, scale)
        return image

    def set_status(self, message):
        self.root.after(0, self.status_var.set, message)

    def set_progress(self, value):
        bounded_value = max(0, min(100, float(value)))
        self.root.after(0, self.progress_var.set, bounded_value)

    def _apply_stage_ui(self, step_index):
        step_titles = (
            'Step 1 of 4  •  Server check',
            'Step 2 of 4  •  Server start',
            'Step 3 of 4  •  App warm up',
            'Step 4 of 4  •  Opening dashboard',
        )
        active_index = max(1, min(4, int(step_index))) - 1
        self.phase_var.set(step_titles[active_index])

        for index, label in enumerate(self.step_labels):
            if index < active_index:
                label.configure(bg='#14532d', fg='#dcfce7')
            elif index == active_index:
                label.configure(bg='#1d4ed8', fg='#eff6ff')
            else:
                label.configure(bg='#0f172a', fg='#475569')

    def _fade_in(self, alpha=0.0):
        try:
            self.root.attributes('-alpha', alpha)
        except tk.TclError:
            return

        if alpha < 1.0:
            next_alpha = min(1.0, alpha + 0.12)
            self.root.after(22, self._fade_in, next_alpha)

    def _fade_out(self, alpha=1.0):
        try:
            self.root.attributes('-alpha', alpha)
        except tk.TclError:
            self.root.destroy()
            return

        if alpha > 0.0:
            next_alpha = max(0.0, alpha - 0.14)
            self.root.after(20, self._fade_out, next_alpha)
        else:
            self.root.destroy()

    def set_stage(self, message, progress_value, step_index):
        self.set_status(message)
        self.set_progress(progress_value)
        self.root.after(0, self._apply_stage_ui, step_index)

    def finish(self):
        self.root.after(420, self._fade_out)

    def fail(self, message):
        def _show_error():
            self.root.withdraw()
            messagebox.showerror(
                'Inventory Control 3',
                f'{message}\n\nStartup log: {LOG_FILE}',
            )
            self.root.destroy()

        self.root.after(0, _show_error)

    def run(self):
        self.root.mainloop()


def _startup_worker(splash):
    process = None
    log_handle = None
    try:
        splash.set_stage('Checking whether Inventory Control 3 is already available.', 12, 1)
        process, log_handle, already_running = _start_server()

        if already_running:
            splash.set_stage('Existing session detected. Opening your dashboard now.', 100, 4)
            webbrowser.open(APP_URL, new=1)
            splash.finish()
            return

        splash.set_stage('Launching the local server process.', 30, 2)
        time.sleep(0.35)
        splash.set_stage('Warming up Inventory Control 3 and confirming readiness.', 42, 3)
        startup_begin = time.time()
        deadline = time.time() + STARTUP_TIMEOUT_SECONDS

        while time.time() < deadline:
            if process is not None and process.poll() is not None:
                raise RuntimeError('The server stopped before it finished starting.')

            if _server_is_ready():
                splash.set_stage('Startup complete. Opening Inventory Control 3 in your browser.', 100, 4)
                webbrowser.open(APP_URL, new=1)
                splash.finish()
                return

            elapsed = time.time() - startup_begin
            progress_value = 42 + min(48, (elapsed / STARTUP_TIMEOUT_SECONDS) * 48)
            splash.set_progress(progress_value)
            time.sleep(CHECK_INTERVAL_SECONDS)

        raise TimeoutError('Timed out waiting for the web app to start on http://127.0.0.1:5003/.')
    except Exception as exc:
        splash.fail(str(exc))
    finally:
        if log_handle is not None:
            log_handle.close()


def main():
    splash = SplashScreen()
    worker = threading.Thread(target=_startup_worker, args=(splash,), daemon=True)
    worker.start()
    splash.run()


if __name__ == '__main__':
    main()