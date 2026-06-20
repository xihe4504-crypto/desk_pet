"""A small original Clawd-inspired desktop pet built with Tkinter."""

from __future__ import annotations

import math
import textwrap
import threading
import tkinter as tk
from dataclasses import dataclass
from tkinter import simpledialog

from clawd_theme import THEME
from voice_client import listen_streaming, preload_model


STATE_NAMES = tuple(THEME["states"].keys())
ANIMATION_MS = 16


@dataclass
class Point:
    x: float
    y: float


class ClawdPet:
    def __init__(self) -> None:
        self.theme = THEME
        self.size = int(self.theme["window"]["defaultSize"])
        self.transparent_color = self.theme["window"]["transparentColor"]
        self.root = tk.Tk()
        self.root.title(self.theme["name"])
        self.root.geometry(f"{self.size}x{self.size}+120+120")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        self.transparent_enabled = self._try_enable_transparency()
        background = self.transparent_color if self.transparent_enabled else self.theme["window"]["fallbackBackground"]
        self.canvas = tk.Canvas(
            self.root,
            width=self.size,
            height=self.size,
            bg=background,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self.state = "idle"
        self.tick = 0
        self.mouse = Point(self.size / 2, self.size / 2)
        self.drag_anchor: tuple[int, int] | None = None
        self.window_anchor: tuple[int, int] | None = None
        self.chat_message: str | None = None
        self.chat_pages: list[str] = []
        self.chat_page_index = 0
        self.chat_next_bounds: tuple[float, float, float, float] | None = None
        self.chat_request_id = 0
        self.voice_stop_event: threading.Event | None = None
        self.menu = self._build_menu()

        self._bind_events()
        preload_model()
        self.root.after(ANIMATION_MS, self._animate)

    def _try_enable_transparency(self) -> bool:
        try:
            self.root.attributes("-transparentcolor", self.transparent_color)
            return True
        except tk.TclError:
            return False

    def _build_menu(self) -> tk.Menu:
        menu = tk.Menu(self.root, tearoff=False)
        for state in STATE_NAMES:
            label = self.theme["states"][state]["label"]
            menu.add_command(label=label, command=lambda s=state: self.set_state(s))
        menu.add_separator()
        menu.add_command(label="Ask AI...", command=self._ask_ai)
        menu.add_command(label="Voice Chat", command=self._voice_chat)
        menu.add_command(label="Clear chat", command=self._clear_chat)
        menu.add_separator()
        menu.add_command(label="Reset position", command=self.reset_position)
        menu.add_command(label="Exit", command=self.root.destroy)
        return menu

    def _bind_events(self) -> None:
        self.root.bind("<Escape>", lambda _event: self.root.destroy())
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._end_drag)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Button-3>", self._show_menu)
        self.canvas.bind("<Motion>", self._track_mouse)
        self.canvas.bind("<Configure>", self._resize)

    def run(self) -> None:
        self.render()
        self.root.mainloop()

    def set_state(self, state: str) -> None:
        if state not in STATE_NAMES:
            raise ValueError(f"Unknown state: {state}")
        self.state = state
        self.tick = 0
        self.render()

    def reset_position(self) -> None:
        self.root.geometry(f"{self.size}x{self.size}+120+120")

    def _start_drag(self, event: tk.Event) -> None:
        if self._hit_chat_next(event.x, event.y):
            self._show_next_chat_page()
            self.drag_anchor = None
            self.window_anchor = None
            return
        self.drag_anchor = (event.x_root, event.y_root)
        self.window_anchor = (self.root.winfo_x(), self.root.winfo_y())

    def _drag(self, event: tk.Event) -> None:
        if not self.drag_anchor or not self.window_anchor:
            return
        dx = event.x_root - self.drag_anchor[0]
        dy = event.y_root - self.drag_anchor[1]
        self.root.geometry(f"+{self.window_anchor[0] + dx}+{self.window_anchor[1] + dy}")

    def _end_drag(self, _event: tk.Event) -> None:
        self.drag_anchor = None
        self.window_anchor = None

    def _on_double_click(self, event: tk.Event) -> None:
        if self._hit_chat_next(event.x, event.y):
            self._show_next_chat_page()
            return
        self._clear_chat()

    def _show_menu(self, event: tk.Event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _track_mouse(self, event: tk.Event) -> None:
        self.mouse = Point(event.x, event.y)

    def _resize(self, event: tk.Event) -> None:
        self.size = min(max(event.width, 160), max(event.height, 160))
        self.render()

    def _animate(self) -> None:
        self.tick += 1
        self.render()
        self.root.after(ANIMATION_MS, self._animate)

    def render(self) -> None:
        self.canvas.delete("all")
        self._draw_pet()
        self._draw_chat_bubble()

    def _ask_ai(self) -> None:
        prompt = simpledialog.askstring("Ask Clawd", "What would you like to ask?", parent=self.root)
        if not prompt or not prompt.strip():
            return

        self.chat_request_id += 1
        request_id = self.chat_request_id
        self.chat_pages = ["我想一下..."]
        self.chat_page_index = 0
        self.chat_message = self.chat_pages[0]
        self.set_state("thinking")

        thread = threading.Thread(
            target=self._run_ai_request,
            args=(request_id, prompt.strip()),
            daemon=True,
        )
        thread.start()

    def _voice_chat(self) -> None:
        self.chat_request_id += 1
        request_id = self.chat_request_id
        self.chat_message = "..."
        self.chat_pages = []
        self.chat_page_index = 0
        self.root.bind("<Return>", self._voice_stop)
        self.root.focus_force()
        self.render()

        self.voice_stop_event = threading.Event()
        def _on_partial(partial_text: str) -> None:
            self.root.after(0, self._show_partial, request_id, partial_text)

        thread = threading.Thread(
            target=self._run_voice_request,
            args=(request_id, self.voice_stop_event, _on_partial),
            daemon=True,
        )
        thread.start()

    def _show_partial(self, request_id: int, text: str) -> None:
        """Update bubble with real-time transcription, truncated to fit."""
        if request_id != self.chat_request_id:
            return
        display = text if len(text) <= 15 else "…" + text[-14:]
        self.chat_message = display
        self.chat_pages = []
        self.chat_page_index = 0
        self.render()

    def _voice_stop(self, _event: tk.Event) -> None:
        if self.voice_stop_event:
            self.voice_stop_event.set()
            self.chat_message = "识别中..."
            self.render()

    def _run_voice_request(self, request_id: int, stop_event: threading.Event, on_partial) -> None:
        try:
            text = listen_streaming(stop_event, on_partial, timeout=30)
        except Exception as exc:
            self.root.after(0, self._finish_voice_done, request_id, f"出错了: {exc}")
            return

        if not text:
            self.root.after(0, self._finish_voice_done, request_id, "没听清，请再试一次。")
            return

        self.root.after(0, self._finish_voice_listen, request_id, text)

    def _finish_voice_done(self, request_id: int, message: str) -> None:
        self.root.unbind("<Return>")
        self.voice_stop_event = None
        if request_id != self.chat_request_id:
            return
        self.chat_message = message
        self.chat_pages = []
        self.chat_page_index = 0
        self.render()

    def _finish_voice_listen(self, request_id: int, text: str) -> None:
        self.root.unbind("<Return>")
        self.voice_stop_event = None
        if request_id != self.chat_request_id:
            return
        self.set_state("thinking")
        self.render()

        thread = threading.Thread(
            target=self._run_ai_request,
            args=(request_id, text),
            daemon=True,
        )
        thread.start()

    def _run_ai_request(self, request_id: int, prompt: str) -> None:
        from ai_client import ask_deepseek_stream

        accumulated = ""
        try:
            for chunk in ask_deepseek_stream(prompt):
                accumulated += chunk
                if chunk and chunk[-1] in (".", "。", "!", "！", "?", "？"):
                    self.root.after(0, self._on_stream_chunk, request_id, accumulated)
        except Exception:
            accumulated = accumulated or "我刚刚没连上大脑，请稍后再试。"

        self.root.after(0, self._on_stream_done, request_id, accumulated)

    def _on_stream_chunk(self, request_id: int, full_text: str) -> None:
        if request_id != self.chat_request_id:
            return
        pages = self._build_chat_pages(full_text)
        self.chat_pages = pages
        self.chat_page_index = 0
        self.chat_message = pages[0] if pages else full_text
        self.set_state("thinking")
        self.render()

    def _on_stream_done(self, request_id: int, full_text: str) -> None:
        if request_id != self.chat_request_id:
            return
        pages = self._build_chat_pages(full_text)
        self.chat_pages = pages
        self.chat_page_index = 0
        self.chat_message = pages[0] if pages else full_text
        self.set_state("idle")
        self.render()

    def _finish_ai_response(self, request_id: int, response: str) -> None:
        """Used by text-based Ask AI (non-streaming fallback)."""
        if request_id != self.chat_request_id:
            return
        self.chat_pages = self._build_chat_pages(response)
        self.chat_page_index = 0
        self.chat_message = self.chat_pages[0] if self.chat_pages else None
        self.set_state("idle")

    def _build_chat_pages(
        self,
        message: str,
        *,
        limit: int = 900,
        line_width: int = 14,
        max_lines: int = 4,
    ) -> list[str]:
        text = " ".join(message.split())
        if len(text) > limit:
            text = text[: limit - 3].rstrip() + "..."
        if not text:
            return ["我没有想到合适的回答。"]

        lines = textwrap.wrap(
            text,
            width=line_width,
            break_long_words=True,
            replace_whitespace=False,
        )
        pages = ["\n".join(lines[index : index + max_lines]) for index in range(0, len(lines), max_lines)]
        return pages

    def _clear_chat(self) -> None:
        self.chat_message = None
        self.chat_pages = []
        self.chat_page_index = 0
        self.chat_next_bounds = None
        if self.state == "thinking":
            self.set_state("idle")
        else:
            self.render()

    def _show_next_chat_page(self) -> None:
        if len(self.chat_pages) <= 1:
            return
        self.chat_page_index = (self.chat_page_index + 1) % len(self.chat_pages)
        self.chat_message = self.chat_pages[self.chat_page_index]
        self.render()

    def _hit_chat_next(self, x: float, y: float) -> bool:
        if not self.chat_next_bounds:
            return False
        x1, y1, x2, y2 = self.chat_next_bounds
        return x1 <= x <= x2 and y1 <= y <= y2

    def _draw_chat_bubble(self) -> None:
        self.chat_next_bounds = None
        if not self.chat_message:
            return

        scale = self._unit()
        cx, base_y = self._body_origin(scale)
        colors = self.theme["colors"]
        font_size = max(8, round(scale * 2.0))
        line_height = font_size + 6
        lines = self.chat_message.splitlines() or [self.chat_message]
        text_width = self.size - 24
        text_height = len(lines) * line_height
        has_next = len(self.chat_pages) > 1
        footer_height = line_height + 8 if has_next else 0
        bubble_height = text_height + footer_height + 18
        x1 = max(8, cx - text_width / 2)
        x2 = min(self.size - 8, x1 + text_width)
        x1 = x2 - text_width
        y1 = max(8, base_y - 21 * scale - bubble_height)
        y2 = y1 + bubble_height

        self._draw_rounded_box(
            x1,
            y1,
            x2,
            y2,
            radius=max(8, round(scale * 1.7)),
            fill=colors["bubble"],
            outline=colors["bubbleStroke"],
            width=max(1, round(scale * 0.18)),
        )
        self._draw_chat_bubble_tail(cx, base_y, scale, y2, colors)
        self.canvas.create_text(
            round((x1 + x2) / 2),
            round(y1 + 10 + text_height / 2),
            text=self.chat_message,
            fill=colors["bubbleStroke"],
            font=("Consolas", font_size),
            justify="center",
            width=round(text_width - 16),
        )
        if has_next:
            footer_y = y2 - footer_height + 2
            page_label = f"{self.chat_page_index + 1}/{len(self.chat_pages)}"
            self.canvas.create_text(
                round(x1 + 18),
                round(footer_y + line_height / 2),
                text=page_label,
                fill=colors["bubbleStroke"],
                font=("Consolas", max(7, font_size - 1)),
                anchor="w",
            )

            button_w = max(44, round(scale * 7.0))
            button_h = max(18, round(line_height * 0.9))
            button_x2 = x2 - 10
            button_x1 = button_x2 - button_w
            button_y1 = footer_y + 1
            button_y2 = button_y1 + button_h
            self.chat_next_bounds = (button_x1, button_y1, button_x2, button_y2)
            self._draw_rounded_box(
                button_x1,
                button_y1,
                button_x2,
                button_y2,
                radius=max(5, round(scale * 0.9)),
                fill=colors["keyboardKey"],
                outline=colors["bubbleStroke"],
            )
            self.canvas.create_text(
                round((button_x1 + button_x2) / 2),
                round((button_y1 + button_y2) / 2),
                text="Next",
                fill=colors["bubbleStroke"],
                font=("Consolas", max(7, font_size - 1), "bold"),
            )

    def _draw_chat_bubble_tail(
        self,
        cx: float,
        base_y: float,
        scale: float,
        bubble_bottom: float,
        colors: dict[str, str],
    ) -> None:
        head_y = base_y - 12.5 * scale
        gap = head_y - bubble_bottom
        if gap < 8:
            return

        pieces = [
            (cx + 2.0 * scale, bubble_bottom + gap * 0.28, 1.35),
            (cx - 1.0 * scale, bubble_bottom + gap * 0.55, 1.0),
            (cx + 1.6 * scale, bubble_bottom + gap * 0.78, 0.72),
        ]
        for px, py, size_units in pieces:
            size = max(3, round(size_units * scale))
            half = size / 2
            self.canvas.create_oval(
                round(px - half),
                round(py - half),
                round(px + half),
                round(py + half),
                fill=colors["bubble"],
                outline=colors["bubbleStroke"],
                width=1,
            )

    def _draw_rounded_box(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        radius: float,
        fill: str,
        outline: str,
        width: int = 1,
    ) -> None:
        radius = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
        points = [
            x1 + radius,
            y1,
            x2 - radius,
            y1,
            x2,
            y1,
            x2,
            y1 + radius,
            x2,
            y2 - radius,
            x2,
            y2,
            x2 - radius,
            y2,
            x1 + radius,
            y2,
            x1,
            y2,
            x1,
            y2 - radius,
            x1,
            y1 + radius,
            x1,
            y1,
        ]
        self.canvas.create_polygon(
            [round(point) for point in points],
            fill=fill,
            outline=outline,
            width=width,
            smooth=True,
            splinesteps=10,
        )

    def _draw_pet(self) -> None:
        state = self.state
        t = self.tick * ANIMATION_MS / 1000
        colors = self.theme["colors"]
        chat_active = bool(self.chat_message)

        upper_motion_y = 0.0
        body_squash = 1.0
        body_stretch = 1.0
        upper_motion_x = 0.0
        eye_closed = False

        if state in ("idle", "thinking"):
            if not chat_active:
                breath = self._ease_pulse(t, 3.2)
                upper_motion_y = 0.5 * breath
            eye_closed = int(t * 4) % 16 == 0
        elif state == "attention":
            jump = self._happy_jump(t)
            upper_motion_y = -2.25 * jump
        elif state == "sleeping":
            body_squash = 1.18
            body_stretch = 0.58
        elif state == "working":
            upper_motion_y = -0.28 * self._ease_pulse(t, 0.55)
        elif state == "curious":
            look = self._lookaround_wave(t)
            upper_motion_x = 0.35 * look.x
            upper_motion_y = 0.18 * self._ease_pulse(t, 2.8)

        idle_like = state in ("idle", "thinking")
        tracking = self._tracking_offsets() if idle_like else {
            "eye": Point(0, 0),
            "body": Point(0, 0),
            "shadow_shift": 0.0,
            "shadow_scale": 1.0,
        }
        if idle_like and chat_active:
            tracking = {
                "eye": tracking["eye"],
                "body": Point(0, 0),
                "shadow_shift": 0.0,
                "shadow_scale": 1.0,
            }
        if state == "curious":
            look = self._lookaround_wave(t)
            tracking = {
                "eye": Point(look.x, look.y),
                "body": Point(round(look.x * 0.25 * 2) / 2, 0),
                "shadow_shift": round(look.x * 0.08 * 2) / 2,
                "shadow_scale": 1.0 + abs(look.x) * 0.04,
            }
        scale = self._unit()
        cx, base_y = self._body_origin(scale)
        upper_cx = cx + (upper_motion_x + tracking["body"].x) * scale
        upper_base_y = base_y + (upper_motion_y + tracking["body"].y) * scale
        if idle_like and chat_active:
            upper_base_y = max(upper_base_y, base_y)

        self._draw_shadow(
            cx,
            base_y,
            scale,
            state,
            colors,
            shift=tracking["shadow_shift"],
            stretch=tracking["shadow_scale"],
        )

        if state == "sleeping":
            self._draw_sleeping_body(cx, base_y, scale, colors)
        else:
            legs_follow_body = state == "attention"
            leg_base_y = upper_base_y if legs_follow_body else base_y
            leg_cx = upper_cx if legs_follow_body else cx
            self._draw_legs(leg_cx, leg_base_y, scale, colors)
            self._draw_body(upper_cx, upper_base_y, scale, colors, body_squash, body_stretch)
            self._draw_claws(upper_cx, upper_base_y, scale, colors, state, t)
            self._draw_eyes(upper_cx, upper_base_y, scale, colors, tracking["eye"], eye_closed, state)

        if state == "thinking" and not chat_active:
            self._draw_thinking(upper_cx, upper_base_y, scale, colors, t)
        elif state == "working":
            self._draw_keyboard(upper_cx, upper_base_y, scale, colors, t)
        elif state == "curious":
            self._draw_curious(upper_cx, upper_base_y, scale, colors, t)
        elif state == "attention":
            self._draw_attention(upper_cx, upper_base_y, scale, colors, t)
        elif state == "sleeping":
            self._draw_sleep_glyph(cx, base_y, scale, colors, t)

    def _ease_pulse(self, t: float, period: float) -> float:
        return 0.5 - 0.5 * math.cos(t * math.tau / period)

    def _lookaround_wave(self, t: float) -> Point:
        phase = (t % 4.8) / 4.8
        if phase < 0.22:
            x = -1.5
        elif phase < 0.42:
            x = 1.5
        elif phase < 0.62:
            x = 0.0
        elif phase < 0.82:
            x = 1.0
        else:
            x = -0.8
        y = -0.25 if 0.42 <= phase < 0.62 else 0.0
        return Point(x, y)

    def _happy_jump(self, t: float) -> float:
        phase = (t % 1.1) / 1.1
        if phase > 0.62:
            return 0.0
        return math.sin((phase / 0.62) * math.pi)

    def _unit(self) -> float:
        view_box = self.theme["viewBox"]
        return self.size / view_box["width"]

    def _body_origin(self, scale: float) -> tuple[float, float]:
        layout = self.theme["layout"]
        obj = self.theme["objectScale"]
        center = self.size / 2 + obj["offsetX"] * scale
        baseline = self.size * (1 - layout["baselineBottomRatio"]) + obj["offsetY"] * scale
        return center, baseline

    def _tracking_offsets(self) -> dict[str, Point | float]:
        eye_cfg = self.theme["eyeTracking"]
        max_offset = float(eye_cfg["maxOffset"])
        eye_center = Point(
            self.size * float(eye_cfg["eyeRatioX"]),
            self.size * float(eye_cfg["eyeRatioY"]),
        )
        rel_x = self.mouse.x - eye_center.x
        rel_y = self.mouse.y - eye_center.y
        dist = math.hypot(rel_x, rel_y)
        eye_dx = 0.0
        eye_dy = 0.0
        if dist > 1:
            strength = min(1.0, dist / 300.0)
            eye_dx = (rel_x / dist) * max_offset * strength
            eye_dy = (rel_y / dist) * max_offset * strength

        eye_dx = round(eye_dx * 2) / 2
        eye_dy = round(eye_dy * 2) / 2
        eye_dx = max(-max_offset * 0.85, min(max_offset * 0.85, eye_dx))
        eye_dy = max(-max_offset * 0.5, min(max_offset * 0.5, eye_dy))

        body_scale = float(eye_cfg["bodyScale"])
        body_dx = round(eye_dx * body_scale * 2) / 2
        body_dy = round(eye_dy * body_scale * 2) / 2
        shadow_shift = round(body_dx * float(eye_cfg["shadowShift"]) * 2) / 2
        shadow_scale = 1.0 + abs(body_dx) * float(eye_cfg["shadowStretch"])
        return {
            "eye": Point(eye_dx, eye_dy),
            "body": Point(body_dx, body_dy),
            "shadow_shift": shadow_shift,
            "shadow_scale": shadow_scale,
        }

    def _draw_rect(
        self,
        cx: float,
        base_y: float,
        scale: float,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str,
        *,
        outline: str = "",
        sx: float = 1.0,
        sy: float = 1.0,
    ) -> int:
        px = cx + x * scale * sx
        py = base_y + y * scale * sy
        return self.canvas.create_rectangle(
            round(px),
            round(py),
            round(px + w * scale * sx),
            round(py + h * scale * sy),
            fill=fill,
            outline=outline,
        )

    def _draw_pixel_pair(
        self,
        cx: float,
        base_y: float,
        scale: float,
        xs: tuple[float, float],
        y: float,
        w: float,
        h: float,
        fill: str,
    ) -> None:
        width_px = max(1, round(w * scale))
        height_px = max(1, round(h * scale))
        top_px = round(base_y + y * scale)
        for x in xs:
            left_px = round(cx + x * scale)
            self.canvas.create_rectangle(
                left_px,
                top_px,
                left_px + width_px,
                top_px + height_px,
                fill=fill,
                outline="",
            )

    def _draw_shadow(
        self,
        cx: float,
        base_y: float,
        scale: float,
        state: str,
        colors: dict[str, str],
        *,
        shift: float = 0.0,
        stretch: float = 1.0,
    ) -> None:
        if state == "sleeping":
            self._draw_rect(cx, base_y, scale, -7.4, -1.0, 14.8, 0.75, colors["shadow"])
        else:
            width = 9.8 * stretch
            self._draw_rect(cx, base_y, scale, -width / 2 + shift, -1.9, width, 0.75, colors["shadow"])

    def _draw_legs(self, cx: float, base_y: float, scale: float, colors: dict[str, str]) -> None:
        for x in (-4.2, -1.6, 1.4, 3.4):
            self._draw_rect(cx, base_y, scale, x, -4.4, 1.0, 2.6, colors["body"])

    def _draw_body(
        self,
        cx: float,
        base_y: float,
        scale: float,
        colors: dict[str, str],
        squash: float,
        stretch: float,
    ) -> None:
        top = -11.5 * stretch
        height = 7.4 * stretch
        width = 11.4 * squash
        self._draw_rect(cx, base_y, scale, -width / 2, top, width, height, colors["body"])

    def _draw_claws(self, cx: float, base_y: float, scale: float, colors: dict[str, str], state: str, t: float) -> None:
        lift = -1.0 if state == "attention" else 0.0
        left_tap = 0.0
        right_tap = 0.0
        if state == "working":
            tap_phase = int(t * 4) % 2
            tap = 0.85 * self._ease_pulse(t, 0.25)
            left_tap = tap if tap_phase == 0 else 0.0
            right_tap = tap if tap_phase == 1 else 0.0
        self._draw_rect(cx, base_y, scale, -7.6, -8.3 + lift + left_tap, 2.7, 2.2, colors["body"])
        self._draw_rect(cx, base_y, scale, 4.9, -8.3 + lift + right_tap, 2.7, 2.2, colors["body"])

    def _draw_eyes(
        self,
        cx: float,
        base_y: float,
        scale: float,
        colors: dict[str, str],
        offset: Point,
        closed: bool,
        state: str,
    ) -> None:
        eye_h = 0.35 if closed else 2.0
        y = -9.45 + offset.y * 0.22
        if state == "attention":
            y -= 0.35
        dx = offset.x * 0.22
        self._draw_pixel_pair(cx, base_y, scale, (-3.5 + dx, 2.5 + dx), y, 1.0, eye_h, colors["eye"])

    def _draw_sleeping_body(self, cx: float, base_y: float, scale: float, colors: dict[str, str]) -> None:
        self._draw_rect(cx, base_y, scale, -8.2, -6.2, 16.4, 4.2, colors["body"])
        self._draw_pixel_pair(cx, base_y, scale, (-5.6, 1.8), -4.8, 1.6, 0.35, colors["eye"])
        for x in (-6.4, -3.2, 3.2, 5.6):
            self._draw_rect(cx, base_y, scale, x, -2.2, 1.0, 1.4, colors["body"])

    def _draw_thinking(self, cx: float, base_y: float, scale: float, colors: dict[str, str], t: float) -> None:
        bob = math.sin(t * math.tau / 1.7) * 0.35 * scale
        self.canvas.create_oval(
            cx - 1.5 * scale,
            base_y - 20 * scale + bob,
            cx + 5.0 * scale,
            base_y - 15 * scale + bob,
            fill=colors["bubble"],
            outline=colors["bubbleStroke"],
            width=max(1, round(scale * 0.18)),
        )
        self.canvas.create_text(cx + 1.8 * scale, base_y - 17.7 * scale + bob, text="?", fill=colors["bubbleStroke"], font=("Consolas", max(8, round(scale * 2.6)), "bold"))
        self.canvas.create_oval(cx - 3.2 * scale, base_y - 13.5 * scale, cx - 1.7 * scale, base_y - 12 * scale, fill=colors["bubble"], outline=colors["bubbleStroke"])

    def _draw_keyboard(self, cx: float, base_y: float, scale: float, colors: dict[str, str], t: float) -> None:
        active = int(t * 4) % 12
        press = 0.18 * self._ease_pulse(t, 0.18)

        self._draw_rect(cx, base_y, scale, -8.8, -4.8, 17.6, 3.65, colors["keyboardTop"])

        key_w = 1.55
        key_h = 0.72
        gap = 0.65
        key_index = 0
        for row, y in enumerate((-4.12, -2.98)):
            row_offset = -7.3 + row * 0.55
            for col in range(6):
                x = row_offset + col * (key_w + gap)
                is_active = key_index == active
                color = colors["keyboardKeyActive"] if is_active else colors["keyboardKey"]
                self._draw_rect(cx, base_y, scale, x, y + (press if is_active else 0), key_w, key_h, color)
                key_index += 1

        self._draw_rect(cx, base_y, scale, -3.75, -1.82, 7.5, 0.62, colors["keyboardSpace"])

    def _draw_curious(self, cx: float, base_y: float, scale: float, colors: dict[str, str], t: float) -> None:
        pulse = self._ease_pulse(t, 1.6)
        self._draw_rect(cx, base_y, scale, 6.0, -15.2 - pulse * 0.4, 1.2, 1.2, colors["accent"])
        if pulse > 0.55:
            self._draw_rect(cx, base_y, scale, 7.6, -16.4, 0.8, 0.8, colors["accent"])

    def _draw_attention(self, cx: float, base_y: float, scale: float, colors: dict[str, str], t: float) -> None:
        phase = (t % 1.1) / 1.1
        pieces = [
            (-7.8, -17.2, "confettiA", 0.0),
            (-5.4, -15.7, "confettiB", 0.2),
            (6.3, -17.0, "confettiC", 0.1),
            (8.2, -15.3, "confettiA", 0.3),
            (-1.0, -18.1, "confettiB", 0.15),
        ]
        for x, y, color_key, delay in pieces:
            local = (phase + delay) % 1.0
            fall = local * 2.4
            sway = math.sin(local * math.tau) * 0.55
            self._draw_rect(cx, base_y, scale, x + sway, y + fall, 0.9, 0.9, colors[color_key])

    def _draw_sleep_glyph(self, cx: float, base_y: float, scale: float, colors: dict[str, str], t: float) -> None:
        lift = (t % 2.4) / 2.4
        z_x = 6.6
        z_y = -8.8 - lift * 6.0
        color = colors["sleep"]
        self._draw_rect(cx, base_y, scale, z_x, z_y, 3.0, 0.55, color)
        self._draw_rect(cx, base_y, scale, z_x + 2.25, z_y + 0.5, 0.75, 0.55, color)
        self._draw_rect(cx, base_y, scale, z_x + 1.5, z_y + 1.0, 0.75, 0.55, color)
        self._draw_rect(cx, base_y, scale, z_x + 0.75, z_y + 1.5, 0.75, 0.55, color)
        self._draw_rect(cx, base_y, scale, z_x, z_y + 2.0, 0.75, 0.55, color)
        self._draw_rect(cx, base_y, scale, z_x, z_y + 2.5, 3.0, 0.55, color)


def set_state(state: str) -> None:
    """Public helper kept for parity with the planned interface.

    Runtime callers should use the ClawdPet.set_state instance method. This
    module-level function validates the same state names and is useful for
    smoke tests or future IPC adapters.
    """

    if state not in STATE_NAMES:
        raise ValueError(f"Unknown state: {state}")


def main() -> None:
    ClawdPet().run()


if __name__ == "__main__":
    main()
