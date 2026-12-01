"""A small, safe HTML subset -> ReportLab flowables, for admin-replaceable order templates.

Why not a full HTML engine: WeasyPrint needs GTK/Pango (it crashed on Windows), and general HTML renderers fetch
external resources. Order templates are formal letters, so a documented subset is enough and keeps every platform
working with pure-Python dependencies.

Supported (see docs/TEMPLATES.md):
  blocks  h1 h2 h3 p div blockquote table/thead/tbody/tr/th/td ul ol li hr img br
  inline  b strong i em u small sup sub span a(br) — `a` renders its text only
  classes center right justify muted small signature page-break spacer plain (table without borders)
  attrs   table widths="20,30,50" (percent of the line); img width/height in mm; div.spacer height in mm
Everything else: unknown tags render their children; script/style/head/title content is dropped; no file, URL or
network access happens (only `data:image/png|jpeg;base64,...` images up to 1.5 MB are drawn).
"""

from __future__ import annotations

import base64
import binascii
import io
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

VOID = {"br", "hr", "img", "meta", "link", "input", "col"}
DROP = {"script", "style", "head", "title", "iframe", "object", "embed", "svg", "noscript"}
BLOCK = {
    "h1",
    "h2",
    "h3",
    "h4",
    "p",
    "div",
    "blockquote",
    "table",
    "ul",
    "ol",
    "hr",
    "img",
    "section",
    "header",
    "footer",
    "article",
    "body",
    "html",
}
MAX_IMAGE_BYTES = 1_500_000
_WS = re.compile(r"\s+")
_DATA_URI = re.compile(r"^data:image/(png|jpe?g);base64,(.+)$", re.IGNORECASE | re.DOTALL)


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.dropping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in DROP:
            self.dropping += 1
            return
        if self.dropping:
            return
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if (
            tag.lower() not in VOID
            and not self.dropping
            and len(self.stack) > 1
            and self.stack[-1].tag == tag.lower()
        ):
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in DROP:
            self.dropping = max(0, self.dropping - 1)
            return
        if self.dropping or tag in VOID:
            return
        for i in range(
            len(self.stack) - 1, 0, -1
        ):  # tolerate unclosed tags: pop up to the matching one
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        if not self.dropping and data:
            self.stack[-1].children.append(data)


def parse(html: str) -> Node:
    b = _TreeBuilder()
    b.feed(html)
    b.close()
    return b.root


# ------------------------------------------------------------------ styles


def letter_styles(regular: str, bold: str) -> dict[str, ParagraphStyle]:
    ink, heading, muted = (
        colors.HexColor("#2B2B2B"),
        colors.HexColor("#111111"),
        colors.HexColor("#8A8A8A"),
    )
    body = ParagraphStyle(
        "o_body", fontName=regular, fontSize=10, leading=14.5, textColor=ink, spaceAfter=2.2 * mm
    )
    return {
        "p": body,
        "h1": ParagraphStyle(
            "o_h1",
            parent=body,
            fontName=bold,
            fontSize=15,
            leading=19,
            textColor=heading,
            spaceBefore=1 * mm,
            spaceAfter=3 * mm,
        ),
        "h2": ParagraphStyle(
            "o_h2",
            parent=body,
            fontName=bold,
            fontSize=12,
            leading=16,
            textColor=heading,
            spaceBefore=3 * mm,
            spaceAfter=2 * mm,
        ),
        "h3": ParagraphStyle(
            "o_h3",
            parent=body,
            fontName=bold,
            fontSize=10.5,
            leading=14,
            textColor=heading,
            spaceBefore=2.5 * mm,
            spaceAfter=1.5 * mm,
        ),
        "td": ParagraphStyle("o_td", parent=body, fontSize=9, leading=12, spaceAfter=0),
        "th": ParagraphStyle(
            "o_th",
            parent=body,
            fontName=bold,
            fontSize=8,
            leading=10.5,
            textColor=muted,
            spaceAfter=0,
        ),
        "li": ParagraphStyle("o_li", parent=body, spaceAfter=1 * mm),
        "quote": ParagraphStyle("o_quote", parent=body, leftIndent=8 * mm, textColor=muted),
    }


_ALIGN = {"center": TA_CENTER, "right": TA_RIGHT, "justify": TA_JUSTIFY, "left": TA_LEFT}


