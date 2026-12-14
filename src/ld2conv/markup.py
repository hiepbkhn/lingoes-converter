"""Lingoes/LDF markup conversion.

LD2 definition fragments are not well-formed XML: they contain multiple
roots, Lingoes container tags, and sometimes CDATA. A tolerant tag-level
transformation is used instead of an XML parser.
"""

from __future__ import annotations

import html
import re
from typing import Match, Optional

_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)
_CDATA_START = "<![CDATA["
_IMG_RE = re.compile(r"<img\b[^>]*/?>", re.IGNORECASE | re.DOTALL)
_F_BOUNDARY_RE = re.compile(r"</F\s*>\s*<F\b[^>]*>", re.IGNORECASE)
_I_BOUNDARY_RE = re.compile(r"</I\s*>\s*<I\b[^>]*>", re.IGNORECASE)
_BREAK_RE = re.compile(r"<n\s*/>|<br\s*/?>", re.IGNORECASE)
_H_EMPTY_RE = re.compile(r"<H\b[^>]*/>", re.IGNORECASE)
_H_PAIR_RE = re.compile(r"<H\b[^>]*>(.*?)</H\s*>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]*>")
_SPACE_RE = re.compile(r"[ \f\v\u00a0]+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_NEWLINE_RE = re.compile(r"\r\n|\r")
_LIST_ITEM_RE = re.compile(r"</\s*ï\s*>", re.IGNORECASE)
_DANGEROUS_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)

_REF_PAIR_RE = re.compile(r"<ref\b[^>]*>(.*?)</ref\s*>", re.IGNORECASE | re.DOTALL)
_Y_PAIR_RE = re.compile(
    r"<Y\b[^>]*\bO\s*=\s*(?:\"([^\"]*)\"|'([^']*)')[^>]*>(.*?)</Y\s*>",
    re.IGNORECASE | re.DOTALL,
)
_ATTR_RE = re.compile(
    r"([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')"
)
_TAG_NAME_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z_][a-zA-Z0-9_:-]*)")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_SIMPLE_ALLOWED = {"b", "big", "i", "s", "sub", "sup", "small", "tt", "u"}
_COLOR_TAGS = {"U": "#c00000", "M": "#009900"}
_STYLE_TAGS = {"g": "b", "h": "i"}


def _decode(fragment: object, encoding: str) -> str:
    if isinstance(fragment, bytes):
        return fragment.decode(encoding)
    return str(fragment)


def _cdata_content(text: str) -> Optional[str]:
    if _CDATA_START not in text:
        return None
    match = _CDATA_RE.search(text)
    if match is None:
        return None
    return match.group(1)


def _strip_tags(text: str) -> str:
    return _TAG_RE.sub("", text)


