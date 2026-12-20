"""Small runtime lookup for the three checked-in FreeDict StarDict archives.

The archives themselves are kept outside git. On first use, only the StarDict
index and dictionary payload are unpacked into the user's OS cache.
"""
from __future__ import annotations

import gzip
import html
from html.parser import HTMLParser
import os
from pathlib import Path
import platform
import re
import struct
import tarfile
import tempfile
import unicodedata
from typing import Iterable


ARCHIVE_DATE = "2025.11.23"
PAIRS = {"zho-rus": ("zho", "rus"), "rus-eng": ("rus", "eng"), "eng-rus": ("eng", "rus")}
_ALIASES = {
    "zh": "zho", "zho": "zho", "zh-cn": "zho", "chinese": "zho", "中文": "zho",
    "ru": "rus", "rus": "rus", "russian": "rus", "русский": "rus", "俄": "rus", "俄语": "rus",
    "en": "eng", "eng": "eng", "english": "eng", "英语": "eng", "英": "eng",
}
_TOKEN_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_traditional_converter = None
_converter_loaded = False


def _traditional(text: str) -> str:
    """Convert simplified Chinese to traditional with OpenCC when installed."""
    global _traditional_converter, _converter_loaded
    if not _converter_loaded:
        _converter_loaded = True
        try:
            from opencc import OpenCC
            _traditional_converter = OpenCC("s2t")
        except Exception:
            # Dictionary hints are optional; a missing converter must not break
            # translation or exact traditional-Chinese dictionary lookup.
            _traditional_converter = None
    if _traditional_converter is None:
        return text
    try:
        return _traditional_converter.convert(text)
    except Exception:
        return text


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.stack: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes = dict(attrs)
        style = attributes.get("style", "").replace(" ", "").casefold()
        gray_pronunciation = tag == "font" and (
            attributes.get("color", "").casefold() in {"gray", "grey", "#808080", "#999"}
            or "color:gray" in style or "color:grey" in style
        )
        self.stack.append((tag, gray_pronunciation))
        if gray_pronunciation:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            stacked_tag, skipped = self.stack[index]
            if stacked_tag == tag:
                del self.stack[index:]
                if skipped:
                    self.skip_depth = max(0, self.skip_depth - 1)
                break

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self.skip_depth == 0 and data.strip():
            self.parts.append(data.strip())


