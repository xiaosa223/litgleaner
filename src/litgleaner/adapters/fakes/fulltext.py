"""假全文来源：标题含 NoPDF 时返回没有全文。"""

import json

from litgleaner.ports.fulltext import FullText, FullTextRequest, StructuredFormat, StructuredText


class FakeFullText:
    name = "fake_fulltext"

    def __init__(self, structured: tuple[bytes, StructuredFormat] | None = None) -> None:
        self.structured = structured

    def fetch(self, request: FullTextRequest) -> FullText | None:
        if "NoPDF" in request.title:
            return None
        body = json.dumps({"title": request.title}).encode("utf-8")
        return FullText(b"%PDF-1.7\n" + body, "open", self.name)

    def fetch_structured(self, request: FullTextRequest) -> StructuredText | None:
        if self.structured is None:
            return None
        content, format = self.structured
        return StructuredText(content, format, "open", self.name)
