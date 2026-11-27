import re
from collections.abc import Iterator, Mapping
from typing import Any

import httpx
from pydantic import Field

from litgleaner.adapters.common.download import PdfDownloader, Resolver, system_resolver
from litgleaner.adapters.common.http import HttpClient
from litgleaner.adapters.common.options import FullTextOptions, parse_options
from litgleaner.domain.errors import SchemaChanged
from litgleaner.ports.fulltext import FullText, FullTextRequest

_DOI = re.compile(r"^10\.5281/zenodo\.(\d+)$", re.IGNORECASE)


class ZenodoFullTextOptions(FullTextOptions):
    base_url: str = "https://zenodo.org"
    max_links: int = Field(default=3, gt=0, le=10)
    min_interval_seconds: float = Field(default=0.2, ge=0)


class ZenodoFullText:
    name = "zenodo"

    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        contact_email: str | None = None,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self._options = parse_options(ZenodoFullTextOptions, options, self.name)
        self._http = HttpClient(
            "Zenodo",
            keep_raw=False,
            base_url=self._options.base_url,
            contact_email=contact_email,
            min_interval=self._options.min_interval_seconds,
            timeout=self._options.timeout_seconds,
            transport=transport,
        )
        self._download = PdfDownloader(
            allow_fake_ip=self._options.allow_proxy_fake_ip,
            max_bytes=self._options.max_pdf_mb * 1_000_000,
            transport=transport,
            resolver=resolver,
        )

    def fetch(self, request: FullTextRequest) -> FullText | None:
        match = next(
            (
                match
                for alias in request.aliases
                if alias.scheme == "doi" and (match := _DOI.fullmatch(alias.value))
            ),
            None,
        )
        if match is None:
            return None
        response = self._http.get(f"/api/records/{match.group(1)}", allow_missing=True)
        if response is None:
            return None
        try:
            body = response.json()
        except ValueError as error:
            raise SchemaChanged("Zenodo 返回的不是 JSON") from error
        if not isinstance(body, Mapping):
            raise SchemaChanged("Zenodo 返回的不是对象")
        metadata = body.get("metadata")
        if isinstance(metadata, Mapping) and metadata.get("access_right") in (
            "closed",
            "restricted",
        ):
            return None
        for url in list(dict.fromkeys(_pdf_links(body.get("files"))))[: self._options.max_links]:
            content = self._download.fetch(url)
            if content is not None:
                return FullText(content, "open", self.name)
        return None


def _pdf_links(files: object) -> Iterator[str]:
    if not isinstance(files, list):
        return
    for entry in files:
        if not isinstance(entry, Mapping):
            continue
        key, links = entry.get("key"), entry.get("links")
        if not isinstance(key, str) or not key.lower().endswith(".pdf"):
            continue
        if not isinstance(links, Mapping):
            continue
        for name in ("content", "self"):
            url = links.get(name)
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                yield url
                break
