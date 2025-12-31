from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from ..models import AppSettings, ProcessingReport
from ..parsing import parse_aspect_ratio, parse_percent
from ..preview import render_single_preview
from ..processing import process_images


class SingleTab:
    """
    Single/Batch tab:
    - settings on left (including selected files box)
    - big preview on right
    - debounced preview only for typing fields
    """

    def __init__(self, *, app, notebook: ttk.Notebook) -> None:
        self.app = app
        self.frame = ttk.Frame(notebook, padding=0)
        notebook.add(self.frame, text="Single / Batch")

        self._selected_files: list[Path] = []
        self._preview_index: int = 0

        self._preview_job: Optional[str] = None
        self._preview_thread: Optional[threading.Thread] = None
        self._preview_photo: Optional[ImageTk.PhotoImage] = None

        self._build_ui(self.frame)

    # -------------------------
    # UI build
    # -------------------------
    def _build_ui(self, parent: ttk.Frame) -> None:
        container = ttk.Frame(parent)
        container.grid(row=0, column=0, sticky="nsew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)

        # LEFT
        controls = ttk.LabelFrame(container, text="Single Settings", padding=10)
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        container.rowconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(controls, text="Aspect ratio (e.g. 4x5, 1080x1350)").grid(row=row, column=0, sticky="w")
        row += 1
        self.aspect_var = tk.StringVar()
        e = ttk.Entry(controls, textvariable=self.aspect_var, width=20)
        e.grid(row=row, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda _ev: self.refresh_preview_debounced())
        row += 1

        ttk.Label(controls, text="Occupancy % (can be > 100)").grid(row=row, column=0, sticky="w", pady=(10, 0))
        row += 1
        self.occupancy_var = tk.StringVar()
        e = ttk.Entry(controls, textvariable=self.occupancy_var, width=20)
        e.grid(row=row, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda _ev: self.refresh_preview_debounced())
        row += 1

        ttk.Label(controls, text="Border width % (of total width)").grid(row=row, column=0, sticky="w", pady=(10, 0))
        row += 1
        self.border_var = tk.StringVar()
        e = ttk.Entry(controls, textvariable=self.border_var, width=20)
        e.grid(row=row, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda _ev: self.refresh_preview_debounced())
        row += 1

        # Shared colors (buttons call app)
        colors_frame = ttk.Frame(controls)
        colors_frame.grid(row=row, column=0, sticky="w", pady=(12, 0))
        row += 1

        ttk.Button(colors_frame, text="Pick Border Color", command=self.app.pick_border_color).grid(row=0, column=0, sticky="w")
        self.border_color_swatch = ttk.Label(colors_frame, text="      ")
        self.border_color_swatch.grid(row=0, column=1, padx=(8, 0))

        ttk.Button(colors_frame, text="Pick Background Color", command=self.app.pick_bg_color).grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.bg_color_swatch = ttk.Label(colors_frame, text="      ")
        self.bg_color_swatch.grid(row=1, column=1, padx=(8, 0), pady=(6, 0))

        # Destination (shared)
        ttk.Label(controls, text="Destination folder").grid(row=row, column=0, sticky="w", pady=(12, 0))
        row += 1
        dest_row = ttk.Frame(controls)
        dest_row.grid(row=row, column=0, sticky="we")
        row += 1
        ttk.Entry(dest_row, textvariable=self.app.dest_var, width=38).grid(row=0, column=0, sticky="we")
        ttk.Button(dest_row, text="Browse...", command=self._pick_destination).grid(row=0, column=1, padx=(8, 0))
        dest_row.columnconfigure(0, weight=1)

        # Selected files section (boxed)
        files_section = ttk.LabelFrame(controls, text="Selected files (click to preview)", padding=8)
        files_section.grid(row=row, column=0, sticky="nsew", pady=(14, 0))
        row += 1
        files_section.columnconfigure(0, weight=1)
        files_section.rowconfigure(0, weight=1)

        self.files_list = tk.Listbox(files_section, height=10)
        self.files_list.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(files_section, orient="vertical", command=self.files_list.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.files_list.configure(yscrollcommand=scrollbar.set)

        self.files_list.bind("<<ListboxSelect>>", self._on_select_file)
        self.files_list.bind("<Up>", self._on_select_file)
        self.files_list.bind("<Down>", self._on_select_file)

        btnrow = ttk.Frame(files_section)
        btnrow.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(btnrow, text="Add JPGs...", command=self._add_files).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btnrow, text="Clear List", command=self._clear_files).grid(row=0, column=1)

        # Process
        self.process_btn = ttk.Button(controls, text="Process Batch", command=self._start_processing)
        self.process_btn.grid(row=row, column=0, sticky="we", pady=(14, 0))
        row += 1

        self.progress_var = tk.StringVar(value="")
        ttk.Label(controls, textvariable=self.progress_var).grid(row=row, column=0, sticky="w", pady=(10, 0))
        row += 1

        # RIGHT
        right = ttk.Frame(container)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=6)
        right.rowconfigure(3, weight=1)

        ttk.Label(right, text="Live preview").grid(row=0, column=0, sticky="w")
        self.preview_label = ttk.Label(right, text="No preview.", anchor="center")
        self.preview_label.grid(row=1, column=0, sticky="nsew", pady=(6, 10))

        ttk.Label(right, text="Errors / status").grid(row=2, column=0, sticky="w")
        self.status_text = tk.Text(right, height=8, wrap="word")
        self.status_text.grid(row=3, column=0, sticky="nsew", pady=(6, 0))

        self.refresh_shared_swatches()

    # -------------------------
    # Settings / persistence
    # -------------------------
    def apply_settings(self, settings: AppSettings) -> None:
        self.aspect_var.set(settings.aspect_ratio_text)
        self.occupancy_var.set(str(settings.occupancy_percent))
        self.border_var.set(str(settings.border_percent))
        self.refresh_shared_swatches()

    def build_settings(self) -> AppSettings:
        aspect = self.aspect_var.get().strip()
        parse_aspect_ratio(aspect)

        occupancy = parse_percent(self.occupancy_var.get(), name="Occupancy", allow_over_100=True)
        border_pct = parse_percent(self.border_var.get(), name="Border width", allow_over_100=True)

        dest = Path(self.app.dest_var.get()).expanduser()
        if not str(dest).strip():
            raise ValueError("Destination folder is required.")

        return AppSettings(
            aspect_ratio_text=aspect,
            occupancy_percent=occupancy,
            border_percent=border_pct,
            border_color=self.app.get_shared_border_rgb(),
            background_color=self.app.get_shared_bg_rgb(),
            destination_dir=dest,
            suffix=self.app.single_settings.suffix,
            jpeg_quality=self.app.single_settings.jpeg_quality,
        )

    def refresh_shared_swatches(self) -> None:
        self.border_color_swatch.configure(background=self.app.border_color_hex.get())
        self.bg_color_swatch.configure(background=self.app.bg_color_hex.get())

    # -------------------------
    # Preview
    # -------------------------
    def refresh_preview_debounced(self) -> None:
        if self._preview_job is not None:
            try:
                self.app.after_cancel(self._preview_job)
            except Exception:
                pass
        self._preview_job = self.app.after(self.app.PREVIEW_DEBOUNCE_MS, self.refresh_preview_immediate)

    def refresh_preview_immediate(self) -> None:
        if not self._selected_files:
            self._set_preview(None, error_text="No files selected.")
            return

        if self._preview_index >= len(self._selected_files):
            self._preview_index = max(0, len(self._selected_files) - 1)

        path = self._selected_files[self._preview_index]
        try:
            settings = self.build_settings()
        except Exception as e:
            self._set_preview(None, error_text=f"Invalid settings: {e}")
            return

        def worker() -> None:
            try:
                img = render_single_preview(
                    path,
                    settings=settings,
                    max_src_px=self.app.PREVIEW_MAX_SRC_PX,
                    max_out_px=self.app.PREVIEW_MAX_OUT_PX,
                )
                self.app.work_q.put(("preview.single.ok", img))
            except Exception as e:
                self.app.work_q.put(("preview.single.err", str(e)))

        self._preview_thread = threading.Thread(target=worker, daemon=True)
        self._preview_thread.start()

    def _set_preview(self, pil_img, *, error_text: str = "") -> None:
        if pil_img is None:
            self.preview_label.configure(image="", text=error_text or "No preview.")
            self._preview_photo = None
            return
        photo = ImageTk.PhotoImage(pil_img)
        self.preview_label.configure(image=photo, text="")
        self._preview_photo = photo

    # -------------------------
    # Files
    # -------------------------
    def _on_select_file(self, _event: object) -> None:
        sel = self.files_list.curselection()
        if not sel:
            return
        self._preview_index = int(sel[0])
        self.refresh_preview_immediate()

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select JPG/JPEG files",
            filetypes=[("JPEG Images", "*.jpg *.jpeg *.JPG *.JPEG")],
        )
        if not paths:
            return

        for p in paths:
            path = Path(p)
            if path not in self._selected_files:
                self._selected_files.append(path)
                self.files_list.insert(tk.END, str(path))

        if self._selected_files and not self.files_list.curselection():
            self.files_list.selection_set(0)
            self._preview_index = 0

        self.refresh_preview_immediate()

    def _clear_files(self) -> None:
        self._selected_files.clear()
        self.files_list.delete(0, tk.END)
        self._preview_index = 0
        self.refresh_preview_immediate()

    def _pick_destination(self) -> None:
        d = filedialog.askdirectory(title="Choose destination folder", mustexist=False)
        if d:
            self.app.dest_var.set(d)

    # -------------------------
    # Processing
    # -------------------------
    def _start_processing(self) -> None:
        if not self._selected_files:
            messagebox.showinfo("WhiteSpace", "Please add at least one JPG/JPEG file.")
            return

        try:
            single = self.build_settings()
            multi = self.app.multi_tab.build_settings()
        except Exception as e:
            messagebox.showerror("Invalid settings", str(e))
            return

        # persist (both profiles)
        self.app.single_settings = single
        self.app.multi_settings = multi
        try:
            self.app.save_all_settings()
        except Exception:
            pass

        self.process_btn.configure(state="disabled")
        self.progress_var.set("Starting...")
        self._append_status("")

        files = list(self._selected_files)

        def worker() -> None:
            def on_progress(done: int, total: int, filename: Path) -> None:
                self.app.work_q.put(("process.single.progress", (done, total, filename)))

            report = process_images(files=files, settings=single, on_progress=on_progress)
            self.app.work_q.put(("process.single.done", report))

        threading.Thread(target=worker, daemon=True).start()

    def _append_status(self, text: str) -> None:
        self.status_text.insert(tk.END, text + "\n")
        self.status_text.see(tk.END)

    # -------------------------
    # Queue handling
    # -------------------------
    def handle_queue_event(self, kind: str, payload: object) -> None:
        if kind == "preview.single.ok":
            self._set_preview(payload)
            return
        if kind == "preview.single.err":
            self._set_preview(None, error_text=str(payload))
            return

        if kind == "process.single.progress":
            done, total, filename = payload  # type: ignore[misc]
            self.progress_var.set(f"{done} of {total} processed")
            # remove processed file (existing behavior)
            self._remove_processed(Path(filename))
            # immediate preview refresh since list changed
            self.refresh_preview_immediate()
            return

        if kind == "process.single.done":
            self._on_done(payload)  # type: ignore[arg-type]
            return

    def _remove_processed(self, filename: Path) -> None:
        try:
            idx = self._selected_files.index(filename)
        except ValueError:
            return

        self._selected_files.pop(idx)
        self.files_list.delete(idx)

        if self._selected_files:
            self._preview_index = min(self._preview_index, len(self._selected_files) - 1)
            try:
                self.files_list.selection_clear(0, tk.END)
                self.files_list.selection_set(self._preview_index)
            except Exception:
                pass
        else:
            self._preview_index = 0

    def _on_done(self, report: ProcessingReport) -> None:
        self.process_btn.configure(state="normal")
        if report.failed == 0:
            self.progress_var.set(f"Done. {report.succeeded}/{report.total} succeeded.")
            self._append_status(f"Done. {report.succeeded}/{report.total} succeeded.")
        else:
            self.progress_var.set(
                f"Done. {report.succeeded} succeeded, {report.failed} failed. See whitespace.log in destination."
            )
            self._append_status("Some files failed:")
            for r in report.results:
                if not r.ok:
                    self._append_status(f"  - {r.source.name}: {r.error}")
            messagebox.showwarning(
                "WhiteSpace",
                f"Some files failed.\nSee whitespace.log in:\n{self.app.dest_var.get()}",
            )