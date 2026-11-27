"""Build and verify publisher PDF candidates."""

from collections.abc import Iterable, Iterator
from io import BytesIO
from urllib.parse import quote, unquote, urlsplit

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from litgleaner.domain.article_identity import matches_article
from litgleaner.infra.campus_gateway import public_url
from litgleaner.infra.publisher_profiles import PublisherProfile

_SUPPLEMENTS = (
    "moesm",
    "supplement",
    "suppdata",
    "suppl_file",
    "suppl/",
    "supporting-information",
    "supporting information",
    "supporting_information",
    "plain language summary",
    "mmc1",
)
_PURCHASE = (
    "purchase",
    "buy article",
    "buy now",
    "buy pdf",
    "checkout",
    "add to cart",
    "subscribe",
    "rent article",
    "pay per view",
    "order article",
    "购买",
    "付费",
)


def is_supplementary_url(url: str) -> bool:
    lowered = unquote(url).casefold()
    return any(marker in lowered for marker in _SUPPLEMENTS)


def is_purchase_control(text: str) -> bool:
    lowered = unquote(text).casefold()
    return any(marker in lowered for marker in _PURCHASE)


def _source_candidates(profile: PublisherProfile, source_url: str, doi: str) -> Iterator[str]:
    try:
        source = public_url(source_url)
    except ValueError:
        return
    host = source.hostname or ""
    path = source.path.rstrip("/")
    for rule in profile.pdf_source_path_templates:
        if not (host == rule.domain or host.endswith("." + rule.domain)):
            continue
        if not path.startswith(rule.path_prefix):
            continue
        rendered = rule.path_template.format(
            doi=quote(doi, safe="/"),
            doi_query=quote(doi, safe=""),
            source_path=path,
            after_prefix=path[len(rule.path_prefix) :],
            last_three="/" + "-".join(path.split("/")[-3:]),
        )
        if rendered == path:
            rendered = _derived_path(profile.name, path)
        if rendered:
            yield f"https://{source.netloc}{rendered}"


def _derived_path(name: str, path: str) -> str:
    if name == "aps" and "/abstract/" in path:
        return path.replace("/abstract/", "/pdf/", 1)
    if name == "frontiers" and path.endswith("/full"):
        return path.removesuffix("/full") + "/pdf"
    if name == "spie" and path.endswith("/full"):
        return path.removesuffix("/full") + "/full?download=1"
    return ""


def _same_origin_http(url: str, source_url: str) -> bool:
    if any(char.isspace() or char == "\\" or ord(char) < 32 for char in url):
        return False
    parsed, source = urlsplit(url), urlsplit(source_url)
    return (
        bool(source_url)
        and parsed.scheme in {"http", "https"}
        and (parsed.scheme, parsed.netloc) == (source.scheme, source.netloc)
    )


def _allowed_candidate(url: str, source_url: str) -> bool:
    try:
        public_url(url)
        return True
    except ValueError:
        return _same_origin_http(url, source_url)


def build_pdf_candidates(
    profile: PublisherProfile,
    doi: str,
    *,
    source_url: str = "",
    discovered_urls: Iterable[str] = (),
) -> tuple[str, ...]:
    templates = (item.format(doi=quote(doi, safe="/")) for item in profile.pdf_url_templates)
    candidates = (*discovered_urls, *_source_candidates(profile, source_url, doi), *templates)
    return tuple(
        url
        for url in dict.fromkeys(candidates)
        if _allowed_candidate(url, source_url)
        and not is_supplementary_url(url)
        and not is_purchase_control(url)
    )


def verify_downloaded_pdf(content: bytes, doi: str, title: str) -> bool:
    if not content.startswith(b"%PDF-"):
        return False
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
