"""Visuals & Triggers engine: spoken flowcharts, tables, and pie charts with Mermaid, Markdown, ASCII, TSV, and solid-color PNG export."""

from __future__ import annotations

import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from theme import (
    ACCENT,
    ACCENT_DEEP,
    BG_CARD,
    BG_PRIMARY,
    BG_SECONDARY,
    BORDER_EMERALD,
    BORDER_SUBTLE,
    CHART_PALETTE,
    TEXT_ON_ACCENT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    get_exports_dir,
    get_pil_font_path,
)

# --- Strict spoken trigger patterns (tolerates natural phrasing & Whisper variants) ---
FLOWCHART_TRIGGERS = [
    r"\bmake a flow ?chart\b",
    r"\bdraw a flow ?chart\b",
    r"\bcreate a flow ?chart\b",
    r"\bflow ?chart of\b",
    r"\bflow ?chart\b",
    r"\bflow ?diagram\b",
    r"\bstep[- ]by[- ]step (?:diagram|flow|chart)\b",
    r"\bprocess diagram\b",
]

TABLE_TRIGGERS = [
    r"\bmake a table\b",
    r"\bcreate a table\b",
    r"\bput this in a table\b",
    r"\bput this in rows and columns\b",
    r"\bcompare .+ in a table\b",
    r"\bas a table\b",
    r"\btable please\b",
    r"\bcolumns are\b",
    r"\bin rows and columns\b",
]

TABLE_UPDATE_TRIGGERS = [
    r"\badd a row\b",
    r"\badd row\b",
    r"\bchange column\b",
    r"\bupdate column\b",
    r"\brename column\b",
    r"\badd a column\b",
]

PIE_TRIGGERS = [
    r"\bmake a pie ?chart\b",
    r"\bcreate a pie ?chart\b",
    r"\bdraw a pie ?chart\b",
    r"\bpie ?chart of\b",
    r"\bpie ?chart\b",
    r"\bbreakdown by percentage\b",
    r"\bpercentage breakdown\b",
    r"\bshare of\b",
]

_WORD_NUMS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "half": 50, "quarter": 25,
}


def _normalize_word_numbers(text: str) -> str:
    """Convert spoken number words ('fifty percent', 'twenty five', 'half', 'quarter') to digits."""
    s = text or ""
    s = re.sub(r"\bpercent\b", "%", s, flags=re.IGNORECASE)
    # Compound tens + ones: "twenty five" -> "25"
    tens = r"(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    ones = r"(one|two|three|four|five|six|seven|eight|nine)"
    s = re.sub(
        rf"\b{tens}[\s-]+{ones}\b",
        lambda m: str(_WORD_NUMS[m.group(1).lower()] + _WORD_NUMS[m.group(2).lower()]),
        s,
        flags=re.IGNORECASE,
    )
    for word, val in _WORD_NUMS.items():
        s = re.sub(rf"\b{word}\b", str(val), s, flags=re.IGNORECASE)
    return s


def detect_visual_trigger(text: str, has_existing_table: bool = False) -> str | None:
    """Strictly detect whether spoken text explicitly requests a flowchart, table, table_update, or pie chart."""
    low = (text or "").lower().strip()
    if not low:
        return None

    for pat in PIE_TRIGGERS:
        if re.search(pat, low):
            return "pie"

    for pat in FLOWCHART_TRIGGERS:
        if re.search(pat, low):
            return "flowchart"

    if has_existing_table:
        for pat in TABLE_UPDATE_TRIGGERS:
            if re.search(pat, low):
                return "table_update"

    for pat in TABLE_TRIGGERS:
        if re.search(pat, low):
            return "table"

    return None


def strip_trigger_phrases(text: str) -> str:
    cleaned = text or ""
    for pat in FLOWCHART_TRIGGERS + TABLE_TRIGGERS + PIE_TRIGGERS:
        cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(end flowchart|end table|end pie chart|done)\b\.?$", "", cleaned.strip(), flags=re.IGNORECASE)
    return cleaned.strip(" ,:.-")


def _has_numbers(text: str) -> bool:
    return bool(re.search(r"\b\d+(?:\.\d+)?\s*%?", text or ""))


