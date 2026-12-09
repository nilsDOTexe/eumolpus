"""Fonts: CSS stacks with metric-compatible substitutes, weights from family names, and @font-face rules for
font files (supplied with --fonts or embedded in the deck)."""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# Fonts SlideSync's Docker image has (or that have a substitute there with the same widths, so line breaks match).
SUBSTITUTES = {
    "arial": "Liberation Sans", "helvetica": "Liberation Sans", "helvetica neue": "Liberation Sans",
    "arimo": "Liberation Sans", "liberation sans": "Liberation Sans",
    "times new roman": "Liberation Serif", "times": "Liberation Serif", "tinos": "Liberation Serif",
    "liberation serif": "Liberation Serif",
    "courier new": "Liberation Mono", "courier": "Liberation Mono", "cousine": "Liberation Mono",
    "liberation mono": "Liberation Mono",
    "calibri": "Carlito", "carlito": "Carlito", "cambria": "Caladea", "caladea": "Caladea",
    "dejavu sans": "DejaVu Sans", "dejavu serif": "DejaVu Serif", "noto sans": "Noto Sans",
    "noto serif": "Noto Serif",
}
# Close in look but not in width: line breaks may differ.
LOOKALIKES = {"calibri light": "Carlito", "segoe ui": "Noto Sans", "verdana": "DejaVu Sans",
              "tahoma": "DejaVu Sans", "aptos": "Noto Sans", "aptos display": "Noto Sans",
              "georgia": "DejaVu Serif", "garamond": "Liberation Serif", "book antiqua": "Liberation Serif",
              "consolas": "Liberation Mono", "lucida console": "Liberation Mono", "century gothic": "DejaVu Sans",
              "trebuchet ms": "DejaVu Sans", "franklin gothic": "Liberation Sans", "gill sans": "Liberation Sans"}
SERIF_HINTS = ("serif", "times", "roman", "garamond", "georgia", "cambria", "book", "antiqua", "minion", "palatino")
MONO_HINTS = ("mono", "courier", "consolas", "code")
WEIGHT_WORDS = [("extrabold", 800), ("ultrabold", 800), ("semibold", 600), ("demibold", 600), ("extralight", 200),
                ("ultralight", 200), ("hairline", 100), ("thin", 100), ("light", 300), ("medium", 500),
                ("black", 900), ("heavy", 900), ("bold", 700), ("book", 400), ("regular", 400)]
# Height of one line at 100 % line spacing, in em (ascent + descent PowerPoint lays out with).
# PowerPoint's single line spacing is 1.2 × the font size, whatever the font (LibreOffice does the same for
# PowerPoint files). Where the baseline sits in that line depends on the font's ascent and descent.
LINE = 1.2
# (ascent, descent) per em as the browser uses them (hhea), for the fonts SlideSync shows in place of others
METRICS = {"liberation sans": (0.905, 0.212), "liberation serif": (0.891, 0.216), "liberation mono": (0.833, 0.3),
           "carlito": (0.75, 0.25), "caladea": (0.95, 0.222), "dejavu sans": (0.928, 0.236),
           "dejavu serif": (0.939, 0.236), "noto sans": (1.069, 0.293), "noto serif": (1.069, 0.293)}
SYMBOL_FONTS = {"wingdings", "wingdings 2", "wingdings 3", "symbol", "webdings", "marlett"}


def split_weight(face: str) -> Tuple[str, int]:
    """'TWK Everett Medium' -> ('TWK Everett', 500)."""
    words = face.split()
    if len(words) > 1:
        last = words[-1].lower().replace("-", "")
        for w, val in WEIGHT_WORDS:
            if last == w:
                return " ".join(words[:-1]), val
    return face, 400


def generic(face: str) -> str:
    f = face.lower()
    if any(h in f for h in MONO_HINTS):
        return "monospace"
    if any(h in f for h in SERIF_HINTS) and "sans" not in f:
        return "serif"
    return "sans-serif"


@dataclass
class FontFile:
    family: str
    weight: int
    italic: bool
    href: str
    metrics: Optional[Tuple[float, float]] = None  # (ascent, descent) per em