def _aligned(style: ParagraphStyle, node: Node) -> ParagraphStyle:
    cls = node.classes
    align = next((_ALIGN[c] for c in ("center", "right", "justify", "left") if c in cls), None)
    style_attr = node.attrs.get("style", "")
    m = re.search(r"text-align\s*:\s*(left|right|center|justify)", style_attr)
    if m:
        align = _ALIGN[m.group(1)]
    small = "small" in cls
    muted = "muted" in cls
    if align is None and not small and not muted:
        return style
    return ParagraphStyle(
        f"{style.name}_{node.tag}_{align}_{small}_{muted}",
        parent=style,
        alignment=style.alignment if align is None else align,
        fontSize=style.fontSize * (0.85 if small else 1),
        leading=style.leading * (0.85 if small else 1),
        textColor=colors.HexColor("#8A8A8A") if muted else style.textColor,
    )


# ------------------------------------------------------------------ inline markup


def _inline(node: Node | str) -> str:
    """ReportLab paragraph markup for inline content (all text escaped)."""
    if isinstance(node, str):
        return escape(_WS.sub(" ", node))
    inner = "".join(_inline(c) for c in node.children)
    t = node.tag
    if t == "br":
        return "<br/>"
    if t in ("b", "strong"):
        return f"<b>{inner}</b>"
    if t in ("i", "em"):
        return f"<i>{inner}</i>"
    if t == "u":
        return f"<u>{inner}</u>"
    if t == "sup":
        return f"<super>{inner}</super>"
    if t == "sub":
        return f"<sub>{inner}</sub>"
    if t == "small" or "small" in node.classes:
        inner = f'<font size="8">{inner}</font>'
    if "muted" in node.classes:
        inner = f'<font color="#8A8A8A">{inner}</font>'
    if "red" in node.classes:
        inner = f'<font color="#C8102E">{inner}</font>'
    return inner


def _is_block(n: Node | str) -> bool:
    return isinstance(n, Node) and (
        n.tag in BLOCK or n.tag in ("li", "tr", "td", "th", "thead", "tbody")
    )


# ------------------------------------------------------------------ blocks