# --- Local deterministic parsers (fallback when LLM unavailable or offline) ---
def parse_flowchart_local(text: str) -> dict[str, Any]:
    body = strip_trigger_phrases(text)
    if not body:
        body = "Start -> Process -> Done"
    # Split by explicit connectors, punctuation, or commas (when list-style)
    parts = re.split(
        r"\s*(?:->|-->|=>|, then | then | next | after that |;|\n|\.\s+)\s*",
        body,
        flags=re.IGNORECASE,
    )
    if len(parts) == 1 and "," in body:
        parts = [p.strip() for p in body.split(",")]
    # Also support "step one ... step two ..." spoken flowcharts
    if len(parts) == 1 and re.search(r"\bstep\s+(?:1|one|2|two)\b", body, re.IGNORECASE):
        parts = re.split(r"\bstep\s+(?:1|2|3|4|5|6|7|8|9|10|one|two|three|four|five|six|seven|eight|nine|ten)\b[:,\s]*", body, flags=re.IGNORECASE)
    steps = [p.strip(" .:") for p in parts if p.strip(" .:")]
    if not steps:
        steps = [body[:42]]
    steps = steps[:10]

    nodes = []
    edges = []
    for i, label in enumerate(steps):
        nid = chr(ord("A") + i)
        if i == 0:
            kind = "start"
        elif i == len(steps) - 1:
            kind = "end"
        elif "?" in label or label.lower().startswith(("if ", "check ", "is ")):
            kind = "decision"
        else:
            kind = "process"
        nodes.append({"id": nid, "label": label[:44], "kind": kind})
        if i > 0:
            edges.append({"from": chr(ord("A") + i - 1), "to": nid, "label": ""})

    return {"type": "flowchart", "title": "Flowchart", "nodes": nodes, "edges": edges}


