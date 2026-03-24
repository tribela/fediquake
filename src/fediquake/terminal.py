"""Terminal output that works under prompt_toolkit patch_stdout (ANSI-safe)."""

from __future__ import annotations


def repl_print(text: str, *, colors: bool) -> None:
    """Print a line; use prompt_toolkit ANSI when escapes are present (patch_stdout strips raw ESC)."""
    if colors and "\033[" in text:
        try:
            from prompt_toolkit import print_formatted_text
            from prompt_toolkit.formatted_text import ANSI

            print_formatted_text(ANSI(text))
        except Exception:
            print(text)
    else:
        print(text)
