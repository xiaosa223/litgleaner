"""上传文档的本地文字提取与论文 PDF 书目识别。

`extract` 失败时抛 InvalidRequest，消息是固定错误码：
document_type_unsupported、document_no_text、document_too_large、document_unreadable。
"""

from typing import Protocol

from litgleaner.domain.inbox import PdfMetadata


class DocumentText(Protocol):
    def extract(self, name: str, content: bytes) -> str: ...
    def paper_metadata(self, content: bytes) -> PdfMetadata: ...
