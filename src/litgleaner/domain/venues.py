import csv
import io
import re
from collections.abc import Iterable
from functools import cached_property
from typing import Literal

from pydantic import Field, ValidationError, ValidationInfo, field_validator, model_validator

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.identity import title_key

VenueImportMode = Literal["merge", "replace"]
PREPRINT_TYPES = frozenset({"preprint", "posted-content"})


def normalize_issn(value: str | None) -> str | None:
    candidate = (value or "").strip().upper()
    if not re.fullmatch(r"[0-9]{4}-?[0-9]{3}[0-9X]", candidate):
        return None
    digits = candidate.replace("-", "")
    if sum((10 if digit == "X" else int(digit)) * (8 - i) for i, digit in enumerate(digits)) % 11:
        return None
    return f"{digits[:4]}-{digits[4:]}"


class VenueEntry(FrozenModel):
    name: str | None = None
    issn: str | None = None
    aliases: tuple[str, ...] = ()
    tier: str | None = None
    impact_factor: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    publisher: str | None = None
    indexes: tuple[str, ...] = ()
    metrics: tuple["VenueMetric", ...] = ()

    @field_validator("issn")
    @classmethod
    def _validate_issn(cls, value: str | None) -> str | None:
        if value and value.strip():
            if normalized := normalize_issn(value):
                return normalized
            raise ValueError("ISSN 格式或校验位无效")
        return None

    @field_validator("name", "tier", "publisher")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return (value or "").strip() or None

    @model_validator(mode="after")
    def _identity(self) -> "VenueEntry":
        if not (self.name or self.issn):
            raise ValueError("必须填写刊名、会议名或有效的 ISSN")
        return self

    def name_keys(self) -> set[str]:
        return {key for name in (self.name or "", *self.aliases) if (key := title_key(name))}

    def latest_value(self, field: Literal["tier", "impact_factor"]) -> str | float | None:
        supplied = [
            (metric.year, value)
            for metric in self.metrics
            if (value := metric.tier if field == "tier" else metric.impact_factor) is not None
        ]
        if not supplied:
            return self.tier if field == "tier" else self.impact_factor
        year = max(y for y, _ in supplied)
        values = {value for y, value in supplied if y == year}
        return values.pop() if len(values) == 1 else None


class VenueMetric(FrozenModel):
    system: str = Field(min_length=1)
    year: int = Field(ge=1900, le=2100)
    subject: str | None = None
    source: str = Field(min_length=1)
    tier: str | None = None
    impact_factor: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _check_value(self) -> "VenueMetric":
        if self.tier is None and self.impact_factor is None:
            raise ValueError("指标记录须填写分区或影响因子")
        return self


class OpenVenueRecord(FrozenModel):
    issn_l: str
    issns: tuple[str, ...] = ()
    display_name: str | None = None
    publisher: str | None = None
    is_in_doaj: bool | None = None
    is_core: bool | None = None
    h_index: int | None = Field(default=None, ge=0)
    two_year_mean_citedness: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    source: str = Field(min_length=1)
    fetched_at: str = Field(min_length=1)

    @field_validator("issn_l")
    @classmethod
    def _linking_issn(cls, value: str) -> str:
        if normalized := normalize_issn(value):
            return normalized
        raise ValueError("ISSN-L 格式或校验位无效")

    @field_validator("issns")
    @classmethod
    def _all_issns(cls, values: tuple[str, ...], info: ValidationInfo) -> tuple[str, ...]:
        linking = info.data.get("issn_l")
        valid = (normalize_issn(value) for value in values)
        return tuple(dict.fromkeys(item for item in (linking, *valid) if item))


class Publication(VenueEntry):
    open: OpenVenueRecord | None = None


def publication(entry: VenueEntry | None, record: OpenVenueRecord | None) -> Publication | None:
    if entry is not None:
        fields = {name: getattr(entry, name) for name in VenueEntry.model_fields}
        return Publication(**fields, open=record)
    if record is not None:
        return Publication(name=record.display_name, issn=record.issn_l, open=record)
    return None


def is_preprint(
    publication_types: Iterable[str],
    issn: str | None,
    *,
    matched: bool,
    has_preprint_alias: bool,
) -> bool:
    types = {value.strip().casefold() for value in publication_types}
    return bool(types & PREPRINT_TYPES) or (issn is None and not matched and has_preprint_alias)


class VenueCatalog(FrozenModel):
    entries: tuple[VenueEntry, ...] = ()

    @cached_property
    def catalog_hash(self) -> str:
        return stable_hash(
            [
                {
                    "name": entry.name,
                    "issn": entry.issn,
                    "aliases": entry.aliases,
                    "tier": entry.latest_value("tier"),
                    "impact_factor": entry.latest_value("impact_factor"),
                }
                for entry in self.entries
            ]
        )

    @cached_property
    def _by_issn(self) -> dict[str, VenueEntry]:
        return {entry.issn: entry for entry in self.entries if entry.issn}

    @cached_property
    def _by_name(self) -> dict[str, list[VenueEntry]]:
        names: dict[str, list[VenueEntry]] = {}
        for entry in self.entries:
            for key in entry.name_keys():
                names.setdefault(key, []).append(entry)
        return names

    def match(self, issn: str | None, venue: str | None) -> VenueEntry | None:
        normalized = normalize_issn(issn)
        if normalized and normalized in self._by_issn:
            return self._by_issn[normalized]
        candidates = [
            entry
            for entry in self._by_name.get(title_key(venue or ""), [])
            if not normalized or entry.issn in (None, normalized)
        ]
        return candidates[0] if len(candidates) == 1 else None


