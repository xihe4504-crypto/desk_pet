# Desk Clawd Prototype

An original, Clawd-inspired desktop pet prototype built with Python Tkinter.

It follows the upstream Clawd sizing language: a `45 x 45` logical canvas,
compact hit boxes, eye-tracking data, and an object-scale layer. The drawing is
not copied from the upstream repository; it is a small original pixel crab
rendered directly on a Tkinter Canvas.

## Run

Use the local Python that includes Tcl/Tk:

```powershell
D:\Hawaii\anaconda3\python.exe app.py
```

If Python is on your `PATH`, this also works:

```powershell
python app.py
```

Note: the bundled Codex Python in this thread can compile the code, but its
Tcl/Tk runtime is incomplete on this machine, so it cannot open the Tkinter
window.

## Controls

- Drag with left mouse button to move the pet.
- Right click to switch state, reset position, or exit.
- Press `Esc` to exit.

## States

- `idle`: breathing, blinking, cursor-following eyes
- `thinking`: thought bubble
- `working`: tiny keyboard animation
- `curious`: looking around
- `attention`: happy jump with small confetti
- `sleeping`: flattened sleeping pose with a `Z`

## Structure

- `app.py`: Tkinter window, renderer, interaction, and state machine
- `clawd_theme.py`: theme-like sizing, color, hit box, and state data

The theme data is intentionally shaped so it can later become a real
`theme.json` or be replaced with SVG/APNG assets.