class _DivTexts(HTMLParser):
    """Collect dictionary translation cells while skipping grammar labels."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.cells: list[str] = []
        self.frames: list[dict[str, object]] = []
        self.stack: list[tuple[str, bool, bool]] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes = dict(attrs)
        grammar = "grammar" in attributes.get("class", "").casefold().split()
        is_div = tag == "div"
        gray = tag == "font" and (
            attributes.get("color", "").casefold() in {"gray", "grey", "#808080", "#999"}
            or "color:gray" in attributes.get("style", "").replace(" ", "").casefold()
            or "color:grey" in attributes.get("style", "").replace(" ", "").casefold()
        )
        skipped = grammar or gray
        self.stack.append((tag, is_div, skipped))
        if is_div:
            if self.frames:
                self.frames[-1]["has_child_div"] = True
            self.frames.append({"parts": [], "has_child_div": False})
        if skipped:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            stacked_tag, is_div, skipped = self.stack[index]
            if stacked_tag == tag:
                removed = self.stack[index:]
                del self.stack[index:]
                for _, removed_is_div, removed_skipped in reversed(removed):
                    if removed_skipped:
                        self.skip_depth = max(0, self.skip_depth - 1)
                    if removed_is_div and self.frames:
                        frame = self.frames.pop()
                        value = re.sub(r"\s+", " ", " ".join(frame["parts"])).strip()
                        if value and not frame["has_child_div"]:
                            self.cells.append(value)
                break

    def handle_data(self, data: str) -> None:
        if self.frames and self.skip_depth == 0 and data.strip():
            self.frames[-1]["parts"].append(data.strip())


def _plain_definition(raw: bytes) -> str:
    parser = _Text()
    try:
        parser.feed(raw.decode("utf-8", errors="replace"))
        text = " ".join(parser.parts)
    except Exception:
        text = html.unescape(raw.decode("utf-8", errors="replace"))
    text = re.sub(r"\s+", " ", text).strip()
    # StarDict markup can leave empty pronunciation delimiters after gray IPA
    # spans are discarded. Remove only leading punctuation/separator runs.
    return re.sub(r"^(?:\s*[/,、，;|]+\s*)+", "", text).strip()


def _compact_translation(raw: bytes, target: str, limit: int = 5) -> str:
    """Prefer target-script values in translation divs over long definitions."""
    parser = _DivTexts()
    try:
        parser.feed(raw.decode("utf-8", errors="replace"))
    except Exception:
        return _plain_definition(raw)
    pattern = r"[\u0400-\u052F\u0300-\u036F]+" if target == "rus" else r"[A-Za-z]+(?:['’\-][A-Za-z]+)*"
    first_value: dict[str, str] = {}
    counts: dict[str, int] = {}
    for cell in parser.cells:
        words = re.findall(pattern, cell)
        if not words:
            continue
        value = " ".join(words)
        if target == "rus":
            # FreeDict adds acute marks for pronunciation; omit them from
            # prompt hints while keeping the Cyrillic letters intact.
            value = value.replace("\u0301", "")
        canonical = "".join(
            char for char in unicodedata.normalize("NFD", value.casefold())
            if unicodedata.category(char) != "Mn"
        )
        first_value.setdefault(canonical, value)
        counts[canonical] = counts.get(canonical, 0) + 1
    order = {key: index for index, key in enumerate(first_value)}
    values = sorted(first_value, key=lambda key: (-counts[key], order[key]))
    candidates = [first_value[key] for key in values]
    # Keep prompt hints short even when callers use the API's default limit=5.
    return "; ".join(candidates[:min(limit, 3)]) if candidates else _plain_definition(raw)


def _cache_root() -> Path:
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Caches" / "translator" / "freedict"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "translator" / "freedict"


def _archive_dir() -> Path:
    return Path(os.environ.get("FREEDICT_DIR", Path(__file__).resolve().parent.parent))


def _find_member(tar: tarfile.TarFile, suffix: str) -> tarfile.TarInfo:
    found = [m for m in tar.getmembers() if m.isfile() and m.name.endswith(suffix)]
    if len(found) != 1:
        raise FileNotFoundError(f"expected one {suffix} in FreeDict archive; found {len(found)}")
    return found[0]


def _materialize(pair: str) -> tuple[Path, bytes]:
    archive = _archive_dir() / f"freedict-{pair}-{ARCHIVE_DATE}.stardict.tar.xz"
    if not archive.is_file():
        raise FileNotFoundError(f"FreeDict archive not found: {archive}")
    target_dir = _cache_root() / f"{pair}-{ARCHIVE_DATE}"
    dict_path = target_dir / f"{pair}.dict"
    idx_path = target_dir / f"{pair}.idx.gz"
    stamp = target_dir / "archive.size"
    expected_stamp = str(archive.stat().st_size)
    if not (dict_path.is_file() and idx_path.is_file() and stamp.is_file() and stamp.read_text() == expected_stamp):
        target_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:xz") as tar:
            dict_member = _find_member(tar, f"/{pair}.dict")
            idx_member = _find_member(tar, f"/{pair}.idx.gz")
            for member, destination in ((dict_member, dict_path), (idx_member, idx_path)):
                source = tar.extractfile(member)
                if source is None:
                    raise OSError(f"cannot read {member.name} from {archive.name}")
                fd, temporary = tempfile.mkstemp(prefix=destination.name, dir=target_dir)
                try:
                    with os.fdopen(fd, "wb") as out:
                        while chunk := source.read(1024 * 1024):
                            out.write(chunk)
                    os.replace(temporary, destination)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
        stamp.write_text(expected_stamp)
    return dict_path, gzip.decompress(idx_path.read_bytes())


def _parse_index(blob: bytes) -> dict[str, tuple[int, int, str]]:
    result: dict[str, tuple[int, int, str]] = {}
    pos = 0
    total = len(blob)
    while pos < total:
        end = blob.find(b"\0", pos)
        if end < 0 or end + 9 > total:
            raise ValueError("malformed StarDict index")
        headword = blob[pos:end].decode("utf-8", errors="replace")
        offset, size = struct.unpack_from(">II", blob, end + 1)
        result.setdefault(headword.casefold(), (offset, size, headword))
        pos = end + 9
    return result


class FreeDict:
    """Lazy reader for one language pair."""

    def __init__(self, pair: str):
        if pair not in PAIRS:
            raise ValueError(f"unsupported pair: {pair}")
        self.pair = pair
        self.dict_path, index_blob = _materialize(pair)
        self._index = _parse_index(index_blob)
        self._heads = set(self._index)

    @property
    def wordcount(self) -> int:
        return len(self._index)

    def lookup(self, term: str, limit: int = 5) -> dict[str, str] | None:
        normalized = term.casefold().strip()
        found = self._index.get(normalized)
        if not found and self.pair == "zho-rus":
            traditional = _traditional(term.strip()).casefold()
            found = self._index.get(traditional)
        if not found:
            return None
        offset, size, headword = found
        with self.dict_path.open("rb") as f:
            f.seek(offset)
            raw = f.read(size)
        target = PAIRS[self.pair][1]
        return {"term": headword, "definition": _compact_translation(raw, target, limit)}

    def match_text(self, text: str, max_terms: int = 8) -> list[tuple[str, str]]:
        """Find exact dictionary headwords in text; longer phrases win."""
        if max_terms <= 0 or not text.strip():
            return []
        source, _ = PAIRS[self.pair]
        candidates: list[tuple[int, int, int, str]] = []
        if source == "zho":
            for run in _CJK_RE.finditer(text):
                value = run.group().casefold()
                for start in range(len(value)):
                    stop = min(len(value), start + 24)
                    for end in range(stop, start, -1):
                        key = value[start:end]
                        if key in self._heads:
                            candidates.append((run.start() + start, -(end - start), end - start, key))
                            break
        else:
            tokens = list(_TOKEN_RE.finditer(text))
            for i, tok in enumerate(tokens):
                # Headword phrases up to six words, longest first.
                for j in range(min(len(tokens), i + 6), i, -1):
                    key = " ".join(m.group().casefold() for m in tokens[i:j])
                    if key in self._heads:
                        candidates.append((tok.start(), -(j - i), j - i, key))
                        break
        candidates.sort(key=lambda item: (item[0], item[1]))
        selected: list[tuple[str, str]] = []
        seen: set[str] = set()
        occupied_until = -1
        for start, _neg_length, token_length, key in candidates:
            if start < occupied_until or key in seen:
                continue
            item = self.lookup(key)
            if not item or not item["definition"]:
                continue
            selected.append((item["term"], item["definition"]))
            seen.add(key)
            # Character ranges are unavailable after candidate generation; token
            # length suppresses the common shorter-prefix overlap at same start.
            occupied_until = start + max(1, len(item["term"]))
            if len(selected) >= max_terms:
                break
        return selected


_instances: dict[str, FreeDict] = {}


def _lang(language: str) -> str:
    return _ALIASES.get(language.strip().casefold(), language.strip().casefold())


def lookup(direction: str, term: str, limit: int = 5) -> list[dict[str, str]]:
    """Look up an exact headword and return [{term, definition}, ...].

    ``direction`` is one of ``zho-rus``, ``rus-eng``, or ``eng-rus``.
    A StarDict entry can contain several senses; compact target-language
    candidates are kept to at most three. ``limit`` lets the caller request
    fewer candidates and retains the existing public API default of five.
    """
    pair = direction.strip().casefold()
    if pair not in PAIRS or limit <= 0 or not term.strip():
        return []
    if pair not in _instances:
        _instances[pair] = FreeDict(pair)
    result = _instances[pair].lookup(term, limit=limit)
    return [result] if result else []


def lookup_terms(direction: str, candidates: Iterable[str], max_terms: int = 8) -> list[dict[str, str]]:
    """Batch exact lookup of caller-selected tokens/phrases, preserving order."""
    pair = direction.strip().casefold()
    if pair not in PAIRS or max_terms <= 0:
        return []
    if pair not in _instances:
        _instances[pair] = FreeDict(pair)
    dictionary = _instances[pair]
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        result = dictionary.lookup(candidate)
        if result and result["definition"]:
            results.append({**result, "source_term": candidate})
            if len(results) >= max_terms:
                break
    return results
