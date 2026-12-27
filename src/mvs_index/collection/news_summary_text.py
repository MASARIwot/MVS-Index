"""Extract plain text from permitted news feeds."""

from html.parser import HTMLParser

MAX_SOURCE_TEXT = 4000


class _PlainText(HTMLParser):
    excluded = frozenset(
        {"script", "style", "blockquote", "q", "figure", "figcaption", "iframe", "object"}
    )
    blocks = frozenset({"p", "div", "br", "h1", "h2", "h3", "h4", "li", "ul", "ol"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.excluded:
            self.skipping.append(tag)
        elif tag in self.blocks and not self.skipping:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self.skipping:
            if tag in self.skipping:
                index = len(self.skipping) - 1 - self.skipping[::-1].index(tag)
                del self.skipping[index:]
        elif tag in self.blocks:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.parts.append(data)


def summary_text(*values: object) -> str | None:
    parts: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        parser = _PlainText()
        parser.feed(value.replace("\x00", ""))
        parser.close()
        text = " ".join("".join(parser.parts).split())
        if text and not any(text in existing for existing in parts):
            parts.append(text)
    return " ".join(parts)[:MAX_SOURCE_TEXT].strip() or None
