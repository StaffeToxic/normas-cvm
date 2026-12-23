"""Locate and run the Poppler tools; other programs named pdftotext are refused."""

from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

__all__ = ["PopplerError", "find_tool", "image_boxes", "page_texts"]

_TIMEOUT = 120


class PopplerError(RuntimeError):
    """Poppler is missing, is another program, or failed to read the file."""


@functools.lru_cache(maxsize=None)
def _is_poppler(executable: str) -> bool:
    try:
        result = subprocess.run([executable, "-v"], capture_output=True, timeout=_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return False
    return b"poppler" in (result.stdout + result.stderr).lower()


def find_tool(name: str) -> str | None:
    """Return a Poppler executable from ``POPPLER_PATH`` or PATH.

    Xpdf ships tools with the same names and different text output, so the
    program must identify itself as Poppler.
    """
    folders = [os.environ.get("POPPLER_PATH", ""), *os.environ.get("PATH", "").split(os.pathsep)]
    for folder in filter(None, folders):
        found = shutil.which(name, path=folder)
        if found and _is_poppler(found):
            return found
    return None


def _with_file(name: str, data: bytes, action):
    executable = find_tool(name)
    if executable is None:
        raise PopplerError(f"Poppler {name} not found; install poppler-utils or set POPPLER_PATH")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "source.pdf"
        source.write_bytes(data)
        try:
            return action(executable, source)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PopplerError(f"Poppler {name} failed: {exc}") from exc


def page_texts(data: bytes, mode: str) -> list[str]:
    """Extract every page, including pages without text, as ``layout`` or ``raw``."""
    if mode not in ("layout", "raw"):
        raise ValueError("unsupported extraction mode")

    def action(executable, source):
        result = subprocess.run([executable, f"-{mode}", "-enc", "UTF-8", "-eol", "unix", str(source), "-"],
                                capture_output=True, check=True, timeout=_TIMEOUT)
        # Each page ends with a form feed, so the last fragment is not a page.
        return result.stdout.decode("utf-8", errors="replace").split("\f")[:-1]

    return _with_file("pdftotext", data, action)


def image_boxes(data: bytes) -> list[tuple[int, float, float]]:
    """Return ``(page, top, bottom)`` per image, as fractions of the page height."""

    def action(executable, source):
        subprocess.run([executable, "-xml", "-q", "-nodrm", str(source), str(source.with_name("out"))],
                       capture_output=True, check=True, timeout=_TIMEOUT)
        return source.with_name("out.xml").read_text(encoding="utf-8", errors="replace")

    boxes, page, page_height = [], 0, 1.0
    for tag, attributes in re.findall(r"<(page|image)\b([^>]*)>", _with_file("pdftohtml", data, action)):
        values = dict(re.findall(r'(\w+)="([^"]*)"', attributes))
        if tag == "page":
            page, page_height = int(values["number"]), float(values["height"])
        else:
            top = float(values["top"])
            boxes.append((page, top / page_height, (top + float(values["height"])) / page_height))
    return boxes
