"""Turn a pixel-patrol ``report.html`` into a Markdown page with separate image files.

An optional tool: pixel-patrol itself always writes ``report.html``. A Markdown copy is useful
where HTML isn't shown, for example in a GitHub repository (see ``examples/reports/``).

Usage::

    python tools/report_to_markdown.py REPORT_HTML OUT_DIR [--title "Readable name"]

Writes ``OUT_DIR/README.md`` and ``OUT_DIR/images/``. Charts stay PNG; photo-like images,
which would be large as PNG, become JPEG. The coloured verdict tags become coloured squares.
"""

from __future__ import annotations

import argparse
import base64
import io
import re
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image

VOID_TAGS = {"img", "br", "meta", "hr", "input", "link"}
SKIPPED_TAGS = {"head", "style", "script"}
# Colours of the finding tags (report/movement.py TAGS) as coloured squares.
TAG_SQUARES = {
    "#ff6b6b": "🟥",
    "#ff8787": "🟥",
    "#ffa94d": "🟧",
    "#ffd43b": "🟨",
    "#e9d66b": "🟨",
    "#7ee081": "🟩",
    "#5fd3e6": "🟦",
    "#74b9ff": "🟦",
    "#a5d8ff": "🟦",
    "#c39bff": "🟪",
}
SMALL_IMAGE_BYTES = 100_000  # images up to this size are kept as they are


class Node:
    """An HTML element: tag, attributes and children (elements or text)."""

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None = None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node | str] = []

    @property
    def classes(self) -> list[str]:
        """The element's CSS classes."""
        return self.attrs.get("class", "").split()

    def elements(self, tag: str | None = None) -> list[Node]:
        """Direct child elements, optionally only those with ``tag``."""
        return [c for c in self.children if isinstance(c, Node) and tag in (None, c.tag)]

    def descendants(self, tag: str) -> list[Node]:
        """All elements with ``tag`` below this one, in page order."""
        found = []
        for child in self.elements():
            if child.tag == tag:
                found.append(child)
            found += child.descendants(tag)
        return found


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = self.current = Node("root", {})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.current
        while node is not None and node is not self.root and node.tag != tag:
            node = node.parent
        if node is not None and node is not self.root and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def parse(html: str) -> Node:
    """The element tree of an HTML page."""
    builder = _TreeBuilder()
    builder.feed(html)
    return builder.root


