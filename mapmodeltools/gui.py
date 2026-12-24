"""Standalone zero-dependency Tkinter GUI for MapModelTools (OBJ / BLEND / MAP / BSP universal converter)."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Optional

from .cli import find_blender_executable
from .compiler import find_ericw_tools
from .converter import ConvertOptions, convert_file
from .textures import auto_detect_gamedir
from .validator import validate_map_file


class MapModelToolsApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MapModelTools — Kingpin / Quake 2 Converter")
        self.geometry("820x740")
        self.minsize(740, 640)

        self._log_q: queue.Queue[str] = queue.Queue()
        self._busy = False

        # Auto-detect local tools on startup
        det_blender = find_blender_executable()
        det_tools = find_ericw_tools()
        det_tools_dir = str(det_tools["qbsp"].parent) if det_tools.get("qbsp") else ""

        # --- Variables ---
        self.in_path = tk.StringVar()
        self.out_path = tk.StringVar()
        self.out_format = tk.StringVar(value=".map")
        self.gamedir = tk.StringVar()
        self.blender_path = tk.StringVar(value=str(det_blender) if det_blender else "")
        self.tools_dir = tk.StringVar(value=det_tools_dir)

        self.game = tk.StringVar(value="kingpin")
        self.map_format = tk.StringVar(value="valve220")
        self.bsp_format = tk.StringVar(value="ibsp")
        self.compile_quality = tk.StringVar(value="fast")
        self.brush_mode = tk.StringVar(value="auto")
        self.scale = tk.StringVar(value="")  # Blank = auto-pick smart scale for direction
        self.grid_snap = tk.StringVar(value="0")
        self.shell_thickness = tk.StringVar(value="8")
        self.phong_angle = tk.StringVar(value="65")

        self.sky = tk.StringVar(value="sr")
        self.minlight = tk.StringVar(value="")
        self.minlight_color = tk.StringVar(value="")

        self.copy_textures = tk.BooleanVar(value=False)
        self.wrap_skybox = tk.BooleanVar(value=False)
        self.add_spawn = tk.BooleanVar(value=False)
        self.structural = tk.BooleanVar(value=False)
        self.skip_nodraw = tk.BooleanVar(value=True)
        self.skip_sky = tk.BooleanVar(value=False)
        self.skip_clip = tk.BooleanVar(value=True)
        self.skip_trigger = tk.BooleanVar(value=True)
        self.keep_z_up = tk.BooleanVar(value=False)

        self._build_ui()
        self.after(100, self._poll_logs)

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}
        main = ttk.Frame(self, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        # --- Section 1: Input & Output ---
        io_frame = ttk.LabelFrame(main, text="Files & target format", padding=8)
        io_frame.pack(fill=tk.X, pady=(0, 8))
        io_frame.columnconfigure(1, weight=1)

        ttk.Label(io_frame, text="Input file:").grid(row=0, column=0, sticky=tk.W, **pad)
        ttk.Entry(io_frame, textvariable=self.in_path).grid(row=0, column=1, sticky=tk.EW, **pad)
        ttk.Button(io_frame, text="Browse...", command=self._browse_input).grid(row=0, column=2, **pad)

        ttk.Label(io_frame, text="Output format:").grid(row=1, column=0, sticky=tk.W, **pad)
        fmt_row = ttk.Frame(io_frame)
        fmt_row.grid(row=1, column=1, columnspan=2, sticky=tk.W, padx=8, pady=4)
        for ext, lbl in ((".map", "MAP (.map)"), (".bsp", "BSP (.bsp)"), (".obj", "OBJ (.obj)"), (".blend", "Blender (.blend)")):
            ttk.Radiobutton(
                fmt_row,
                text=lbl,
                value=ext,
                variable=self.out_format,
                command=self._sync_output_ext,
            ).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(io_frame, text="Output file:").grid(row=2, column=0, sticky=tk.W, **pad)
        ttk.Entry(io_frame, textvariable=self.out_path).grid(row=2, column=1, sticky=tk.EW, **pad)
        ttk.Button(io_frame, text="Save as...", command=self._browse_output).grid(row=2, column=2, **pad)

        ttk.Label(io_frame, text="Game / textures folder:").grid(row=3, column=0, sticky=tk.W, **pad)
        ttk.Entry(io_frame, textvariable=self.gamedir).grid(row=3, column=1, sticky=tk.EW, **pad)
        ttk.Button(io_frame, text="Folder...", command=self._browse_gamedir).grid(row=3, column=2, **pad)

        # --- Section 2: Conversion Settings ---
        cfg_frame = ttk.LabelFrame(main, text="Engine, format & geometry options", padding=8)
        cfg_frame.pack(fill=tk.X, pady=(0, 8))
        for c in (1, 3, 5):
            cfg_frame.columnconfigure(c, weight=1)

        ttk.Label(cfg_frame, text="Target engine:").grid(row=0, column=0, sticky=tk.W, **pad)
        ttk.Combobox(cfg_frame, textvariable=self.game, values=("kingpin", "quake2"), state="readonly", width=14).grid(row=0, column=1, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Map format:").grid(row=0, column=2, sticky=tk.W, **pad)
        ttk.Combobox(cfg_frame, textvariable=self.map_format, values=("valve220", "standard"), state="readonly", width=14).grid(row=0, column=3, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Brush mode:").grid(row=0, column=4, sticky=tk.W, **pad)
        ttk.Combobox(cfg_frame, textvariable=self.brush_mode, values=("auto", "convex", "decompose", "thicken", "terrain", "hull"), state="readonly", width=14).grid(row=0, column=5, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="BSP format:").grid(row=1, column=0, sticky=tk.W, **pad)
        ttk.Combobox(cfg_frame, textvariable=self.bsp_format, values=("ibsp", "qbsp"), state="readonly", width=14).grid(row=1, column=1, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="BSP compile:").grid(row=1, column=2, sticky=tk.W, **pad)
        ttk.Combobox(cfg_frame, textvariable=self.compile_quality, values=("fast", "extra4", "qbsp_only"), state="readonly", width=14).grid(row=1, column=3, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Scale (blank=auto):").grid(row=1, column=4, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.scale, width=10).grid(row=1, column=5, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Grid snap (u):").grid(row=2, column=0, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.grid_snap, width=10).grid(row=2, column=1, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Shell thickness (u):").grid(row=2, column=2, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.shell_thickness, width=10).grid(row=2, column=3, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="Phong angle:").grid(row=2, column=4, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.phong_angle, width=10).grid(row=2, column=5, sticky=tk.EW, **pad)

        # Worldspawn lighting overrides
        ttk.Label(cfg_frame, text="Sky:").grid(row=3, column=0, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.sky, width=12).grid(row=3, column=1, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="_minlight:").grid(row=3, column=2, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.minlight, width=12).grid(row=3, column=3, sticky=tk.EW, **pad)

        ttk.Label(cfg_frame, text="_minlight_color:").grid(row=3, column=4, sticky=tk.W, **pad)
        ttk.Entry(cfg_frame, textvariable=self.minlight_color, width=14).grid(row=3, column=5, sticky=tk.EW, **pad)

        # Flags row
        chk_frame = ttk.Frame(cfg_frame)
        chk_frame.grid(row=4, column=0, columnspan=6, sticky=tk.W, padx=6, pady=(6, 2))
        for var, txt in (
            (self.copy_textures, "Copy / pack textures"),
            (self.wrap_skybox, "Wrap skybox"),
            (self.add_spawn, "Add default spawn"),
            (self.structural, "Structural brushes"),
            (self.skip_nodraw, "Skip nodraw"),
            (self.skip_sky, "Skip sky"),
            (self.skip_clip, "Skip clip"),
            (self.keep_z_up, "Keep Z-up (OBJ)"),
        ):
            ttk.Checkbutton(chk_frame, text=txt, variable=var).pack(side=tk.LEFT, padx=(0, 8))

        # --- Section 3: External Tools (auto-detected) ---
        tool_frame = ttk.LabelFrame(main, text="Optional external tools (for .blend and .bsp compile)", padding=8)
        tool_frame.pack(fill=tk.X, pady=(0, 8))
        tool_frame.columnconfigure(1, weight=1)

        ttk.Label(tool_frame, text="Blender executable:").grid(row=0, column=0, sticky=tk.W, **pad)
        ttk.Entry(tool_frame, textvariable=self.blender_path).grid(row=0, column=1, sticky=tk.EW, **pad)
        ttk.Button(tool_frame, text="Browse...", command=self._browse_blender).grid(row=0, column=2, **pad)

        ttk.Label(tool_frame, text="ericw-tools folder:").grid(row=1, column=0, sticky=tk.W, **pad)
        ttk.Entry(tool_frame, textvariable=self.tools_dir).grid(row=1, column=1, sticky=tk.EW, **pad)
        ttk.Button(tool_frame, text="Folder...", command=self._browse_tools).grid(row=1, column=2, **pad)

        # --- Action Row ---
        act_row = ttk.Frame(main)
        act_row.pack(fill=tk.X, pady=(0, 8))
        self.convert_btn = ttk.Button(act_row, text="Convert", command=self._start_convert)
        self.convert_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.validate_btn = ttk.Button(act_row, text="Validate .map", command=self._run_validate_map)
        self.validate_btn.pack(side=tk.LEFT, padx=(0, 10))
        self.status_lbl = ttk.Label(act_row, text="Ready — supports OBJ, BLEND, MAP, and BSP in any direction.")
        self.status_lbl.pack(side=tk.LEFT)

        # --- Log Output ---
        log_frame = ttk.LabelFrame(main, text="Log", padding=6)
        log_frame.pack(fill=tk.BOTH, expand=True)
        self.log_box = scrolledtext.ScrolledText(log_frame, height=12, state=tk.DISABLED, font=("Consolas", 9))
        self.log_box.pack(fill=tk.BOTH, expand=True)

    def _browse_input(self) -> None:
        fp = filedialog.askopenfilename(
            title="Select input file",
            filetypes=[
                ("All supported", "*.obj *.blend *.map *.bsp *.stl *.glb *.gltf"),
                ("Quake / Kingpin Map", "*.map"),
                ("Compiled BSP", "*.bsp"),
                ("Blender Scene", "*.blend"),
                ("Wavefront OBJ", "*.obj"),
                ("Other meshes", "*.stl *.glb *.gltf"),
            ],
        )
        if not fp:
            return
        self.in_path.set(fp)
        p = Path(fp)
        if not self.gamedir.get().strip():
            auto_gd = auto_detect_gamedir(p)
            if auto_gd:
                self.gamedir.set(str(auto_gd))
        # Pick sensible default output extension differing from input
        if p.suffix.lower() == self.out_format.get().lower():
            fallback = ".map" if p.suffix.lower() != ".map" else ".obj"
            self.out_format.set(fallback)
        self._sync_output_ext()

    def _sync_output_ext(self) -> None:
        in_raw = self.in_path.get().strip()
        if not in_raw:
            return
        ext = self.out_format.get()
        cur_out = self.out_path.get().strip()
        base = Path(cur_out) if cur_out else Path(in_raw)
        if base.resolve() == Path(in_raw).resolve() and base.suffix.lower() == ext.lower():
            target = base.with_name(f"{base.stem}_converted{ext}")
        else:
            target = base.with_suffix(ext)
        self.out_path.set(str(target))

    def _browse_output(self) -> None:
        ext = self.out_format.get()
        fp = filedialog.asksaveasfilename(
            title="Save output file",
            defaultextension=ext,
            filetypes=[
                ("Quake / Kingpin Map", "*.map"),
                ("Compiled BSP", "*.bsp"),
                ("Wavefront OBJ", "*.obj"),
                ("Blender Scene", "*.blend"),
            ],
        )
        if fp:
            self.out_path.set(fp)
            suf = Path(fp).suffix.lower()
            if suf in (".map", ".bsp", ".obj", ".blend"):
                self.out_format.set(suf)

    def _browse_gamedir(self) -> None:
        d = filedialog.askdirectory(title="Select Kingpin / Quake 2 game, main/, or textures/ folder")
        if d:
            self.gamedir.set(d)

    def _browse_blender(self) -> None:
        fp = filedialog.askopenfilename(title="Select Blender executable")
        if fp:
            self.blender_path.set(fp)

    def _browse_tools(self) -> None:
        d = filedialog.askdirectory(title="Select ericw-tools folder (qbsp / vis / light)")
        if d:
            self.tools_dir.set(d)

    def _append_log(self, msg: str) -> None:
        self._log_q.put(msg)

    def _poll_logs(self) -> None:
        while True:
            try:
                line = self._log_q.get_nowait()
            except queue.Empty:
                break
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, line + "\n")
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)
        self.after(100, self._poll_logs)

    def _start_convert(self) -> None:
        if self._busy:
            return
        src = self.in_path.get().strip()
        dst = self.out_path.get().strip()
        if not src or not dst:
            messagebox.showwarning("Missing path", "Choose both an input file and an output file.")
            return

        def _float_or_none(s: str) -> Optional[float]:
            s = s.strip()
            return float(s) if s else None

        try:
            opts = ConvertOptions(
                game=self.game.get(),
                map_format=self.map_format.get(),
                bsp_format=self.bsp_format.get(),
                compile_quality=self.compile_quality.get(),
                brush_mode=self.brush_mode.get(),
                scale=_float_or_none(self.scale.get()),
                grid_snap=float(self.grid_snap.get() or "0"),
                shell_thickness=float(self.shell_thickness.get() or "8"),
                phong_angle=float(self.phong_angle.get() or "65"),
                gamedir=Path(self.gamedir.get().strip()) if self.gamedir.get().strip() else None,
                copy_textures=self.copy_textures.get(),
                sky=self.sky.get().strip() or "sr",
                minlight=self.minlight.get().strip(),
                minlight_color=self.minlight_color.get().strip(),
                wrap_skybox=self.wrap_skybox.get(),
                add_default_spawn=self.add_spawn.get(),
                structural=self.structural.get(),
                skip_nodraw=self.skip_nodraw.get(),
                skip_sky=self.skip_sky.get(),
                skip_clip=self.skip_clip.get(),
                skip_trigger=self.skip_trigger.get(),
                keep_z_up=self.keep_z_up.get(),
                blender_exe=Path(self.blender_path.get().strip()) if self.blender_path.get().strip() else None,
                ericw_tools_dir=Path(self.tools_dir.get().strip()) if self.tools_dir.get().strip() else None,
            )
        except ValueError as exc:
            messagebox.showerror("Invalid setting", f"Check your numeric inputs: {exc}")
            return

        self._busy = True
        self.convert_btn.configure(state=tk.DISABLED)
        self.status_lbl.configure(text="Converting...")
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state=tk.DISABLED)
        self._append_log(f"=== {Path(src).name} -> {Path(dst).name} ===")

        def _worker() -> None:
            try:
                res = convert_file(Path(src), Path(dst), opts, log_cb=self._append_log)
                for w in res.warnings:
                    self._append_log(f"[WARN] {w}")
                self._append_log(("[DONE] " if res.ok else "[FAILED] ") + res.summary)
                self.after(0, lambda: self._finish(res.ok, res.summary))
            except Exception as exc:
                self._append_log(f"[ERROR] {exc}")
                self.after(0, lambda: self._finish(False, str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def _run_validate_map(self) -> None:
        src = self.in_path.get().strip()
        if not src or not Path(src).is_file():
            messagebox.showwarning("Missing file", "Select a .map file as input first.")
            return
        p = Path(src)
        if p.suffix.lower() != ".map":
            messagebox.showwarning("Not a .map file", "Pre-flight validation runs on .map files.")
            return
        rep = validate_map_file(p, game=self.game.get())
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.insert(tk.END, f"=== Validate {p.name} ({self.game.get()}) ===\n{rep.summary()}\n")
        for iss in rep.issues:
            tag = f" [{iss.object_name}]" if iss.object_name else ""
            self.log_box.insert(tk.END, f"  [{iss.severity}] {iss.code}{tag}: {iss.message}\n")
        self.log_box.see(tk.END)
        self.log_box.configure(state=tk.DISABLED)
        self.status_lbl.configure(text=rep.summary())

    def _finish(self, ok: bool, summary: str) -> None:
        self._busy = False
        self.convert_btn.configure(state=tk.NORMAL)
        self.status_lbl.configure(text=("Done: " if ok else "Failed: ") + summary[:90])
        if ok:
            messagebox.showinfo("Conversion complete", summary)
        else:
            messagebox.showerror("Conversion failed", summary)


def launch_gui() -> int:
    app = MapModelToolsApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch_gui())
