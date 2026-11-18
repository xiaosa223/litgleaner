import csv
import io
import re
from collections.abc import Iterable
from functools import cached_property
from typing import Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.identity import title_key

VenueImportMode = Literal["merge", "replace"]


def _issn(value: str | None) -> str | None:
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

    @field_validator("issn")
    @classmethod
    def _validate_issn(cls, value: str | None) -> str | None:
        if value and value.strip():
            if normalized := _issn(value):
                return normalized
            raise ValueError("ISSN 格式或校验位无效")
        return None

    @field_validator("name", "tier")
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


class VenueCatalog(FrozenModel):
    entries: tuple[VenueEntry, ...] = ()

    @cached_property
    def catalog_hash(self) -> str:
        return stable_hash([entry.model_dump(mode="json") for entry in self.entries])

    @cached_property
    def _by_issn(self) -> dict[str, VenueEntry]:
        return {entry.issn: entry for entry in self.entries if entry.issn}

    @cached_property
    def _by_name(self) -> dict[str, VenueEntry]:
        return {key: entry for entry in self.entries for key in entry.name_keys()}

    def match(self, issn: str | None, venue: str | None) -> VenueEntry | None:
        return self._by_issn.get(_issn(issn) or "") or self._by_name.get(title_key(venue or ""))


_HEADERS = {
    alias: field
    for field, aliases in {
        "name": ("name", "journal", "venue", "期刊", "会议"),
        "issn": ("issn",),
        "tier": ("tier", "分区", "ccf"),
        "impact_factor": ("impact_factor", "if", "jif", "影响因子"),
        "aliases": ("aliases",),
    }.items()
    for alias in aliases
}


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
        aliases = tuple(
            part.strip() for part in values.pop("aliases", "").split("|") if part.strip()
        )
        try:
            entry = VenueEntry.model_validate(
                {**{k: v or None for k, v in values.items()}, "aliases": aliases}
            )
        except ValidationError as error:
            field = str(error.errors()[0]["loc"][0]) if error.errors()[0]["loc"] else "name/issn"
            raise InvalidRequest(
                f"第 {number} 行的 {field} 无效，请检查刊名、ISSN 或影响因子"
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


def merge_entries(
    existing: Iterable[VenueEntry], incoming: Iterable[VenueEntry], mode: VenueImportMode
) -> tuple[VenueEntry, ...]:
    entries = list(existing) if mode == "merge" else []
    for entry in incoming:
        matches = [index for index, current in enumerate(entries) if _same_venue(current, entry)]
        if not matches:
            entries.append(entry)
            continue
        prior = entries[matches[0]]
        entries[matches[0]] = entry.model_copy(
            update={"name": entry.name or prior.name, "issn": entry.issn or prior.issn}
        )
        for index in reversed(matches[1:]):
            del entries[index]
    return tuple(entries)
