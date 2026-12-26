"""Locate and run the Poppler tools; other programs named pdftotext are refused."""

from __future__ import annotations

import functools
import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

__all__ = ["PopplerError", "find_tool", "image_boxes", "page_texts", "region_text", "rulings", "word_boxes"]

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


#: Signs of the Symbol and Wingdings fonts, which come out with private codes that no other font can draw.
_SIGNS = str.maketrans({"\u00ad": "-", "\uf0b7": "•", "\uf0a7": "▪", "\uf02d": "−", "\uf0e0": "→", "\uf0fc": "✓", "\uf020": " "})


def _visible(output: bytes) -> str:
    """Decode extracted text; some fonts name the hyphen they draw "soft hyphen", which is invisible elsewhere."""
    return output.decode("utf-8", errors="replace").translate(_SIGNS)


def page_texts(data: bytes, mode: str) -> list[str]:
    """Extract every page, including pages without text, as ``layout`` or ``raw``."""
    if mode not in ("layout", "raw"):
        raise ValueError("unsupported extraction mode")
    return list(_page_texts(data, mode))


# The converter and the gate read the same file one after the other.
@functools.lru_cache(maxsize=4)
def _page_texts(data: bytes, mode: str) -> tuple[str, ...]:

    def action(executable, source):
        result = subprocess.run([executable, f"-{mode}", "-enc", "UTF-8", "-eol", "unix", str(source), "-"],
                                capture_output=True, check=True, timeout=_TIMEOUT)
        # Each page ends with a form feed, so the last fragment is not a page.
        return tuple(_visible(result.stdout).split("\f")[:-1])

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


@functools.lru_cache(maxsize=256)
def region_text(data: bytes, page: int, top: int, bottom: int) -> str:
    """Extract the ``layout`` text between two heights of one page, in points."""

    def action(executable, source):
        result = subprocess.run([executable, "-layout", "-enc", "UTF-8", "-eol", "unix", "-r", "72",
                                 "-f", str(page), "-l", str(page), "-x", "0", "-y", str(top),
                                 "-W", "10000", "-H", str(bottom - top), str(source), "-"],
                                capture_output=True, check=True, timeout=_TIMEOUT)
        return _visible(result.stdout).replace("\f", "")

    return _with_file("pdftotext", data, action) if bottom > top else ""


def box_text(data: bytes, page: int, left: float, top: float, right: float, bottom: float) -> str:
    """Return the characters of one page inside a box, in points, without spaces."""

    def action(executable, source):
        # At 720 dpi the whole numbers that the program takes are tenths of a point.
        x, y, x2, y2 = (round(value * 10) for value in (left, top, right, bottom))
        result = subprocess.run([executable, "-enc", "UTF-8", "-eol", "unix", "-r", "720", "-f", str(page), "-l", str(page),
                                 "-x", str(x), "-y", str(y), "-W", str(max(1, x2 - x)), "-H", str(max(1, y2 - y)), str(source), "-"],
                                capture_output=True, check=True, timeout=_TIMEOUT)
        return "".join(_visible(result.stdout).split())

    return _with_file("pdftotext", data, action)


@functools.lru_cache(maxsize=2)
def _boxes(data: bytes) -> str:
    """Return the words of the file as Poppler reports them, with their positions."""

    def action(executable, source):
        result = subprocess.run([executable, "-bbox", "-enc", "UTF-8", str(source), "-"],
                                capture_output=True, check=True, timeout=_TIMEOUT)
        return _visible(result.stdout)

    return _with_file("pdftotext", data, action)


def page_heights(data: bytes) -> list[float]:
    """Return the height of each page, in points."""
    return [float(height) for height in re.findall(r'<page\b[^>]* height="([^"]+)"', _boxes(data))]


@functools.lru_cache(maxsize=2)
def word_boxes(data: bytes) -> tuple[tuple[tuple[float, float, float, float, str], ...], ...]:
    """Return ``(left, top, right, bottom, text)`` per word, page by page, in points."""
    output = _boxes(data)
    word = re.compile(r'<word xMin="([^"]+)" yMin="([^"]+)" xMax="([^"]+)" yMax="([^"]+)">(.*?)</word>', re.S)
    return tuple(tuple((*map(float, match.groups()[:4]), html.unescape(match[5])) for match in word.finditer(page))
                 for page in re.split(r"<page\b", output)[1:])


#: Thicker shapes are shading, not lines.
_RULE_WIDTH = 2.5


@functools.lru_cache(maxsize=2)
def rulings(data: bytes) -> tuple[tuple[tuple[float, float, float, float], ...], ...]:
    """Return ``(left, top, right, bottom)`` per visible straight line drawn on each page, in points."""

    def action(executable, source):
        target = source.with_name("out.svg")
        subprocess.run([executable, "-svg", str(source), str(target)],
                       capture_output=True, check=True, timeout=_TIMEOUT)
        return target.read_text(encoding="utf-8", errors="replace")

    drawing = _with_file("pdftocairo", data, action)
    pages = re.split(r"<page>", drawing)[1:] or [drawing]
    # Glyph outlines and clipping paths have no colour of their own.
    return tuple(tuple(line for path in re.finditer(r'<path ([^>]*="rgb[^>]*)>', page) for line in _path_lines(path[1]))
                 for page in pages)


def _path_lines(attributes: str) -> list[tuple[float, float, float, float]]:
    values = dict(re.findall(r'([\w-]+)="([^"]*)"', attributes))
    stroked = values.get("stroke", "none") != "none"
    paint = "stroke" if stroked else "fill"
    colour = [float(value) for value in re.findall(r"([\d.]+)%", values.get(paint, ""))]
    # White lines are not visible.
    if len(colour) != 3 or min(colour) > 97 or float(values.get(paint + "-opacity", 1)) == 0:
        return []
    a, b, c, d, e, f = [float(value) for value in re.findall(r"-?[\d.]+(?:e-?\d+)?", values["transform"])] if "transform" in values else (1, 0, 0, 1, 0, 0)
    lines = []
    for shape in re.findall(r"M[^M]*", values.get("d", "")):
        if "C" in shape:
            continue
        points = [(a * x + c * y + e, b * x + d * y + f)
                  for x, y in ((float(x), float(y)) for x, y in re.findall(r"(-?[\d.]+) (-?[\d.]+)", shape))]
        if stroked:
            half = float(values.get("stroke-width", 1)) * max(abs(a), abs(b)) / 2
            if "Z" in shape and points:
                points.append(points[0])
            boxes = [(min(x0, x1) - half * (y0 != y1), min(y0, y1) - half * (x0 != x1),
                      max(x0, x1) + half * (y0 != y1), max(y0, y1) + half * (x0 != x1))
                     for (x0, y0), (x1, y1) in zip(points, points[1:]) if (x0, y0) != (x1, y1)]
        else:
            boxes = [(min(x for x, _ in points), min(y for _, y in points),
                      max(x for x, _ in points), max(y for _, y in points))] if points else []
        lines.extend(box for box in boxes if min(box[2] - box[0], box[3] - box[1]) <= _RULE_WIDTH)
    return lines