class Converter:
    def __init__(self, width: float, regular: str, bold: str) -> None:
        self.width = width
        self.s = letter_styles(regular, bold)

    def convert(self, html: str) -> list[Flowable]:
        return self._blocks(parse(html), self.s["p"])

    def _para(self, markup: str, style: ParagraphStyle) -> Paragraph | None:
        markup = markup.strip()
        if not markup or markup == "<br/>":
            return None
        return Paragraph(markup.removeprefix("<br/>"), style)

    def _blocks(self, node: Node, style: ParagraphStyle) -> list[Flowable]:
        """Children of a container: runs of inline content become one paragraph in the container's style."""
        out: list[Flowable] = []
        run: list[str] = []

        def flush() -> None:
            p = self._para("".join(run), style)
            if p is not None:
                out.append(p)
            run.clear()

        for c in node.children:
            if _is_block(c):
                flush()
                out.extend(self._block(c, style))  # type: ignore[arg-type]
            else:
                run.append(_inline(c))
        flush()
        return out

    def _block(self, n: Node, inherited: ParagraphStyle) -> list[Flowable]:
        """One block element. Paragraphs and plain containers inherit the enclosing container's alignment/size."""
        t = n.tag
        if t in ("h1", "h2", "h3", "h4"):
            p = self._para(_inline(n), _aligned(self.s["h3" if t == "h4" else t], n))
            return [p] if p else []
        if t == "p":
            base = (
                inherited
                if inherited.name.startswith(("o_body", "o_td", "o_li", "o_quote"))
                else self.s["p"]
            )
            p = self._para(_inline(n), _aligned(base, n))
            return [p] if p else []
        if t == "hr":
            return [
                HRFlowable(
                    width="100%",
                    thickness=0.6,
                    color=colors.HexColor("#DDDDDD"),
                    spaceBefore=2 * mm,
                    spaceAfter=3 * mm,
                )
            ]
        if t == "img":
            img = self._image(n)
            return [img] if img else []
        if t == "table":
            return [self._table(n), Spacer(1, 2.5 * mm)]
        if t in ("ul", "ol"):
            return [self._list(n)]
        if t == "blockquote":
            return self._blocks(n, self.s["quote"])
        if "page-break" in n.classes:
            return [PageBreak()]
        if "spacer" in n.classes:
            return [Spacer(1, _mm(n.attrs.get("height"), 8) * mm)]
        base = (
            inherited
            if inherited.name.startswith(("o_body", "o_td", "o_li", "o_quote"))
            else self.s["p"]
        )
        inner = self._blocks(n, _aligned(base, n))
        if "signature" in n.classes:  # keep the signature block together, pushed down a little
            return [Spacer(1, 10 * mm), KeepTogether(inner)]
        if "keep" in n.classes:
            return [KeepTogether(inner)]
        return inner

    def _list(self, n: Node) -> ListFlowable:
        items = []
        for li in (c for c in n.children if isinstance(c, Node) and c.tag == "li"):
            flows = self._blocks(li, self.s["li"]) or [Paragraph("", self.s["li"])]
            items.append(ListItem(flows, leftIndent=6 * mm))
        ordered = n.tag == "ol"
        return ListFlowable(
            items,
            bulletType="1" if ordered else "bullet",
            start="1" if ordered else None,
            leftIndent=6 * mm,
            bulletFontSize=8,
        )

    def _rows(self, n: Node) -> list[Node]:
        rows: list[Node] = []
        for c in n.children:
            if isinstance(c, Node):
                if c.tag == "tr":
                    rows.append(c)
                elif c.tag in ("thead", "tbody", "tfoot"):
                    rows.extend(self._rows(c))
        return rows

    def _table(self, n: Node) -> Table:
        rows = self._rows(n)
        data: list[list[Any]] = []
        header = False
        ncols = max(
            (
                len([c for c in r.children if isinstance(c, Node) and c.tag in ("td", "th")])
                for r in rows
            ),
            default=1,
        )
        for i, r in enumerate(rows):
            cells = [c for c in r.children if isinstance(c, Node) and c.tag in ("td", "th")]
            if i == 0 and cells and all(c.tag == "th" for c in cells):
                header = True
            row: list[Any] = []
            for c in cells:
                st = _aligned(self.s["th" if c.tag == "th" else "td"], c)
                flows = self._blocks(c, st)
                row.append(flows if len(flows) != 1 else flows[0])
            row += [""] * (ncols - len(row))
            data.append(row)
        if not data:
            data = [[""]]
        widths = _widths(n.attrs.get("widths", ""), ncols, self.width)
        plain = "plain" in n.classes
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        cmds: list[Any] = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0 if plain else 2 * mm),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm if plain else 2 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0.8 * mm if plain else 1.6 * mm),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8 * mm if plain else 1.6 * mm),
        ]
        if not plain:
            cmds.append(("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E8E8E8")))
            if header:
                cmds += [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F8F8F8")),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor("#DDDDDD")),
                ]
                if len(data) > 2:
                    cmds.append(
                        (
                            "ROWBACKGROUNDS",
                            (0, 1),
                            (-1, -1),
                            [colors.white, colors.HexColor("#F7F7F7")],
                        )
                    )
        t.setStyle(TableStyle(cmds))
        return t

    def _image(self, n: Node) -> Image | None:
        m = _DATA_URI.match(n.attrs.get("src", "").strip())
        if not m:
            return None  # external files and URLs are never loaded
        try:
            raw = base64.b64decode(m.group(2), validate=False)
        except (binascii.Error, ValueError):
            return None
        if len(raw) > MAX_IMAGE_BYTES:
            return None
        try:
            img = Image(
                io.BytesIO(raw),
                width=_mm(n.attrs.get("width"), 30) * mm,
                height=_mm(n.attrs.get("height"), 15) * mm,
            )
        except Exception:
            return None
        cls = n.classes
        img.hAlign = "CENTER" if "center" in cls else "RIGHT" if "right" in cls else "LEFT"
        return img


def _mm(value: str | None, default: float) -> float:
    try:
        v = float(str(value).lower().replace("mm", "").strip())
    except (TypeError, ValueError):
        return default
    return max(1.0, min(v, 280.0))


def _widths(spec: str, ncols: int, width: float) -> list[float] | None:
    try:
        parts = [float(x) for x in spec.split(",") if x.strip()]
    except ValueError:
        parts = []
    if len(parts) != ncols or sum(parts) <= 0:
        return None
    total = sum(parts)
    return [width * p / total for p in parts]
