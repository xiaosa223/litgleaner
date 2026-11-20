"""OpenAlex Sources：按 ISSN 批量取载体的开放指标（CC0）。

实测（2026-11-20）：/sources?filter=issn:A|B 一次可查多个 ISSN，命中 issn 列表中任一值即返回；
summary_stats 里两年篇均被引的键名是 2yr_mean_citedness。文档：https://help.openalex.org/api/
"""

from collections.abc import Mapping
from typing import Any

import httpx
from pydantic import Field, ValidationError

from litgleaner.adapters.common.http import HttpClient
from litgleaner.adapters.common.options import parse_options
from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.venues import OpenVenueRecord

_SELECT = "id,issn_l,issn,display_name,host_organization_name,is_in_doaj,is_core,summary_stats"
_BATCH = 50
_PER_PAGE = 100


class OpenAlexVenueOptions(FrozenModel):
    base_url: str = "https://api.openalex.org"
    min_interval_seconds: float = Field(default=0.2, ge=0)
    timeout_seconds: float = Field(default=30, gt=0)


def _number[T: (int, float)](value: Any, kind: type[T]) -> T | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return kind(value)


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _record(item: Mapping[str, Any], fetched_at: str) -> OpenVenueRecord | None:
    stats = item.get("summary_stats")
    summary = stats if isinstance(stats, Mapping) else {}
    issns = item.get("issn")
    try:
        return OpenVenueRecord(
            issn_l=str(item.get("issn_l") or ""),
            issns=tuple(str(value) for value in issns) if isinstance(issns, list) else (),
            display_name=_text(item.get("display_name")),
            publisher=_text(item.get("host_organization_name")),
            is_in_doaj=_flag(item.get("is_in_doaj")),
            is_core=_flag(item.get("is_core")),
            h_index=_number(summary.get("h_index"), int),
            two_year_mean_citedness=_number(summary.get("2yr_mean_citedness"), float),
            source="OpenAlex",
            fetched_at=fetched_at,
        )
    except ValidationError:
        return None


class OpenAlexVenues:
    name = "OpenAlex"
    batch_size = _BATCH

    def __init__(
        self,
        options: Mapping[str, Any],
        contact_email: str | None = None,
        api_key: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = parse_options(OpenAlexVenueOptions, options, "OpenAlex 期刊目录")
        self._contact = contact_email
        self._http = HttpClient(
            "OpenAlex",
            base_url=settings.base_url,
            contact_email=contact_email,
            secrets=(api_key,),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
            min_interval=settings.min_interval_seconds,
            timeout=settings.timeout_seconds,
            transport=transport,
            keep_raw=False,
        )

    def lookup(self, issns: tuple[str, ...], fetched_at: str) -> tuple[OpenVenueRecord, ...]:
        if len(issns) > _BATCH:
            raise ValueError(f"每批最多查询 {_BATCH} 个 ISSN")
        if not issns:
            return ()
        params = {"filter": f"issn:{'|'.join(issns)}", "select": _SELECT, "per_page": _PER_PAGE}
        if self._contact:
            params["mailto"] = self._contact
        body = self._http.get_json("/sources", params)
        results = body.get("results") if isinstance(body, Mapping) else None
        if not isinstance(results, list):
            raise SchemaChanged("OpenAlex 载体查询返回缺少 results")
        records = (_record(item, fetched_at) for item in results if isinstance(item, Mapping))
        return tuple(record for record in records if record is not None)