def parse_table_local(text: str, existing_table: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = text or ""
    low = raw.lower()

    # Handle incremental update on existing table
    if existing_table and any(re.search(p, low) for p in TABLE_UPDATE_TRIGGERS):
        headers = list(existing_table.get("headers", ["Item", "Details"]))
        rows = [list(r) for r in existing_table.get("rows", [])]

        col_match = re.search(r"(?:change|update|rename)\s+column\s+(\d+)\s+(?:to|as)\s+(.+)", raw, re.IGNORECASE)
        if col_match:
            cidx = max(0, int(col_match.group(1)) - 1)
            new_name = col_match.group(2).strip(" .")
            if cidx < len(headers):
                headers[cidx] = new_name
            return {"type": "table", "title": existing_table.get("title", "Table"), "headers": headers, "rows": rows}

        add_col = re.search(r"add\s+(?:a\s+)?column\s+(?:called\s+|named\s+)?(.+)", raw, re.IGNORECASE)
        if add_col:
            headers.append(add_col.group(1).strip(" ."))
            for r in rows:
                r.append("-")
            return {"type": "table", "title": existing_table.get("title", "Table"), "headers": headers, "rows": rows}

        add_row = re.search(r"add\s+(?:a\s+)?row\s*[:\-]?\s*(.+)", raw, re.IGNORECASE)
        if add_row:
            vals = [v.strip(" .") for v in re.split(r"[,;|]|\band\b", add_row.group(1)) if v.strip(" .")]
            while len(vals) < len(headers):
                vals.append("-")
            rows.append(vals[: len(headers)])
            return {"type": "table", "title": existing_table.get("title", "Table"), "headers": headers, "rows": rows}

    body = strip_trigger_phrases(raw)
    # Try "columns are A, B, C rows are x, y, z" against raw (before stripping "columns are")
    col_row = re.search(r"columns?\s+(?:are|:)\s*(.+?)\s*rows?\s+(?:are|:)\s*(.+)", raw, re.IGNORECASE)
    if col_row:
        headers = [h.strip(" .") for h in re.split(r"[,;|]", col_row.group(1)) if h.strip(" .")]
        row_chunks = [rc.strip(" .") for rc in re.split(r"[;\n]|\band\s+(?=[A-Za-z0-9]+,)", col_row.group(2)) if rc.strip(" .")]
        rows = []
        for rc in row_chunks:
            vals = [v.strip() for v in re.split(r"[,|]", rc)]
            while len(vals) < len(headers):
                vals.append("-")
            rows.append(vals[: len(headers)])
        if headers:
            return {"type": "table", "title": "Table", "headers": headers, "rows": rows or [["-" for _ in headers]]}

    # Try pipe/semicolon rows
    lines = [ln.strip() for ln in re.split(r"[;\n]", body) if ln.strip()]
    if len(lines) >= 2 and all("," in ln or "|" in ln for ln in lines[:2]):
        parsed = [[c.strip() for c in re.split(r"[|,]", ln)] for ln in lines]
        width = max(len(r) for r in parsed)
        headers = parsed[0] + [f"Col {i+1}" for i in range(len(parsed[0]), width)]
        rows = [r + ["-"] * (width - len(r)) for r in parsed[1:]]
        return {"type": "table", "title": "Table", "headers": headers, "rows": rows}

    # Try "compare X and Y"
    cmp_m = re.search(r"compare\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+)", raw, re.IGNORECASE)
    if cmp_m:
        a = strip_trigger_phrases(cmp_m.group(1)).strip(" ,.")
        b = strip_trigger_phrases(cmp_m.group(2)).strip(" ,.")
        return {
            "type": "table",
            "title": f"{a} vs {b}",
            "headers": ["Attribute", a or "Option A", b or "Option B"],
            "rows": [
                ["Overview", "-", "-"],
                ["Pros", "-", "-"],
                ["Cons", "-", "-"],
            ],
        }

    # Generic fallback table from comma items
    items = [p.strip(" .") for p in re.split(r"[,;]", body) if p.strip(" .")]
    if not items:
        items = ["Item 1", "Item 2"]
    return {
        "type": "table",
        "title": "Table",
        "headers": ["Item", "Notes"],
        "rows": [[it, "-"] for it in items[:10]],
    }


def parse_pie_local(text: str) -> dict[str, Any]:
    body = _normalize_word_numbers(strip_trigger_phrases(text))
    if not _has_numbers(body):
        return {"error": "no_numbers"}

    slices: list[dict[str, Any]] = []
    # Match "Label 40%" or "40% Label" or "Label: 40"
    patterns = [
        r"([A-Za-z][A-Za-z0-9 &/\-]{0,28}?)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%?",
        r"(\d+(?:\.\d+)?)\s*%?\s+([A-Za-z][A-Za-z0-9 &/\-]{0,28})",
    ]
    used_spans: list[tuple[int, int]] = []
    for pat_idx, pat in enumerate(patterns):
        for m in re.finditer(pat, body):
            if any(not (m.end() <= s or m.start() >= e) for s, e in used_spans):
                continue
            if pat_idx == 0:
                label, val_str = m.group(1), m.group(2)
            else:
                val_str, label = m.group(1), m.group(2)
            label = re.sub(r"^(?:and|with|is|are|at|of)\s+", "", label.strip(" ,.:-"), flags=re.IGNORECASE)
            label = re.sub(r"\s+(?:and|with|is|are|at|of)$", "", label, flags=re.IGNORECASE).strip(" ,.:-")
            if not label:
                continue
            try:
                val = float(val_str)
            except ValueError:
                continue
            if val <= 0:
                continue
            used_spans.append((m.start(), m.end()))
            slices.append({"label": label.title()[:28], "value": val, "estimated": False})
        if slices:
            break

    if not slices:
        return {"error": "no_numbers"}
    return {"type": "pie", "title": "Breakdown", "slices": slices[:8]}


# --- Code / text formatters ---
def to_mermaid_flowchart(spec: dict[str, Any]) -> str:
    nodes = spec.get("nodes", [])
    edges = spec.get("edges", [])
    lines = ["```mermaid", "flowchart TD"]
    for n in nodes:
        nid = re.sub(r"[^A-Za-z0-9_]", "", str(n.get("id", "N"))) or "N"
        lbl = str(n.get("label", "")).replace('"', "'")
        kind = str(n.get("kind", "process")).lower()
        if kind in ("start", "end"):
            lines.append(f'    {nid}(["{lbl}"])')
        elif kind == "decision":
            lines.append(f'    {nid}{{"{lbl}"}}')
        else:
            lines.append(f'    {nid}["{lbl}"]')
    for e in edges:
        src = re.sub(r"[^A-Za-z0-9_]", "", str(e.get("from", "")))
        dst = re.sub(r"[^A-Za-z0-9_]", "", str(e.get("to", "")))
        elbl = str(e.get("label", "")).strip()
        if src and dst:
            if elbl:
                lines.append(f'    {src} -->|"{elbl}"| {dst}')
            else:
                lines.append(f"    {src} --> {dst}")
    lines.append("```")
    return "\n".join(lines)


def to_ascii_flowchart(spec: dict[str, Any]) -> str:
    nodes = spec.get("nodes", [])
    if not nodes:
        return ""
    blocks = []
    for i, n in enumerate(nodes):
        lbl = str(n.get("label", "")).strip()
        pad = f"  {lbl}  "
        border = "+" + "-" * len(pad) + "+"
        blocks.append(f"{border}\n|{pad}|\n{border}")
        if i < len(nodes) - 1:
            center = " " * (len(pad) // 2 + 1)
            blocks.append(f"{center}|\n{center}v")
    return "\n".join(blocks)


def to_markdown_table(spec: dict[str, Any]) -> str:
    headers = [str(h) for h in spec.get("headers", [])]
    rows = [[str(c) for c in r] for r in spec.get("rows", [])]
    if not headers:
        return ""
    sep = ["---" for _ in headers]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for r in rows:
        padded = r + [""] * (len(headers) - len(r))
        lines.append("| " + " | ".join(padded[: len(headers)]) + " |")
    return "\n".join(lines)


def to_tsv_table(spec: dict[str, Any]) -> str:
    headers = [str(h) for h in spec.get("headers", [])]
    rows = [[str(c) for c in r] for r in spec.get("rows", [])]
    lines = ["\t".join(headers)]
    for r in rows:
        padded = r + [""] * (len(headers) - len(r))
        lines.append("\t".join(padded[: len(headers)]))
    return "\n".join(lines)


def to_mermaid_pie(spec: dict[str, Any]) -> str:
    title = str(spec.get("title", "Breakdown")).replace('"', "'")
    slices = spec.get("slices", [])
    lines = ["```mermaid", f'pie title {title}']
    for s in slices:
        lbl = str(s.get("label", "Item")).replace('"', "'")
        if s.get("estimated"):
            lbl += " [estimated]"
        val = float(s.get("value", 0))
        val_fmt = int(val) if val.is_integer() else round(val, 2)
        lines.append(f'    "{lbl}" : {val_fmt}')
    lines.append("```")
    return "\n".join(lines)


def to_pie_summary(spec: dict[str, Any]) -> str:
    title = str(spec.get("title", "Breakdown"))
    slices = spec.get("slices", [])
    total = sum(max(0.0, float(s.get("value", 0))) for s in slices) or 1.0
    parts = []
    for s in slices:
        val = max(0.0, float(s.get("value", 0)))
        pct = (val / total) * 100.0
        lbl = str(s.get("label", "Item"))
        if s.get("estimated"):
            lbl += " [est]"
        parts.append(f"{lbl}: {pct:.1f}%")
    return f"{title} — " + ", ".join(parts)


# --- Solid-color PNG renderers (zero gradients) ---
def _load_pil_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = get_pil_font_path(mono=False, bold=bold)
    if fp:
        try:
            return ImageFont.truetype(fp, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def render_flowchart_png(spec: dict[str, Any], out_path: Path | None = None) -> Path:
    nodes = spec.get("nodes", [])
    title = str(spec.get("title", "Flowchart"))
    font_title = _load_pil_font(22, bold=True)
    font_node = _load_pil_font(16, bold=True)
    font_small = _load_pil_font(13, bold=False)

    box_w = 380
    box_h = 58
    gap = 42
    pad_x = 60
    top_y = 84
    width = box_w + pad_x * 2
    height = top_y + len(nodes) * box_h + max(0, len(nodes) - 1) * gap + 56

    img = Image.new("RGB", (width, height), BG_PRIMARY)
    draw = ImageDraw.Draw(img)

    # Top title bar accent
    draw.rectangle([0, 0, width, 4], fill=ACCENT)
    draw.text((pad_x, 26), title, fill=TEXT_PRIMARY, font=font_title)
    draw.text((pad_x, 54), "clango flowchart · by Yajat Bhavsar", fill=TEXT_SECONDARY, font=font_small)

    cx = width // 2
    y = top_y
    for i, n in enumerate(nodes):
        lbl = str(n.get("label", "")).strip()
        kind = str(n.get("kind", "process")).lower()
        x0 = cx - box_w // 2
        x1 = cx + box_w // 2
        y0 = y
        y1 = y + box_h

        if kind in ("start", "end"):
            fill = ACCENT_DEEP
            outline = ACCENT
            radius = 28
        elif kind == "decision":
            fill = BG_SECONDARY
            outline = BORDER_EMERALD
            radius = 8
        else:
            fill = BG_CARD
            outline = BORDER_SUBTLE
            radius = 10

        draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=2)
        bbox = draw.textbbox((0, 0), lbl, font=font_node)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text((cx - tw // 2, y0 + (box_h - th) // 2 - 2), lbl, fill=TEXT_PRIMARY, font=font_node)

        if i < len(nodes) - 1:
            ay0 = y1 + 2
            ay1 = y1 + gap - 4
            draw.line([(cx, ay0), (cx, ay1)], fill=ACCENT, width=3)
            draw.polygon([(cx - 8, ay1 - 8), (cx + 8, ay1 - 8), (cx, ay1 + 2)], fill=ACCENT)

        y += box_h + gap

    if out_path is None:
        out_path = get_exports_dir() / f"flowchart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    img.save(out_path, "PNG")
    return out_path


def render_table_png(spec: dict[str, Any], out_path: Path | None = None) -> Path:
    headers = [str(h) for h in spec.get("headers", [])]
    rows = [[str(c) for c in r] for r in spec.get("rows", [])]
    title = str(spec.get("title", "Table"))

    font_title = _load_pil_font(22, bold=True)
    font_hdr = _load_pil_font(15, bold=True)
    font_cell = _load_pil_font(14, bold=False)
    font_small = _load_pil_font(13, bold=False)

    tmp = Image.new("RGB", (10, 10))
    tdraw = ImageDraw.Draw(tmp)
    col_widths = []
    for c in range(len(headers)):
        max_w = tdraw.textbbox((0, 0), headers[c], font=font_hdr)[2]
        for r in rows:
            if c < len(r):
                max_w = max(max_w, tdraw.textbbox((0, 0), r[c], font=font_cell)[2])
        col_widths.append(max(120, min(320, max_w + 36)))

    pad_x = 40
    top_y = 86
    row_h = 44
    table_w = sum(col_widths)
    width = max(540, table_w + pad_x * 2)
    height = top_y + (len(rows) + 1) * row_h + 44

    img = Image.new("RGB", (width, height), BG_PRIMARY)
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, width, 4], fill=ACCENT)
    draw.text((pad_x, 26), title, fill=TEXT_PRIMARY, font=font_title)
    draw.text((pad_x, 54), "clango table · by Yajat Bhavsar", fill=TEXT_SECONDARY, font=font_small)

    # Header row
    x = pad_x
    draw.rectangle([pad_x, top_y, pad_x + table_w, top_y + row_h], fill=ACCENT_DEEP, outline=BORDER_EMERALD, width=1)
    for c, h in enumerate(headers):
        draw.text((x + 16, top_y + 12), h, fill=TEXT_PRIMARY, font=font_hdr)
        x += col_widths[c]
        if c < len(headers) - 1:
            draw.line([(x, top_y), (x, top_y + row_h)], fill=BORDER_EMERALD, width=1)

    # Data rows
    y = top_y + row_h
    for ridx, r in enumerate(rows):
        bg = BG_CARD if ridx % 2 == 0 else BG_SECONDARY
        draw.rectangle([pad_x, y, pad_x + table_w, y + row_h], fill=bg, outline=BORDER_SUBTLE, width=1)
        x = pad_x
        for c in range(len(headers)):
            val = r[c] if c < len(r) else ""
            draw.text((x + 16, y + 13), val[:40], fill=TEXT_PRIMARY, font=font_cell)
            x += col_widths[c]
            if c < len(headers) - 1:
                draw.line([(x, y), (x, y + row_h)], fill=BORDER_SUBTLE, width=1)
        y += row_h

    if out_path is None:
        out_path = get_exports_dir() / f"table_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    img.save(out_path, "PNG")
    return out_path


def render_pie_png(spec: dict[str, Any], out_path: Path | None = None) -> Path:
    title = str(spec.get("title", "Breakdown"))
    slices = spec.get("slices", [])
    total = sum(max(0.0, float(s.get("value", 0))) for s in slices) or 1.0

    font_title = _load_pil_font(22, bold=True)
    font_lbl = _load_pil_font(15, bold=False)
    font_bold = _load_pil_font(15, bold=True)
    font_small = _load_pil_font(13, bold=False)

    width = 760
    height = max(440, 130 + len(slices) * 44)
    img = Image.new("RGB", (width, height), BG_PRIMARY)
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, width, 4], fill=ACCENT)
    draw.text((40, 26), title, fill=TEXT_PRIMARY, font=font_title)
    draw.text((40, 54), "clango pie chart · by Yajat Bhavsar", fill=TEXT_SECONDARY, font=font_small)

    # Solid pie (drawn at 2x bbox for crisp anti-aliased look via supersampling)
    pie_size = 280
    ss = 2
    pie_img = Image.new("RGB", (pie_size * ss, pie_size * ss), BG_PRIMARY)
    pdraw = ImageDraw.Draw(pie_img)

    start_angle = -90.0
    for idx, s in enumerate(slices):
        val = max(0.0, float(s.get("value", 0)))
        extent = (val / total) * 360.0
        color = CHART_PALETTE[idx % len(CHART_PALETTE)]
        pdraw.pieslice(
            [8, 8, pie_size * ss - 8, pie_size * ss - 8],
            start=start_angle,
            end=start_angle + extent,
            fill=color,
            outline=BG_PRIMARY,
            width=4,
        )
        start_angle += extent

    # Solid inner cutout ring for crisp modern donut? User asked for solid-color pie chart -> keep solid pie!
    pie_small = pie_img.resize((pie_size, pie_size), Image.Resampling.LANCZOS)
    img.paste(pie_small, (48, 108))

    # Legend
    lx = 376
    ly = 114
    for idx, s in enumerate(slices):
        val = max(0.0, float(s.get("value", 0)))
        pct = (val / total) * 100.0
        lbl = str(s.get("label", "Item"))
        if s.get("estimated"):
            lbl += " [est]"
        color = CHART_PALETTE[idx % len(CHART_PALETTE)]
        draw.rounded_rectangle([lx, ly + 4, lx + 16, ly + 20], radius=4, fill=color)
        draw.text((lx + 28, ly), lbl[:24], fill=TEXT_PRIMARY, font=font_lbl)
        val_txt = f"{pct:.1f}%"
        bbox = draw.textbbox((0, 0), val_txt, font=font_bold)
        tw = bbox[2] - bbox[0]
        draw.text((width - 44 - tw, ly), val_txt, fill=TEXT_SECONDARY, font=font_bold)
        ly += 40

    if out_path is None:
        out_path = get_exports_dir() / f"pie_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    img.save(out_path, "PNG")
    return out_path


