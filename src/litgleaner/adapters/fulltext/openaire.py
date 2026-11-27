from collections.abc import Iterator, Mapping
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from litgleaner.adapters.common.download import PdfDownloader, Resolver, system_resolver
from litgleaner.adapters.common.http import HttpClient
from litgleaner.adapters.common.options import FullTextOptions, parse_options
from litgleaner.domain.article_identity import matches_article
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.identity import normalize_doi
from litgleaner.ports.fulltext import FullText, FullTextRequest


class OpenAireOptions(FullTextOptions):
    min_interval_seconds: float = Field(default=0.2, ge=0)


class OpenAireFullText:
    name = "openaire"

    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        settings = parse_options(OpenAireOptions, options, self.name)
        self._http = HttpClient(
            "OpenAIRE",
            keep_raw=False,
            base_url="https://api.openaire.eu",
            min_interval=settings.min_interval_seconds,
            timeout=settings.timeout_seconds,
            transport=transport,
        )
        self._download = PdfDownloader(
            allow_fake_ip=settings.allow_proxy_fake_ip,
            max_bytes=settings.max_pdf_mb * 1_000_000,
            transport=transport,
            resolver=resolver,
        )

    def fetch(self, request: FullTextRequest) -> FullText | None:
        doi = next(
            (
                value
                for alias in request.aliases
                if alias.scheme == "doi" and (value := normalize_doi(alias.value))
            ),
            None,
        )
        if doi is None:
            return None
        response = self._http.get(
            "/graph/v3/research-products",
            params={"pid": doi, "type": "publication", "pageSize": 10},
            allow_missing=True,
        )
        if response is None:
            return None
        try:
            body = response.json()
        except ValueError as error:
            raise SchemaChanged("OpenAIRE 返回的不是 JSON") from error
        if not isinstance(body, Mapping) or not isinstance(results := body.get("results"), list):
            raise SchemaChanged("OpenAIRE 缺少 results 列表")
        urls = sorted(
            dict.fromkeys(_candidate_urls(results, doi)), key=lambda item: not _pdf_url(item)
        )
        for url in urls[:5]:
            content = self._download.fetch(url)
            if content is not None and _verified(content, doi, request.title):
                return FullText(content, "open", self.name)
        return None


def _objects(value: object) -> Iterator[Mapping[str, Any]]:
    if isinstance(value, list):
        yield from (entry for entry in value if isinstance(entry, Mapping))


def _candidate_urls(results: list[object], doi: str) -> Iterator[str]:
    for product in _objects(results):
        if not any(
            pid.get("scheme") == "doi"
            and isinstance(value := pid.get("value"), str)
            and normalize_doi(value) == doi
            for pid in _objects(product.get("pids"))
        ):
            continue
        for instance in _objects(product.get("instances")):
            access = instance.get("accessRight")
            if not isinstance(access, Mapping):
                continue
            label = access.get("label")
            if access.get("code") != "c_abf2" and (
                not isinstance(label, str)
                or label.strip().casefold() not in {"open", "open access"}
            ):
                continue
            urls = instance.get("urls")
            if isinstance(urls, list):
                yield from (url for url in urls if isinstance(url, str) and _usable_url(url))


def _usable_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and (parsed.hostname or "").rstrip(".") not in {"doi.org", "dx.doi.org"}
            and parsed.username is None
        )
    except ValueError:
        return False


def _pdf_url(url: str) -> bool:
    return urlsplit(url).path.casefold().endswith(".pdf")


def _verified(content: bytes, doi: str, title: str) -> bool:
    try:
        reader = PdfReader(BytesIO(content))
        pages = [page.extract_text()[:50_000] for page in reader.pages[:3]]
    except (
        PyPdfError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        RecursionError,
        NotImplementedError,
    ):
        return False
    return matches_article(pages, doi, title)
