from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from ..models import AppSettings, FileResult
from ..parsing import parse_aspect_ratio, parse_percent
from ..preview import render_multi_preview
from ..processing import process_multi_images
from ..multi_imaging import MultiRatioMode, StackAxis


class MultiTab:
    """
    Multi tab:
    - settings + selected files list (boxed) on left
    - big preview + status on right
    - debounced preview only for typing fields
    """

    def __init__(self, *, app, notebook: ttk.Notebook) -> None:
        self.app = app
        self.frame = ttk.Frame(notebook, padding=0)
        notebook.add(self.frame, text="Multi (One Canvas)")

        self._multi_selected_files: list[Path] = []
        self._output_name_in_memory: str = "output_bordered"

        self._preview_job: Optional[str] = None
        self._preview_thread: Optional[threading.Thread] = None
        self._preview_photo: Optional[ImageTk.PhotoImage] = None

        self.scale_mode_var = tk.StringVar(value="none")  # non-persistent
        self.stack_axis_var = tk.StringVar(value="y")
        self.stack_offset_var = tk.StringVar(value="0")

        # Always update UI when scale mode changes (more reliable than Radiobutton command alone)
        self.scale_mode_var.trace_add("write", lambda *_: self._update_axis_controls_visibility())

        self._build_ui(self.frame)

    def _build_ui(self, parent: ttk.Frame) -> None:
        container = ttk.Frame(parent)
        container.grid(row=0, column=0, sticky="nsew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)

        # LEFT
        controls = ttk.LabelFrame(container, text="Multi Settings", padding=10)
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        container.rowconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(controls, text="Aspect ratio").grid(row=row, column=0, sticky="w")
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

        ttk.Label(controls, text="Spacing % (center-to-center, of stack axis)").grid(row=row, column=0, sticky="w", pady=(12, 0))
        row += 1
        self.spacing_var = tk.StringVar(value="0")
        e = ttk.Entry(controls, textvariable=self.spacing_var, width=20)
        e.grid(row=row, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda _ev: self.refresh_preview_debounced())
        row += 1

        ttk.Label(controls, text="Stack offset % (along stack axis; can be negative)").grid(row=row, column=0, sticky="w", pady=(12, 0))
        row += 1
        e = ttk.Entry(controls, textvariable=self.stack_offset_var, width=20)
        e.grid(row=row, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda _ev: self.refresh_preview_debounced())
        row += 1

        ttk.Label(controls, text="Output filename (no extension)").grid(row=row, column=0, sticky="w", pady=(10, 0))
        row += 1
        self.output_name_var = tk.StringVar(value=self._output_name_in_memory)
        ttk.Entry(controls, textvariable=self.output_name_var, width=28).grid(row=row, column=0, sticky="w")
        row += 1

        # Shared colors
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

        # Scale mode (multi only, non-persistent)
        ttk.Label(controls, text="Image scaling (multi)").grid(row=row, column=0, sticky="w", pady=(12, 0))
        row += 1

        scale_box = ttk.Frame(controls)
        scale_box.grid(row=row, column=0, sticky="w")
        row += 1

        ttk.Radiobutton(
            scale_box,
            text="No scaling (preserve native pixels)",
            value="none",
            variable=self.scale_mode_var,
            command=self.refresh_preview_immediate,
        ).grid(row=0, column=0, sticky="w")

        ttk.Radiobutton(
            scale_box,
            text="Scale to match occupancy (scale down only)",
            value="down_to_match_occupancy",
            variable=self.scale_mode_var,
            command=self.refresh_preview_immediate,
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Stacking axis controls (only for scale-down mode)
        self.axis_section = ttk.LabelFrame(controls, text="Stacking axis (when scaling is on)", padding=8)
        self.axis_section.grid(row=row, column=0, sticky="we", pady=(10, 0))
        row += 1

        axis_box = ttk.Frame(self.axis_section)
        axis_box.grid(row=0, column=0, sticky="w")

        ttk.Radiobutton(
            axis_box,
            text="Stack vertically",
            value="y",
            variable=self.stack_axis_var,
            command=self.refresh_preview_immediate,
        ).grid(row=0, column=0, sticky="w")

        ttk.Radiobutton(
            axis_box,
            text="Stack horizontally",
            value="x",
            variable=self.stack_axis_var,
            command=self.refresh_preview_immediate,
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Selected files section (boxed)
        files_section = ttk.LabelFrame(controls, text="Selected files (order matters)", padding=8)
        files_section.grid(row=row, column=0, sticky="nsew", pady=(14, 0))
        row += 1
        files_section.columnconfigure(0, weight=1)
        files_section.rowconfigure(0, weight=1)

        self.files_list = tk.Listbox(files_section, height=5)
        self.files_list.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(files_section, orient="vertical", command=self.files_list.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.files_list.configure(yscrollcommand=scrollbar.set)

        btnrow = ttk.Frame(files_section)
        btnrow.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(btnrow, text="Add JPGs...", command=self._add_files).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btnrow, text="Clear List", command=self._clear_files).grid(row=0, column=1)

        reorder = ttk.Frame(files_section)
        reorder.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(reorder, text="Move Up", command=self._move_up).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(reorder, text="Move Down", command=self._move_down).grid(row=0, column=1)

        self.process_btn = ttk.Button(controls, text="Process Multi", command=self._start_processing)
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

        ttk.Label(right, text="Multi errors / status").grid(row=2, column=0, sticky="w")
        self.status_text = tk.Text(right, height=8, wrap="word")
        self.status_text.grid(row=3, column=0, sticky="nsew", pady=(6, 0))

        self.refresh_shared_swatches()
        self._update_axis_controls_visibility()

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
            suffix=self.app.multi_settings.suffix,
            jpeg_quality=self.app.multi_settings.jpeg_quality,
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
        if len(self._multi_selected_files) < 1:
            self._set_preview(None, error_text="No files selected.")
            return

        try:
            settings = self.build_settings()
        except Exception as e:
            self._set_preview(None, error_text=f"Invalid settings: {e}")
            return

        try:
            spacing = parse_percent(self.spacing_var.get(), name="Spacing", allow_over_100=True)
        except Exception as e:
            self._set_preview(None, error_text=f"Invalid spacing: {e}")
            return
        
        try:
            stack_offset = float(self.stack_offset_var.get())
        except Exception:
            messagebox.showerror("Invalid settings", "Stack offset must be a number.")
            return

        paths = list(self._multi_selected_files)

        def worker() -> None:
            try:
                ratio_mode = self._current_ratio_mode()
                stack_axis_override = self._current_stack_axis_override()

                img = render_multi_preview(
                    paths,
                    settings=settings,
                    spacing_percent=spacing,
                    ratio_mode=ratio_mode,
                    stack_axis_override=stack_axis_override,
                    stack_offset_percent=stack_offset,
                    max_src_px=self.app.PREVIEW_MAX_SRC_PX,
                    max_out_px=self.app.PREVIEW_MAX_OUT_PX,
                )
                self.app.work_q.put(("preview.multi.ok", img))
            except Exception as e:
                self.app.work_q.put(("preview.multi.err", str(e)))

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
    
    def _update_axis_controls_visibility(self) -> None:
        show = self.scale_mode_var.get() == "down_to_match_occupancy"
        if getattr(self, "axis_section", None) is None:
            return

        if show:
            self.axis_section.grid()
        else:
            self.axis_section.grid_remove()

    # -------------------------
    # Files
    # -------------------------
    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select JPG/JPEG files (multi)",
            filetypes=[("JPEG Images", "*.jpg *.jpeg *.JPG *.JPEG")],
        )
        if not paths:
            return
        for p in paths:
            path = Path(p)
            if path not in self._multi_selected_files:
                self._multi_selected_files.append(path)
                self.files_list.insert(tk.END, str(path))

        self.refresh_preview_immediate()

    def _clear_files(self) -> None:
        self._multi_selected_files.clear()
        self.files_list.delete(0, tk.END)
        self.refresh_preview_immediate()

    def _move_up(self) -> None:
        sel = self.files_list.curselection()
        if not sel:
            return
        i = int(sel[0])
        if i <= 0:
            return

        self._multi_selected_files[i - 1], self._multi_selected_files[i] = (
            self._multi_selected_files[i],
            self._multi_selected_files[i - 1],
        )

        txt = self.files_list.get(i)
        self.files_list.delete(i)
        self.files_list.insert(i - 1, txt)
        self.files_list.selection_set(i - 1)

        self.refresh_preview_immediate()

    def _move_down(self) -> None:
        sel = self.files_list.curselection()
        if not sel:
            return
        i = int(sel[0])
        if i >= len(self._multi_selected_files) - 1:
            return

        self._multi_selected_files[i + 1], self._multi_selected_files[i] = (
            self._multi_selected_files[i],
            self._multi_selected_files[i + 1],
        )

        txt = self.files_list.get(i)
        self.files_list.delete(i)
        self.files_list.insert(i + 1, txt)
        self.files_list.selection_set(i + 1)

        self.refresh_preview_immediate()

    def _pick_destination(self) -> None:
        d = filedialog.askdirectory(title="Choose destination folder", mustexist=False)
        if d:
            self.app.dest_var.set(d)

    # -------------------------
    # Processing
    # -------------------------
    def _start_processing(self) -> None:
        if len(self._multi_selected_files) < 2:
            messagebox.showinfo("WhiteSpace", "Please add at least two JPG/JPEG files for multi mode.")
            return

        try:
            single = self.app.single_tab.build_settings()
            multi = self.build_settings()
        except Exception as e:
            messagebox.showerror("Invalid settings", str(e))
            return

        try:
            spacing = parse_percent(self.spacing_var.get(), name="Spacing", allow_over_100=True)
        except Exception as e:
            messagebox.showerror("Invalid settings", str(e))
            return
        
        try:
            stack_offset = float(self.stack_offset_var.get())
        except Exception:
            messagebox.showerror("Invalid settings", "Stack offset must be a number.")
            return

        out_name = self.output_name_var.get().strip()
        if not out_name:
            messagebox.showerror("Invalid settings", "Output filename is required.")
            return
        self._output_name_in_memory = out_name

        # persist (both profiles)
        self.app.single_settings = single
        self.app.multi_settings = multi
        try:
            self.app.save_all_settings()
        except Exception:
            pass

        out_path = multi.destination_dir / f"{out_name}{multi.suffix}.jpg"

        self.process_btn.configure(state="disabled")
        self.progress_var.set("Starting...")
        self._append_status("")

        files = list(self._multi_selected_files)

        def worker() -> None:
            ratio_mode = self._current_ratio_mode()
            stack_axis_override = self._current_stack_axis_override()

            result = process_multi_images(
                files=files,
                settings=multi,
                spacing_percent=spacing,
                output_path=out_path,
                ratio_mode=ratio_mode,
                stack_axis_override=stack_axis_override,
                stack_offset_percent=stack_offset,
            )
            self.app.work_q.put(("process.multi.done", result))

        threading.Thread(target=worker, daemon=True).start()

    def _append_status(self, text: str) -> None:
        self.status_text.insert(tk.END, text + "\n")
        self.status_text.see(tk.END)

    # -------------------------
    # Queue handling
    # -------------------------
    def handle_queue_event(self, kind: str, payload: object) -> None:
        if kind == "preview.multi.ok":
            self._set_preview(payload)
            return
        if kind == "preview.multi.err":
            self._set_preview(None, error_text=str(payload))
            return
        if kind == "process.multi.done":
            self._on_done(payload)  # type: ignore[arg-type]
            return

    def _on_done(self, result: FileResult) -> None:
        self.process_btn.configure(state="normal")
        if getattr(result, "ok", False):
            self.progress_var.set("Done.")
            out = getattr(result, "output", None)
            if out:
                self._append_status(f"Saved: {out}")
            else:
                self._append_status("Done.")
        else:
            self.progress_var.set("Failed. See whitespace.log in destination.")
            err = getattr(result, "error", "Unknown error")
            self._append_status(f"Failed: {err}")
            messagebox.showwarning(
                "WhiteSpace",
                f"Multi-image failed.\nSee whitespace.log in:\n{self.app.dest_var.get()}",
            )

    # -------------------------
    # Ratio and Axis Controls
    # -------------------------
    def _current_ratio_mode(self) -> MultiRatioMode:
        return "match_ratio" if self.scale_mode_var.get() == "down_to_match_occupancy" else "true_ratio"

    def _current_stack_axis_override(self) -> Optional[StackAxis]:
        if self._current_ratio_mode() != "match_ratio":
            return None
        v = self.stack_axis_var.get()
        return "x" if v == "x" else "y"
