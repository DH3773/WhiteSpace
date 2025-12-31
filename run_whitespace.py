"""
Double-click launcher for WhiteSpace.
"""

# --- DPI awareness (Windows) ---
# Make the app per-monitor DPI aware on Windows to avoid blurry scaling.
try:
    import ctypes  # noqa: E402

    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 2 = per-monitor DPI aware
except Exception:
    pass

from whitespace.app import main

if __name__ == "__main__":
    raise SystemExit(main())