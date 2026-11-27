"""Publisher URL rules and institutional sign-in affordances."""

from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class PdfSourcePathTemplate:
    domain: str
    path_prefix: str
    path_template: str


@dataclass(frozen=True)
class PublisherProfile:
    name: str
    doi_prefixes: tuple[str, ...] = ()
    base_domains: tuple[str, ...] = ()
    pdf_url_templates: tuple[str, ...] = ()
    pdf_source_path_templates: tuple[PdfSourcePathTemplate, ...] = ()
    sso_text_markers: tuple[str, ...] = (
        "access through your institution",
        "access through institution",
        "sign in via your institution",
        "log in via your institution",
        "institutional login",
        "institutional access",
        "sign in through your institution",
        "login via institution",
        "sign in with your institution",
        "openathens",
        "shibboleth",
        "carsi",
        "机构登录",
        "通过机构访问",
    )
    institution_input_selectors: tuple[str, ...] = (
        "input[placeholder*='institution' i]",
        "input[placeholder*='university' i]",
        "input[aria-label*='institution' i]",
        "input[placeholder*='organization' i]",
        "input[placeholder*='学校']",
        "input[placeholder*='机构']",
    )

    def article_url(self, doi: str) -> str:
        return f"https://doi.org/{quote(doi, safe='/')}"


def _profile(
    name: str,
    prefixes: str,
    domains: str,
    paths: tuple[str, ...] = (),
    source: tuple[PdfSourcePathTemplate, ...] = (),
) -> PublisherProfile:
    hosts = tuple(domains.split())
    return PublisherProfile(
        name,
        tuple(prefixes.split()),
        hosts,
        tuple(f"https://{hosts[0]}{path}" for path in paths),
        source,
    )


_PDF = ("/doi/pdf/{doi}", "/doi/epdf/{doi}")
GENERIC_PROFILE = PublisherProfile("generic")
PUBLISHER_PROFILES = (
    _profile("acs", "10.1021", "pubs.acs.org", _PDF),
    _profile("aip", "10.1063 10.1121 10.1116", "pubs.aip.org", _PDF),
    _profile(
        "ams",
        "10.1175",
        "journals.ametsoc.org ametsoc.org",
        source=(PdfSourcePathTemplate("journals.ametsoc.org", "/view/", "{source_path}.pdf"),),
    ),
    _profile("acm", "10.1145 10.5555", "dl.acm.org", _PDF),
    _profile("annual-reviews", "10.1146", "www.annualreviews.org annualreviews.org", _PDF),
    _profile(
        "aps",
        "10.1103",
        "journals.aps.org link.aps.org",
        source=(PdfSourcePathTemplate("journals.aps.org", "/", "{source_path}"),),
    ),
    _profile(
        "copernicus",
        "10.5194",
        "copernicus.org",
        source=(
            PdfSourcePathTemplate("copernicus.org", "/articles/", "{source_path}{last_three}.pdf"),
        ),
    ),
    _profile("wiley", "10.1002 10.1111", "onlinelibrary.wiley.com", _PDF),
    _profile(
        "elsevier",
        "10.1016",
        "www.sciencedirect.com sciencedirect.com linkinghub.elsevier.com",
        source=(
            PdfSourcePathTemplate(
                "sciencedirect.com",
                "/science/article/pii/",
                "{source_path}/pdfft?isDTMRedir=true&download=true",
            ),
        ),
    ),
    _profile(
        "frontiers",
        "10.3389",
        "www.frontiersin.org frontiersin.org",
        source=(
            PdfSourcePathTemplate("frontiersin.org", "/journals/", "{source_path}"),
            PdfSourcePathTemplate("frontiersin.org", "/articles/", "{source_path}"),
        ),
    ),
    _profile(
        "ieee",
        "10.1109",
        "ieeexplore.ieee.org",
        source=(
            PdfSourcePathTemplate(
                "ieeexplore.ieee.org", "/document/", "/stamp/stamp.jsp?tp=&arnumber={after_prefix}"
            ),
        ),
    ),
    _profile("iop", "10.1088 10.3847", "iopscience.iop.org", ("/article/{doi}/pdf",)),
    _profile(
        "mdpi",
        "10.3390",
        "www.mdpi.com mdpi.com",
        source=(PdfSourcePathTemplate("mdpi.com", "/", "{source_path}/pdf"),),
    ),
    _profile("oxfordacademic", "10.1093", "academic.oup.com"),
    _profile(
        "plos",
        "10.1371",
        "journals.plos.org",
        source=(
            PdfSourcePathTemplate(
                "journals.plos.org", "/", "{source_path}/file?id={doi_query}&type=printable"
            ),
        ),
    ),
    _profile("pnas", "10.1073", "www.pnas.org pnas.org", _PDF),
    _profile("royalsocietypublishing", "10.1098", "royalsocietypublishing.org", _PDF),
    _profile(
        "rsc",
        "10.1039",
        "pubs.rsc.org",
        source=(
            PdfSourcePathTemplate(
                "pubs.rsc.org",
                "/en/content/articlelanding/",
                "/en/content/articlepdf/{after_prefix}",
            ),
        ),
    ),
    _profile("science", "10.1126", "www.science.org science.org", _PDF),
    _profile(
        "springer",
        "10.1007 10.1038",
        "link.springer.com www.nature.com nature.com",
        source=(
            PdfSourcePathTemplate("link.springer.com", "/article/", "/content/pdf/{doi}.pdf"),
            PdfSourcePathTemplate("link.springer.com", "/chapter/", "/content/pdf/{doi}.pdf"),
            PdfSourcePathTemplate("nature.com", "/articles/", "{source_path}.pdf"),
        ),
    ),
    _profile("world-scientific", "10.1142", "www.worldscientific.com worldscientific.com", _PDF),
    _profile("taylor-francis", "10.1080", "www.tandfonline.com tandfonline.com", _PDF),
    _profile(
        "spie",
        "10.1117",
        "www.spiedigitallibrary.org spiedigitallibrary.org",
        source=(
            PdfSourcePathTemplate("spiedigitallibrary.org", "/journals/", "{source_path}"),
            PdfSourcePathTemplate(
                "spiedigitallibrary.org", "/conference-proceedings-of-spie/", "{source_path}"
            ),
        ),
    ),
    _profile("sage", "10.1177", "journals.sagepub.com", _PDF),
    _profile("asme", "10.1115", "asmedigitalcollection.asme.org"),
)


def publisher_profile(doi: str) -> PublisherProfile:
    prefix = doi.split("/", 1)[0]
    return next(
        (item for item in PUBLISHER_PROFILES if prefix in item.doi_prefixes), GENERIC_PROFILE
    )


def institution_aliases(institution: str | None, school: str | None) -> tuple[str, ...]:
    values = (institution or "", school or "")
    return tuple(
        dict.fromkeys(part.strip() for value in values for part in value.split("|") if part.strip())
    )
