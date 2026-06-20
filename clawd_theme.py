"""Theme data for the original-inspired Clawd desktop pet prototype.

The numbers intentionally mirror the shape of the upstream Clawd theme:
45x45 logical canvas, a compact body content box, hit boxes, and an
object-scale layer. The drawing itself is original and generated in Canvas.
"""

THEME = {
    "schemaVersion": 1,
    "name": "Desk Clawd Prototype",
    "author": "local",
    "version": "0.1.0",
    "description": "Original Clawd-inspired pixel crab desktop pet prototype",
    "window": {
        "defaultSize": 280,
        "transparentColor": "#ff00ff",
        "fallbackBackground": "#f6f0e8",
    },
    "viewBox": {
        "x": -15,
        "y": -25,
        "width": 45,
        "height": 45,
    },
    "layout": {
        "contentBox": {
            "x": -4,
            "y": -3,
            "width": 23,
            "height": 20,
        },
        "marginBox": {
            "x": -8,
            "y": -7,
            "width": 30,
            "height": 24,
        },
        "centerX": 7.5,
        "baselineY": 17,
        "visibleHeightRatio": 0.58,
        "baselineBottomRatio": 0.05,
    },
    "hitBoxes": {
        "default": {"x": -1, "y": 5, "w": 17, "h": 12},
        "sleeping": {"x": -2, "y": 9, "w": 19, "h": 7},
        "wide": {"x": -3, "y": 3, "w": 21, "h": 14},
    },
    "eyeTracking": {
        "enabled": True,
        "states": ["idle"],
        "eyeRatioX": 0.489,
        "eyeRatioY": 0.756,
        "maxOffset": 3,
        "bodyScale": 0.33,
        "shadowStretch": 0.15,
        "shadowShift": 0.3,
    },
    "objectScale": {
        "widthRatio": 1.9,
        "heightRatio": 1.3,
        "offsetX": -0.45,
        "offsetY": -0.25,
    },
    "colors": {
        "body": "#DE886D",
        "eye": "#101010",
        "shadow": "#77716b",
        "bubble": "#f4f0e8",
        "bubbleStroke": "#40352e",
        "accent": "#f2a23a",
        "sleep": "#808ee7",
        "confettiA": "#ffd166",
        "confettiB": "#5fd3bc",
        "confettiC": "#ef6f6c",
        "keyboardTop": "#4b403b",
        "keyboardKey": "#f1d7ca",
        "keyboardKeyActive": "#fff3dc",
        "keyboardSpace": "#cda997",
    },
    "states": {
        "idle": {"label": "Idle"},
        "thinking": {"label": "Thinking"},
        "working": {"label": "Working"},
        "curious": {"label": "Curious"},
        "attention": {"label": "Happy"},
        "sleeping": {"label": "Sleeping"},
    },
}
