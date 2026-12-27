"""Açık / koyu tema renkleri."""
LIGHT = {"bg": "#f8f9fa", "grid": "#e3e6e8", "fg": "#2c3e50", "wire": "#2980b9",
         "tag": "#c0392b", "sel": "#3498db", "box": "#ffffff", "gray": "#95a5a6"}
DARK = {"bg": "#1e1f22", "grid": "#2b2d31", "fg": "#dfe6e9", "wire": "#5dade2",
        "tag": "#ff7675", "sel": "#74b9ff", "box": "#2d3436", "gray": "#7f8c8d"}
T = dict(LIGHT)


def set_theme(name):
    T.clear()
    T.update(DARK if name == "dark" else LIGHT)
