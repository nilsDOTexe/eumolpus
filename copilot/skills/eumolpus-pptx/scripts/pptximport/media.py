"""Pictures of the deck, copied into the lesson's media folder."""

from __future__ import annotations

import io
import posixpath
import re
from pathlib import Path
from typing import Callable, Dict, Optional

from .ooxml import A, R

SVG_BLIP = "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip"
SHOWN = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}
CONVERTIBLE = {".tif", ".tiff"}  # with Pillow
UNSHOWN = {".emf", ".wmf", ".emz", ".wmz", ".pict"}


class Media:
    def __init__(self, pkg, out_dir: Path, warn: Callable[[str], None]):
        self.pkg = pkg
        self.dir = Path(out_dir) / "media"
        self.warn = warn
        self.hrefs: Dict[str, Optional[str]] = {}
        self.names: Dict[str, str] = {}
        self.count = 0
        self.bytes = 0

    def part_of(self, el) -> str:
        return self.pkg.part_of(el)

    def blip_href(self, part: str) -> Callable[[object], Optional[str]]:
        def resolve(blip) -> Optional[str]:
            if blip is None:
                return None
            svg = blip.find(f".//{SVG_BLIP}")
            if svg is not None:
                href = self.href(part, svg.get(R + "embed"))
                if href:
                    return href
            if blip.get(R + "link") and not blip.get(R + "embed"):
                self.warn("a picture is only linked to a file outside the deck and is left out; insert it into "
                          "the deck instead")
                return None
            return self.href(part, blip.get(R + "embed"))
        return resolve

    def href(self, part: str, rid: Optional[str]) -> Optional[str]:
        target = self.pkg.target(part, rid)
        if target is None or not self.pkg.has(target):
            return None
        if target in self.hrefs:
            return self.hrefs[target]
        ext = posixpath.splitext(target)[1].lower()
        data = self.pkg.bytes(target)
        if ext in CONVERTIBLE:
            data, ext = self._convert(data), ".png"
            if data is None:
                self.hrefs[target] = None
                return None
        elif ext in UNSHOWN or ext not in SHOWN:
            self.hrefs[target] = None
            return None
        base = re.sub(r"[^A-Za-z0-9._-]+", "-", posixpath.splitext(posixpath.basename(target))[0]) or "image"
        name = base + ext
        n = 2
        while name in self.names and self.names[name] != target:
            name = f"{base}-{n}{ext}"
            n += 1
        self.names[name] = target
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / name).write_bytes(data)
        self.count += 1
        self.bytes += len(data)
        self.hrefs[target] = f"media/{name}"
        return self.hrefs[target]

    @staticmethod
    def _convert(data: bytes) -> Optional[bytes]:
        try:
            from PIL import Image
        except ImportError:
            return None
        try:
            buf = io.BytesIO()
            Image.open(io.BytesIO(data)).save(buf, "PNG")
            return buf.getvalue()
        except Exception:
            return None
