from __future__ import annotations

import math
import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from core.task_hub import TaskHub


class HolographicDashboard:
    def __init__(
        self,
        task_hub: TaskHub,
        *,
        on_pause: Callable[[int | None], None] | None = None,
        on_resume: Callable[[], None] | None = None,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        self.task_hub = task_hub
        self.on_pause = on_pause
        self.on_resume = on_resume
        self.on_stop = on_stop
        self._thread: threading.Thread | None = None
        self._root: tk.Tk | None = None
        self._show_requested = threading.Event()
        self._tick = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="FridayDashboard", daemon=True)
        self._thread.start()

    def request_show(self) -> None:
        self._show_requested.set()

    def _run(self) -> None:
        root = tk.Tk()
        self._root = root
        root.title("FRIDAY Command Center")
        root.geometry("1180x720")
        root.minsize(1040, 640)
        root.configure(bg="#030b12")

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Root.TFrame", background="#030b12")
        style.configure("Panel.TFrame", background="#071722", relief="flat")
        style.configure("Title.TLabel", background="#030b12", foreground="#a8fbff", font=("Segoe UI", 22, "bold"))
        style.configure("Sub.TLabel", background="#030b12", foreground="#63879a", font=("Segoe UI", 9))
        style.configure("PanelTitle.TLabel", background="#071722", foreground="#56d9f0", font=("Segoe UI", 9, "bold"))
        style.configure("PanelText.TLabel", background="#071722", foreground="#dffcff", font=("Segoe UI", 10))
        style.configure("Metric.TLabel", background="#071722", foreground="#ecfeff", font=("Segoe UI", 18, "bold"))
        style.configure("MetricName.TLabel", background="#071722", foreground="#6aaec0", font=("Segoe UI", 8, "bold"))
        style.configure("Neon.TButton", background="#08293a", foreground="#e7fdff", borderwidth=1, focusthickness=0, font=("Segoe UI", 9, "bold"))
        style.map("Neon.TButton", background=[("active", "#0e5f78")])

        shell = ttk.Frame(root, style="Root.TFrame", padding=16)
        shell.pack(fill="both", expand=True)

        header = ttk.Frame(shell, style="Root.TFrame")
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="FRIDAY", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="LIVE ASSISTANT COCKPIT", style="Sub.TLabel").pack(side="left", padx=(12, 0), pady=(10, 0))
        self.state_label = ttk.Label(header, text="ONLINE", style="Title.TLabel", foreground="#40ffb0")
        self.state_label.pack(side="right")

        grid = ttk.Frame(shell, style="Root.TFrame")
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=0)
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(2, weight=0)
        grid.rowconfigure(0, weight=1)

        left = ttk.Frame(grid, style="Panel.TFrame", padding=12)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        left.configure(width=270)
        left.grid_propagate(False)

        ttk.Label(left, text="SYSTEMS", style="PanelTitle.TLabel").pack(anchor="w")
        self.metric_labels: dict[str, ttk.Label] = {}
        metrics = ttk.Frame(left, style="Panel.TFrame")
        metrics.pack(fill="x", pady=(10, 12))
        for index, name in enumerate(("Running", "Done", "Failed", "Uptime")):
            cell = ttk.Frame(metrics, style="Panel.TFrame", padding=(0, 8))
            cell.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 12), pady=(0, 6))
            value = ttk.Label(cell, text="0", style="Metric.TLabel")
            value.pack(anchor="w")
            ttk.Label(cell, text=name.upper(), style="MetricName.TLabel").pack(anchor="w")
            self.metric_labels[name] = value

        ttk.Label(left, text="RECENT WORK", style="PanelTitle.TLabel").pack(anchor="w", pady=(6, 0))
        self.activity_list = tk.Listbox(
            left,
            height=18,
            bg="#04101a",
            fg="#dffcff",
            selectbackground="#0f6378",
            selectforeground="#ffffff",
            highlightthickness=1,
            highlightbackground="#123848",
            bd=0,
            font=("Consolas", 9),
        )
        self.activity_list.pack(fill="both", expand=True, pady=(8, 12))

        ttk.Label(left, text="CONTROL", style="PanelTitle.TLabel").pack(anchor="w")
        controls = ttk.Frame(left, style="Panel.TFrame")
        controls.pack(fill="x", pady=(8, 0))
        ttk.Button(controls, text="Pause", style="Neon.TButton", command=lambda: self._safe_call_pause(None)).pack(fill="x", pady=(0, 7))
        ttk.Button(controls, text="Sleep 10m", style="Neon.TButton", command=lambda: self._safe_call_pause(10)).pack(fill="x", pady=(0, 7))
        ttk.Button(controls, text="Resume", style="Neon.TButton", command=self._safe_call_resume).pack(fill="x", pady=(0, 7))
        ttk.Button(controls, text="Stop FRIDAY", style="Neon.TButton", command=self._safe_call_stop).pack(fill="x")

        center = ttk.Frame(grid, style="Root.TFrame")
        center.grid(row=0, column=1, sticky="nsew")
        center.rowconfigure(0, weight=3)
        center.rowconfigure(1, weight=2)
        center.columnconfigure(0, weight=1)

        visual_panel = ttk.Frame(center, style="Panel.TFrame", padding=14)
        visual_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 12))
        ttk.Label(visual_panel, text="LIVE CORE", style="PanelTitle.TLabel").pack(anchor="w")
        self.core_canvas = tk.Canvas(
            visual_panel,
            bg="#02070d",
            highlightthickness=1,
            highlightbackground="#123848",
            bd=0,
        )
        self.core_canvas.pack(fill="both", expand=True, pady=(10, 0))

        transcript_panel = ttk.Frame(center, style="Panel.TFrame", padding=14)
        transcript_panel.grid(row=1, column=0, sticky="nsew")
        transcript_panel.columnconfigure(0, weight=1)
        ttk.Label(transcript_panel, text="CONVERSATION STREAM", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w")
        self.user_label = ttk.Label(transcript_panel, text="Boss: ...", style="PanelText.TLabel", wraplength=520)
        self.user_label.grid(row=1, column=0, sticky="ew", pady=(10, 6))
        self.reply_label = ttk.Label(transcript_panel, text="FRIDAY: ...", style="PanelText.TLabel", wraplength=520)
        self.reply_label.grid(row=2, column=0, sticky="ew")

        right = ttk.Frame(grid, style="Panel.TFrame", padding=12)
        right.grid(row=0, column=2, sticky="nse", padx=(12, 0))
        right.configure(width=320)
        right.grid_propagate(False)

        ttk.Label(right, text="CURRENT OPERATION", style="PanelTitle.TLabel").pack(anchor="w")
        self.focus_label = ttk.Label(right, text="Standing by", style="PanelText.TLabel", wraplength=280)
        self.focus_label.pack(anchor="w", pady=(10, 8))
        self.detail_label = ttk.Label(right, text="Waiting for the boss.", style="PanelText.TLabel", wraplength=280)
        self.detail_label.pack(anchor="w", pady=(0, 18))

        ttk.Label(right, text="WHAT COMES NEXT", style="PanelTitle.TLabel").pack(anchor="w")
        self.next_text = tk.Text(
            right,
            height=8,
            bg="#04101a",
            fg="#dffcff",
            bd=0,
            highlightthickness=1,
            highlightbackground="#123848",
            font=("Segoe UI", 9),
        )
        self.next_text.pack(fill="x", pady=(8, 16))
        self.next_text.configure(state="disabled")

        ttk.Label(right, text="LIVE FEED", style="PanelTitle.TLabel").pack(anchor="w")
        self.feed_list = tk.Listbox(
            right,
            bg="#04101a",
            fg="#dffcff",
            selectbackground="#0f6378",
            selectforeground="#ffffff",
            highlightthickness=1,
            highlightbackground="#123848",
            bd=0,
            font=("Consolas", 9),
        )
        self.feed_list.pack(fill="both", expand=True, pady=(8, 0))

        self._refresh()
        root.mainloop()

    def _refresh(self) -> None:
        root = self._root
        if root is None:
            return
        if self._show_requested.is_set():
            self._show_requested.clear()
            root.deiconify()
            root.lift()
            root.focus_force()

        snapshot = self.task_hub.snapshot()
        state = str(snapshot["system_state"]).upper()
        self.state_label.configure(text=state, foreground=self._state_color(state))
        self.metric_labels["Running"].configure(text=str(snapshot["active_count"]))
        self.metric_labels["Done"].configure(text=str(snapshot["completed_count"]))
        self.metric_labels["Failed"].configure(text=str(snapshot["failed_count"]))
        self.metric_labels["Uptime"].configure(text=self._format_uptime(int(snapshot["uptime_seconds"])))

        self.focus_label.configure(text=str(snapshot.get("focus_title") or "Standing by"))
        self.detail_label.configure(text=str(snapshot.get("focus_detail") or snapshot["state_detail"]))
        self.user_label.configure(text=f"Boss: {snapshot.get('last_user_text') or '...'}")
        self.reply_label.configure(text=f"FRIDAY: {snapshot.get('last_assistant_text') or '...'}")

        self.next_text.configure(state="normal")
        self.next_text.delete("1.0", tk.END)
        for step in snapshot["next_steps"]:
            self.next_text.insert(tk.END, f"- {step}\n")
        self.next_text.configure(state="disabled")

        self.activity_list.delete(0, tk.END)
        for record in snapshot["records"][:26]:
            marker = self._status_marker(str(record["status"]))
            risk = "!" if record["risk"] == "high" else " "
            self.activity_list.insert(tk.END, f"{marker}{risk} {record['intent'][:18]:<18} {record['title'][:34]}")

        self.feed_list.delete(0, tk.END)
        for record in snapshot.get("feed", [])[:28]:
            prefix = self._feed_prefix(str(record["role"]))
            self.feed_list.insert(tk.END, f"{prefix} {record['text'][:62]}")

        self._draw_core(snapshot)
        root.after(420, self._refresh)

    def _draw_core(self, snapshot: dict[str, object]) -> None:
        canvas = self.core_canvas
        width = max(canvas.winfo_width(), 360)
        height = max(canvas.winfo_height(), 260)
        canvas.delete("all")
        cx, cy = width // 2, height // 2
        self._tick += 1
        active = int(snapshot.get("active_count", 0) or 0)
        state = str(snapshot.get("system_state", "online")).upper()
        pulse = 1 + 0.05 * math.sin(self._tick / 6)
        color = self._state_color(state)

        for i, radius in enumerate((52, 84, 116, 150)):
            offset = (self._tick * (i + 1) * 3) % 360
            extent = 230 - i * 30
            r = int(radius * pulse)
            canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#0c3548", width=1)
            canvas.create_arc(
                cx - r,
                cy - r,
                cx + r,
                cy + r,
                start=offset,
                extent=extent,
                outline=color,
                width=2,
                style=tk.ARC,
            )
        canvas.create_oval(cx - 42, cy - 42, cx + 42, cy + 42, fill="#062739", outline=color, width=2)
        canvas.create_text(cx, cy - 8, text=state, fill="#e9feff", font=("Segoe UI", 12, "bold"))
        canvas.create_text(cx, cy + 14, text=f"{active} RUNNING", fill="#7cecff", font=("Segoe UI", 9, "bold"))
        focus = str(snapshot.get("focus_title") or "Standing by")
        canvas.create_text(cx, height - 38, text=focus[:52], fill="#dffcff", font=("Segoe UI", 11, "bold"))
        canvas.create_text(cx, height - 18, text="live work visualization", fill="#54798b", font=("Segoe UI", 8))

    def _safe_call_pause(self, minutes: int | None) -> None:
        if self.on_pause:
            self.on_pause(minutes)

    def _safe_call_resume(self) -> None:
        if self.on_resume:
            self.on_resume()

    def _safe_call_stop(self) -> None:
        if self.on_stop:
            self.on_stop()

    def _state_color(self, state: str) -> str:
        if state in {"ONLINE", "LISTENING"}:
            return "#40ffb0"
        if state in {"PAUSED", "SLEEPING"}:
            return "#ffd166"
        if state == "STOPPING":
            return "#ff6b6b"
        return "#8ff9ff"

    def _status_marker(self, status: str) -> str:
        return {
            "running": ">>",
            "ok": "OK",
            "error": "ER",
            "paused": "PA",
            "ignored": "--",
        }.get(status, "..")

    def _feed_prefix(self, role: str) -> str:
        return {
            "boss": "YOU",
            "friday": "FRI",
            "action": "ACT",
            "file": "FIL",
            "app": "APP",
            "system": "SYS",
        }.get(role, role[:3].upper())

    def _format_uptime(self, seconds: int) -> str:
        minutes, sec = divmod(max(0, seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}h {minutes}m"
        if minutes:
            return f"{minutes}m {sec}s"
        return f"{sec}s"