class _Writer:
    def __init__(self, out_dir: Path, title: str | None) -> None:
        self.out_dir, self.title = out_dir, title
        self.images = out_dir / "images"
        self.images.mkdir(parents=True, exist_ok=True)
        self.count = 0
        self.section = "report"

    def image(self, node: Node) -> str:
        source = node.attrs.get("src", "")
        if not source.startswith("data:image/png;base64,"):
            return ""
        data = base64.b64decode(source.split(",", 1)[1])
        self.count += 1
        slug = re.sub(r"[^a-z0-9]+", "_", self.section.lower()).strip("_")
        path = self.images / f"{self.count:02d}_{slug}.png"
        if len(data) <= SMALL_IMAGE_BYTES:
            path.write_bytes(data)
        else:
            picture = Image.open(io.BytesIO(data)).convert("RGB")
            palette = io.BytesIO()
            picture.quantize(256, method=Image.Quantize.MEDIANCUT).save(
                palette, "PNG", optimize=True
            )
            if palette.tell() <= SMALL_IMAGE_BYTES:  # a chart: few colours, sharp text
                path.write_bytes(palette.getvalue())
            else:  # a photo or radar image
                path = path.with_suffix(".jpg")
                picture.save(path, quality=82, optimize=True, progressive=True)
        return f"![{self.section}](images/{path.name})"

    def inline(self, node: Node) -> str:
        parts = []
        for child in node.children:
            if isinstance(child, str):
                parts.append(re.sub(r"\s+", " ", child).replace("|", "\\|"))
                continue
            raw = self.inline(child) if child.tag != "img" else ""
            text = raw.strip()
            if child.tag in ("b", "strong"):
                parts.append(f"**{text}**" if text else "")
            elif child.tag == "a":
                parts.append(f"[{text}]({child.attrs.get('href', '')})")
            elif child.tag == "br":
                parts.append("<br>")
            elif child.tag == "img":
                parts.append(self.image(child))
            elif "lc" in child.classes:
                parts.append(f" *({text})*")
            elif "tag" in child.classes:
                colour = re.search(r"#[0-9a-fA-F]{6}", child.attrs.get("style", ""))
                square = TAG_SQUARES.get(colour.group(0).lower(), "⬜") if colour else "⬜"
                parts.append(f"{square} **{text}** ")
            elif "when" in child.classes:
                parts.append(f"{text}: ")
            else:
                parts.append(raw)
        return re.sub(r" {2,}", " ", "".join(parts))

    def table(self, node: Node) -> str:
        rows = [
            [self.inline(cell).strip() for cell in row.elements() if cell.tag in ("th", "td")]
            for row in node.descendants("tr")
        ]
        if not rows:
            return ""
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
        return "\n".join(lines + ["| " + " | ".join(row) + " |" for row in rows[1:]])

    def blocks(self, node: Node) -> list[str]:
        out: list[str] = []
        for child in node.children:
            if isinstance(child, str):
                if child.strip():
                    out.append(child.strip())
            elif child.tag in ("div", "body", "html", "root", "section", "span"):
                out += self.blocks(child)
            elif child.tag not in SKIPPED_TAGS:
                out.append(self.element(child, out))
        return [block for block in out if block]

    def element(self, node: Node, out: list[str]) -> str:
        tag = node.tag
        if tag == "h1":
            text = self.inline(node).strip()
            return "# " + (re.sub(r":.*", f": {self.title}", text) if self.title else text)
        if tag in ("h2", "h3"):
            self.section = self.inline(node).strip()
            return f"{'#' * int(tag[1])} {self.section}"
        if tag == "p":
            return self.paragraph(node, node.classes, out)
        if tag == "img":
            return self.image(node)
        if tag == "ul":
            return "\n".join(f"- {self.inline(item).strip()}" for item in node.elements("li"))
        if tag == "table":
            return self.table(node)
        if tag == "details":
            return self.details(node)
        return "\n\n".join(self.blocks(node))

    def paragraph(self, node: Node, classes: list[str], out: list[str]) -> str:
        text = self.inline(node).strip()
        if "sub" in classes:
            return f"*{text}*"
        if "level" in classes:
            return f"> ## {text}"
        if "what" in classes and out and out[-1].startswith("> ## "):
            out[-1] += f"\n>\n> {text}"  # one quote block for the whole verdict
            return ""
        if "label" in classes:
            return f"**{text}**"
        if "caption" in classes or "note" in classes:
            return f"<sub>{text}</sub>"
        return text

    def details(self, node: Node) -> str:
        summary = next(iter(node.elements("summary")), None)
        body = Node("div", {})
        body.children = [c for c in node.children if c is not summary]
        head = self.inline(summary).strip() if summary is not None else "Details"
        inner = "\n\n".join(self.blocks(body))
        return f"<details><summary>{head}</summary>\n\n{inner}\n\n</details>"


def convert(html_path: Path, out_dir: Path, title: str | None = None) -> Path:
    """Write ``out_dir/README.md`` and its images from a report; return the page's path.

    ``title`` replaces the area name in the report's heading.
    """
    writer = _Writer(out_dir, title)
    text = "\n\n".join(writer.blocks(parse(html_path.read_text(encoding="utf-8")))) + "\n"
    page = out_dir / "README.md"
    page.write_text(text, encoding="utf-8")
    return page


def main() -> None:
    """Command line: ``report_to_markdown.py REPORT_HTML OUT_DIR [--title NAME]``."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("report", type=Path, help="report.html written by pixel-patrol")
    parser.add_argument("out_dir", type=Path, help="folder for README.md and images/")
    parser.add_argument("--title", help="readable name of the area for the heading")
    args = parser.parse_args()
    print(convert(args.report, args.out_dir, args.title))


if __name__ == "__main__":
    main()
