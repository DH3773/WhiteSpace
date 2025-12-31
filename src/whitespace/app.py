from __future__ import annotations

from .ui.app_tk import WhiteSpaceApp


def main() -> int:
    app = WhiteSpaceApp()
    app.mainloop()
    return 0