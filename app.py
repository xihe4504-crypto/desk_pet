"""A small original Clawd-inspired desktop pet built with Tkinter."""

from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass

from clawd_theme import THEME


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
        self.menu = self._build_menu()

        self._bind_events()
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
        menu.add_command(label="Reset position", command=self.reset_position)
        menu.add_command(label="Exit", command=self.root.destroy)
        return menu

    def _bind_events(self) -> None:
        self.root.bind("<Escape>", lambda _event: self.root.destroy())
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._end_drag)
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

    def _draw_pet(self) -> None:
        state = self.state
        t = self.tick * ANIMATION_MS / 1000
        colors = self.theme["colors"]

        upper_motion_y = 0.0
        body_squash = 1.0
        body_stretch = 1.0
        upper_motion_x = 0.0
        eye_closed = False

        if state == "idle":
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

        tracking = self._tracking_offsets() if state == "idle" else {
            "eye": Point(0, 0),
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
            leg_base_y = upper_base_y if state == "attention" else base_y
            self._draw_legs(upper_cx if state == "attention" else cx, leg_base_y, scale, colors)
            self._draw_body(upper_cx, upper_base_y, scale, colors, body_squash, body_stretch)
            self._draw_claws(upper_cx, upper_base_y, scale, colors, state, t)
            self._draw_eyes(upper_cx, upper_base_y, scale, colors, tracking["eye"], eye_closed, state)

        if state == "thinking":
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
