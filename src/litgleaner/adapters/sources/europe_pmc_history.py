from collections.abc import Mapping
from typing import Any, Protocol

from litgleaner.adapters.common.http import HttpClient
from litgleaner.adapters.common.query import boolean_query
from litgleaner.adapters.common.records import RecordBuilder
from litgleaner.adapters.sources.historical_common import Fields, HistoryCollector, citation_count
from litgleaner.domain.errors import SchemaChanged, TransientError
from litgleaner.domain.query import HistoricalSearch, KeywordSearch
from litgleaner.ports.source import FetchResult


class HistoryOptions(Protocol):
    @property
    def page_size(self) -> int: ...

    @property
    def max_records(self) -> int: ...


def search_results(body: Any) -> list[Any]:
    """取出 search 响应里的记录。服务端故障有时以 200 + errCode 返回。"""
    if isinstance(body, Mapping) and body.get("errCode"):
        message = f"Europe PMC 返回错误 {body.get('errCode')}：{str(body.get('errMsg'))[:200]}"
        if str(body.get("errCode")).startswith("5"):
            raise TransientError(message)
        raise SchemaChanged(message)
    result_list = body.get("resultList") if isinstance(body, Mapping) else None
    results = result_list.get("result") if isinstance(result_list, Mapping) else None
    if not isinstance(results, list):
        raise SchemaChanged("Europe PMC 返回缺少 resultList.result")
    return results


def quoted(value: str) -> str:
    return '"' + value.replace('"', " ").strip() + '"'


def fetch_history(
    http: HttpClient,
    query: HistoricalSearch,
    builder: RecordBuilder,
    options: HistoryOptions,
    fields: Fields,
    *,
    contact: str | None,
) -> FetchResult:
    collector = HistoryCollector(query, builder, options.max_records, "review")
    params = _history_params(query, contact)
    mark, visited = "*", {"*"}
    http.reset_raw_log()
    while True:
        room = collector.limit - collector.seen
        body = http.get_json(
            "/search",
            {
                **params,
                "cursorMark": mark,
                "pageSize": str(min(room, options.page_size)),
            },
        )
        items = search_results(body)
        collector.consume(items, fields)
        total = citation_count(body.get("hitCount"))
        if total is None:
            raise SchemaChanged("Europe PMC 历史查询 hitCount 不是非负整数")
        if collector.full or collector.seen >= total:
            return collector.result(
                http.raw_log(), truncated=total > collector.seen or len(items) > room
            )
        following = body.get("nextCursorMark")
        if not items or not isinstance(following, str) or not following or following in visited:
            raise SchemaChanged("Europe PMC 历史查询尚有结果，但分页无效")
        mark = following
        visited.add(mark)


def _history_params(query: HistoricalSearch, contact: str | None) -> dict[str, str]:
    terms = KeywordSearch(terms=query.terms, required=query.required, exclude=query.exclude)
    date_filter = f"FIRST_PDATE:[{query.since.isoformat()} TO {query.until.isoformat()}]"
    text = f"{boolean_query(terms, phrase=quoted)} AND {date_filter}"
    if query.category == "reviews":
        text += ' AND PUB_TYPE:"Review"'
    params = {"query": text, "format": "json", "resultType": "core"}
    if query.category == "highly_cited":
        params["sort"] = "CITED desc"
    else:
        params["query"] += " sort_date:y"
    if contact:
        params["email"] = contact
    return params