def render_visual_result(
    visual_type: str,
    spec: dict[str, Any],
    *,
    flowchart_format: str = "mermaid",
    table_format: str = "markdown",
    pie_format: str = "mermaid",
    export_png: bool = True,
) -> dict[str, Any]:
    """Build formatted text representations and render solid-color PNG for a visual spec."""
    png_path = ""
    if visual_type == "flowchart":
        code_primary = to_ascii_flowchart(spec) if flowchart_format == "ascii" else to_mermaid_flowchart(spec)
        code_alt = to_mermaid_flowchart(spec) if flowchart_format == "ascii" else to_ascii_flowchart(spec)
        if export_png:
            png_path = str(render_flowchart_png(spec))
    elif visual_type == "table":
        code_primary = to_tsv_table(spec) if table_format == "tsv" else to_markdown_table(spec)
        code_alt = to_markdown_table(spec) if table_format == "tsv" else to_tsv_table(spec)
        if export_png:
            png_path = str(render_table_png(spec))
    elif visual_type == "pie":
        code_primary = to_pie_summary(spec) if pie_format == "summary" else to_mermaid_pie(spec)
        code_alt = to_mermaid_pie(spec) if pie_format == "summary" else to_pie_summary(spec)
        if export_png:
            png_path = str(render_pie_png(spec))
    else:
        raise ValueError(f"Unsupported visual type: {visual_type}")

    return {
        "type": visual_type,
        "title": spec.get("title", visual_type.title()),
        "spec": spec,
        "code": code_primary,
        "code_alt": code_alt,
        "png_path": png_path,
    }