@dataclass
class FontBook:
    """Collects every font a deck uses and the font files that came with it."""
    files: List[FontFile] = field(default_factory=list)
    used: Dict[str, Set[Tuple[int, bool]]] = field(default_factory=dict)

    def families_with_files(self) -> Set[str]:
        return {f.family.lower() for f in self.files}

    def stand_in(self, face: str) -> str:
        """The font SlideSync shows for a typeface it has no file for."""
        base = split_weight(face)[0]
        return SUBSTITUTES.get(face.lower()) or SUBSTITUTES.get(base.lower()) or LOOKALIKES.get(face.lower()) or \
            LOOKALIKES.get(base.lower()) or \
            {"serif": "Liberation Serif", "monospace": "Liberation Mono"}.get(generic(face), "Liberation Sans")

    def metrics(self, face: Optional[str]) -> Tuple[float, float]:
        """(ascent, descent) per em of the font the browser will draw for a typeface."""
        face = (face or "").strip()
        base = split_weight(face)[0]
        for name in (face.lower(), base.lower()):
            for f in self.files:
                if f.family.lower() == name and f.metrics:
                    return f.metrics
        return METRICS.get(self.stand_in(face).lower(), METRICS["liberation sans"])

    def use(self, face: str, bold: bool, italic: bool) -> Tuple[int, str]:
        """(font-weight, CSS font-family stack) for a typeface name from the deck."""
        face = (face or "Calibri").strip()
        base, weight = split_weight(face)
        self.used.setdefault(face, set()).add((700 if bold else weight, italic))
        names = [face]
        if base != face:
            names.append(base)
        sub = self.stand_in(face)
        if sub not in names:
            names.append(sub)
        # single quotes: the stack goes into style="…" attributes; a name can't break out of the quotes
        stack = ", ".join("'" + re.sub(r"[\\'\"<>;{}]", "", n) + "'" for n in names) + ", " + generic(face)
        return weight, stack

    def report(self) -> List[str]:
        """One line per font: whether SlideSync can show it exactly."""
        lines = []
        have = self.families_with_files()
        for face in sorted(self.used):
            low = face.lower()
            base = split_weight(face)[0].lower()
            if low in SYMBOL_FONTS:
                continue
            if low in have or base in have:
                lines.append(f"{face}: font file included, shown exactly.")
            elif low in SUBSTITUTES or base in SUBSTITUTES:
                sub = SUBSTITUTES.get(low) or SUBSTITUTES[base]
                same = sub.lower() == low
                lines.append(f"{face}: " + ("available in SlideSync." if same else
                                            f"shown as {sub}, which has the same widths: line breaks match."))
            else:
                sub = LOOKALIKES.get(low) or LOOKALIKES.get(base) or \
                    {"serif": "Liberation Serif", "monospace": "Liberation Mono"}.get(generic(face), "Liberation Sans")
                lines.append(f"{face}: NOT AVAILABLE in SlideSync, shown as {sub}. Letters look different and line "
                             "breaks may move. For an exact match the font must be installed where SlideSync renders "
                             "(its fonts folder), or its files given with --fonts.")
        return lines

    def css(self) -> str:
        rules = []
        for f in self.files:
            fmt = {"ttf": "truetype", "otf": "opentype", "woff": "woff", "woff2": "woff2"}.get(
                f.href.rsplit(".", 1)[-1].lower(), "truetype")
            fam = re.sub(r"[\\'\"<>;{}]", "", f.family)
            rules.append(f'@font-face{{font-family:"{fam}";src:url("{f.href}") format("{fmt}");'
                         f'font-weight:{f.weight};font-style:{"italic" if f.italic else "normal"}}}')
        return "\n".join(rules)


# --- reading font files ---------------------------------------------------------------------------------

def _tables(data: bytes) -> Dict[str, bytes]:
    """Tables of a TrueType/OpenType or WOFF font."""
    out = {}
    if data[:4] == b"wOFF":
        num = struct.unpack(">H", data[12:14])[0]
        for i in range(num):
            tag, off, clen, olen, _ = struct.unpack(">4sLLLL", data[44 + 20 * i: 64 + 20 * i])
            raw = data[off:off + clen]
            out[tag.decode("latin-1")] = zlib.decompress(raw) if clen < olen else raw
        return out
    num = struct.unpack(">H", data[4:6])[0]
    for i in range(num):
        tag, _, off, length = struct.unpack(">4sLLL", data[12 + 16 * i: 28 + 16 * i])
        out[tag.decode("latin-1")] = data[off:off + length]
    return out