def _clean_text(text: str) -> str:
    """Apply the final text-mode cleanup shared by markup and CDATA paths."""

    text = _NEWLINE_RE.sub("\n", text)
    text = _CTRL_RE.sub("", text)
    text = text.replace("\t", " ")
    text = _SPACE_RE.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def text_from_markup(text: str) -> str:
    """Convert one Lingoes markup fragment to plain text."""

    cdata = _cdata_content(text)
    if cdata is not None:
        return _clean_text(html.unescape(cdata))

    text = _IMG_RE.sub("", text)
    text = _F_BOUNDARY_RE.sub("\n", text)
    text = _I_BOUNDARY_RE.sub("\n", text)
    text = _LIST_ITEM_RE.sub("\n• ", text)
    text = _BREAK_RE.sub("\n", text)
    text = _H_EMPTY_RE.sub("", text)

    def phonetic(match: Match[str]) -> str:
        inner = _strip_tags(match.group(1)).strip()
        return "[{}] ".format(inner) if inner else ""

    text = _H_PAIR_RE.sub(phonetic, text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return _clean_text(text)


def ldf_to_text(fragment: object, encoding: str = "utf-8") -> str:
    """Decode and convert a definition fragment to plain text."""

    return text_from_markup(_decode(fragment, encoding))


# -- HTML mode -----------------------------------------------------------


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def _clean_html_text(text: str) -> str:
    text = _NEWLINE_RE.sub(" ", text)
    text = _CTRL_RE.sub("", text)
    text = _SPACE_RE.sub(" ", text)
    text = text.replace("\t", " ")
    return re.sub(r" {2,}", " ", text)


def _attrs(tag: str) -> dict:
    result = {}
    for match in _ATTR_RE.finditer(tag):
        name = match.group(1).lower()
        value = match.group(2) if match.group(2) is not None else match.group(3)
        result[name] = value
    return result


def _convert_tag(tag: str) -> str:
    """Return a whitelisted HTML tag, or an empty string."""

    match = _TAG_NAME_RE.match(tag)
    if match is None:
        return ""
    closing = bool(match.group(1))
    name = match.group(2)
    lower = name.lower()

    if lower in ("br", "hr"):
        return "<{}>".format(lower)

    if name in _COLOR_TAGS:
        return "</font>" if closing else '<font color="{}">'.format(
            _COLOR_TAGS[name]
        )

    if name in _STYLE_TAGS:
        mapped = _STYLE_TAGS[name]
        return "</{}>".format(mapped) if closing else "<{}>".format(mapped)

    if name in ("C", "F", "I", "N", "L"):
        return ""

    if lower in _SIMPLE_ALLOWED:
        return "</{}>".format(lower) if closing else "<{}>".format(lower)

    if lower == "font":
        if closing:
            return "</font>"
        color = _attrs(tag).get("color", "")
        if _COLOR_RE.match(color):
            return '<font color="{}">'.format(color)
        return "<font>"

    if lower == "a":
        if closing:
            return "</a>"
        href = _attrs(tag).get("href", "")
        if href.startswith("bword://"):
            return '<a href="{}">'.format(html.escape(href, quote=True))
        return "<a>"

    if lower == "span":
        if closing:
            return "</span>"
        if _attrs(tag).get("class", "").lower() == "phonetic":
            return '<span class="phonetic">'
        return "<span>"

    return ""


def _html_segment(text: str) -> str:
    return _escape(html.unescape(_clean_html_text(text)))


def html_from_markup(text: str) -> str:
    """Convert one Lingoes markup fragment to a conservative HTML subset."""

    cdata = _cdata_content(text)
    if cdata is not None:
        cleaned = _CTRL_RE.sub("", _NEWLINE_RE.sub("\n", cdata))
        cleaned = _SPACE_RE.sub(" ", cleaned.replace("\t", " "))
        lines = [line.strip() for line in cleaned.split("\n")]
        return "<br>".join(_escape(line) for line in lines if line)

    text = _DANGEROUS_RE.sub("", text)
    text = _IMG_RE.sub("", text)
    text = _F_BOUNDARY_RE.sub("<br>", text)
    text = _I_BOUNDARY_RE.sub("<br>", text)
    text = _LIST_ITEM_RE.sub("<br>• ", text)
    text = _BREAK_RE.sub("<br>", text)
    text = _H_EMPTY_RE.sub("", text)

    def phonetic(match: Match[str]) -> str:
        inner = _strip_tags(match.group(1)).strip()
        if not inner:
            return ""
        return '<span class="phonetic">[{}]</span> '.format(_escape(inner))

    text = _H_PAIR_RE.sub(phonetic, text)

    def reference(match: Match[str]) -> str:
        target = _strip_tags(match.group(1)).strip()
        if not target:
            return ""
        safe = html.escape(target, quote=True)
        return '<a href="bword://{}">{}</a>'.format(safe, _escape(target))

    text = _REF_PAIR_RE.sub(reference, text)

    def external(match: Match[str]) -> str:
        target = match.group(1) if match.group(1) is not None else match.group(2)
        label = match.group(3)
        label_text = _strip_tags(label).strip()
        if not target or not label_text:
            return _escape(label_text)
        return '<a href="bword://{}">{}</a>'.format(
            html.escape(target, quote=True), _escape(label_text)
        )

    text = _Y_PAIR_RE.sub(external, text)

    pieces = []
    last = 0
    for tag_match in _TAG_RE.finditer(text):
        pieces.append(_html_segment(text[last : tag_match.start()]))
        pieces.append(_convert_tag(tag_match.group(0)))
        last = tag_match.end()
    pieces.append(_html_segment(text[last:]))

    result = "".join(pieces)
    result = _CTRL_RE.sub("", result)
    result = re.sub(r"[ \t]{2,}", " ", result)
    return result.strip()


def ldf_to_html(fragment: object, encoding: str = "utf-8") -> str:
    """Decode and convert a definition fragment to StarDict-compatible HTML."""

    return html_from_markup(_decode(fragment, encoding))
