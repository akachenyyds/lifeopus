"""Console output utilities — handles Windows GBK encoding gracefully.

On Windows, the default console encoding is GBK (cp936), which cannot
render emoji or many Unicode characters. This module provides a safe_print
function and an ensure_utf8_stdout function to handle this systemically.
"""

import io
import sys


def ensure_utf8_stdout() -> None:
    """Force stdout/stderr to use UTF-8 encoding.

    Call this at the top of any CLI entry point to prevent
    UnicodeEncodeError on Windows GBK consoles.

    Safe to call multiple times; idempotent.
    """
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        sys.stdout = io.TextIOWrapper(
            sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
        )
    if sys.stderr.encoding and sys.stderr.encoding.lower() not in ("utf-8", "utf8"):
        sys.stderr = io.TextIOWrapper(
            sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True
        )


def safe_print(*args, **kwargs) -> None:
    """Print with graceful fallback for unencodable characters.

    On Windows GBK consoles where UTF-8 wrapping isn't possible,
    this replaces unencodable characters with '?' instead of crashing.
    """
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        # Fallback: encode with errors='replace' and decode back
        text = " ".join(str(a) for a in args)
        encoding = sys.stdout.encoding or "utf-8"
        safe_text = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(safe_text, **{k: v for k, v in kwargs.items() if k != "end"})