def font_names(data: bytes) -> Optional[Tuple[str, str, int, bool, bool]]:
    """(legacy family, typographic family, weight class, italic, bold in the legacy family) or None."""
    if data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"wOFF"):
        return None
    try:
        t = _tables(data)
        name = t["name"]
        count, start = struct.unpack(">HH", name[2:6])
        names: Dict[int, str] = {}
        for i in range(count):
            pid, eid, lid, nid, length, off = struct.unpack(">HHHHHH", name[6 + 12 * i: 18 + 12 * i])
            raw = name[start + off: start + off + length]
            if pid == 3 and nid in (1, 2, 16, 17) and (lid == 0x409 or nid not in names):
                names[nid] = raw.decode("utf-16-be", "replace")
            elif pid == 1 and nid in (1, 2, 16, 17) and nid not in names:
                names[nid] = raw.decode("mac-roman", "replace")
        weight, italic = 400, False
        if "OS/2" in t and len(t["OS/2"]) >= 64:
            weight = struct.unpack(">H", t["OS/2"][4:6])[0]
            italic = bool(struct.unpack(">H", t["OS/2"][62:64])[0] & 1)
        legacy = names.get(1) or ""
        typo = names.get(16) or legacy
        if not legacy:
            return None
        sub = (names.get(2) or "").lower()
        return legacy, typo, weight, italic or "italic" in sub, "bold" in sub
    except (KeyError, struct.error, zlib.error, IndexError):
        return None


def font_metrics(data: bytes) -> Optional[Tuple[float, float]]:
    """(ascent, descent) per em the way browsers read them: hhea, or OS/2 typo when the font asks for that."""
    try:
        t = _tables(data)
        upm = struct.unpack(">H", t["head"][18:20])[0]
        asc, desc = struct.unpack(">hh", t["hhea"][4:8])
        os2 = t.get("OS/2")
        if os2 is not None and len(os2) >= 74 and struct.unpack(">H", os2[62:64])[0] & 0x80:
            asc, desc = struct.unpack(">hh", os2[68:72])
        if not upm or asc <= 0:
            return None
        return asc / upm, -desc / upm
    except (KeyError, struct.error, zlib.error, IndexError):
        return None


def eot_to_sfnt(data: bytes) -> Optional[bytes]:
    """The font inside an Embedded OpenType (.fntdata) file, if it isn't MTX-compressed."""
    if data[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        return data
    try:
        eot_size, font_size, version, flags = struct.unpack("<LLLL", data[:16])
        if version not in (0x00010000, 0x00020001, 0x00020002) or eot_size != len(data):
            return None
        if flags & 0x4:  # TTEMBED_TTCOMPRESSED: MicroType Express
            return None
        font = data[eot_size - font_size:]
        if flags & 0x10000000:  # XOR-obfuscated
            font = bytes(b ^ 0x50 for b in font)
        return font if font[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"true") else None
    except struct.error:
        return None


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-") or "font"


def add_font_file(book: FontBook, data: bytes, out_dir: Path, stem_hint: str, ext: str) -> Optional[str]:
    """Copy a font into out_dir (media/fonts) and register its @font-face rules; returns the family."""
    info = font_names(data)
    if info is None:
        return None
    legacy, typo, weight, italic, legacy_bold = info
    name = safe_name(f"{stem_hint}") + "." + ext
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / name
    i = 2
    while target.exists() and target.read_bytes() != data:
        target = out_dir / f"{safe_name(stem_hint)}-{i}.{ext}"
        i += 1
    target.write_bytes(data)
    href = f"media/fonts/{target.name}"
    # The deck may name it by its legacy family ("TWK Everett Medium", regular/bold) or its typographic one.
    metrics = font_metrics(data)
    book.files.append(FontFile(legacy, weight if legacy == typo else (700 if legacy_bold else 400), italic, href,
                               metrics))
    if typo != legacy:
        book.files.append(FontFile(typo, weight, italic, href, metrics))
    return legacy


def add_font_dir(book: FontBook, folder: Path, out_dir: Path) -> List[str]:
    added = []
    for f in sorted(Path(folder).rglob("*")):
        ext = f.suffix.lower().lstrip(".")
        if f.is_file() and ext in ("ttf", "otf", "woff"):
            fam = add_font_file(book, f.read_bytes(), out_dir, f.stem, ext)
            if fam:
                added.append(fam)
        elif f.is_file() and ext == "woff2":
            added.append(f"{f.name} (WOFF2 can't be read here; use the .ttf or .otf file)")
    return added