_HEADERS = {
    alias: field
    for field, aliases in {
        "name": ("name", "journal", "venue", "期刊", "会议"),
        "issn": ("issn",),
        "tier": ("tier", "分区", "ccf"),
        "impact_factor": ("impact_factor", "if", "jif", "影响因子"),
        "aliases": ("aliases",),
        "publisher": ("publisher", "出版者"),
        "indexes": ("indexes", "收录"),
        "system": ("system", "体系"),
        "year": ("year", "年份"),
        "subject": ("subject", "学科"),
        "source": ("source", "来源"),
    }.items()
    for alias in aliases
}


def _parse_entry(values: dict[str, str]) -> VenueEntry:
    data: dict[str, object] = {key: val or None for key, val in values.items()}
    for field in ("aliases", "indexes"):
        data[field] = tuple(
            part.strip() for part in values.get(field, "").split("|") if part.strip()
        )
    metric = {field: data.pop(field, None) for field in ("system", "year", "subject", "source")}
    if any(metric.values()):
        metric.update({field: data.pop(field, None) for field in ("tier", "impact_factor")})
        data["metrics"] = (VenueMetric.model_validate(metric),)
    return VenueEntry.model_validate(data)


def _parse_rows(reader: Iterable[list[str]]) -> tuple[VenueEntry, ...]:
    rows = iter(reader)
    header = [_HEADERS.get(cell.strip().casefold()) for cell in next(rows, [])]
    fields = [field for field in header if field is not None]
    if not {"name", "issn"}.intersection(fields) or len(set(fields)) != len(fields):
        raise InvalidRequest("表头需包含刊名、会议名或 ISSN，且同一字段不能重复")
    entries: list[VenueEntry] = []
    for number, row in enumerate(rows, 2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(header):
            raise InvalidRequest(f"第 {number} 行的列数与表头不一致")
        values = {field: cell.strip() for field, cell in zip(header, row, strict=True) if field}
        try:
            entry = _parse_entry(values)
        except ValidationError as error:
            field = str(error.errors()[0]["loc"][0]) if error.errors()[0]["loc"] else "name/issn"
            raise InvalidRequest(
                f"第 {number} 行的 {field} 无效，请检查刊名、ISSN 或指标的体系、年份和来源"
            ) from error
        entries.append(entry)
    if not entries:
        raise InvalidRequest("清单没有可导入的期刊或会议条目")
    return tuple(entries)


def parse_venue_csv(csv_text: str) -> tuple[VenueEntry, ...]:
    text = csv_text.lstrip("\ufeff").strip("\r\n ")
    if not text.strip():
        raise InvalidRequest("请提供非空的 CSV 或 TSV 清单")
    delimiter = "\t" if "\t" in text.splitlines()[0] else ","
    try:
        return _parse_rows(
            csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        )
    except csv.Error as error:
        raise InvalidRequest("CSV 或 TSV 格式无效，请检查引号和分隔符") from error


def _same_venue(left: VenueEntry, right: VenueEntry) -> bool:
    if left.issn and right.issn:
        return left.issn == right.issn
    return bool(left.name_keys() & right.name_keys())


def _merge_venue(prior: VenueEntry, entry: VenueEntry) -> VenueEntry:
    metrics: dict[tuple[str, int, str | None, str], VenueMetric] = {}
    for item in (*prior.metrics, *entry.metrics):
        key = (item.system, item.year, item.subject, item.source)
        previous = metrics.get(key)
        metrics[key] = (
            item
            if previous is None
            else previous.model_copy(update=item.model_dump(exclude_none=True))
        )
    aliases = (*prior.aliases, *entry.aliases)
    if prior.name and entry.name and title_key(prior.name) != title_key(entry.name):
        aliases = (*aliases, prior.name)
    return VenueEntry(
        name=entry.name or prior.name,
        issn=entry.issn or prior.issn,
        aliases=tuple(dict.fromkeys(aliases)),
        publisher=entry.publisher or prior.publisher,
        indexes=tuple(dict.fromkeys((*prior.indexes, *entry.indexes))),
        tier=entry.tier or prior.tier,
        impact_factor=prior.impact_factor if entry.impact_factor is None else entry.impact_factor,
        metrics=tuple(
            sorted(
                metrics.values(),
                key=lambda item: (-item.year, item.system, item.subject or "", item.source),
            )
        ),
    )


def merge_entries(
    existing: Iterable[VenueEntry], incoming: Iterable[VenueEntry], mode: VenueImportMode
) -> tuple[VenueEntry, ...]:
    entries = list(existing) if mode == "merge" else []
    for entry in incoming:
        matches = [index for index, current in enumerate(entries) if _same_venue(current, entry)]
        if not matches:
            entries.append(entry)
            continue
        if len({entries[index].issn for index in matches if entries[index].issn}) > 1:
            raise InvalidRequest(
                f"刊名 {entry.name or entry.issn} 对应多个 ISSN，请在导入时指定 ISSN"
            )
        first = matches[0]
        merged = entries[first]
        for index in matches[1:]:
            merged = _merge_venue(merged, entries[index])
        entries[first] = _merge_venue(merged, entry)
        for index in reversed(matches[1:]):
            del entries[index]
    return tuple(entries)
