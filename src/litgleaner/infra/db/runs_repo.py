"""模型调用记录与费用。"""

from sqlalchemy import BigInteger, Integer, case, cast, func, literal, select
from sqlalchemy.sql import ColumnElement

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import llm_call
from litgleaner.ports.llm import LLMCall


def _iso_offset(value: ColumnElement[str]) -> ColumnElement[str]:
    tail = func.substr(value, 20)
    start = case(
        (func.instr(tail, "+") > 0, func.instr(tail, "+")),
        (func.instr(tail, "-") > 0, func.instr(tail, "-")),
        else_=0,
    )
    return case((start > 0, func.substr(tail, start)), else_="")


def _micros(value: ColumnElement[str]) -> ColumnElement[int]:
    return cast(func.substr(value.concat("000000"), 1, 6), Integer)


def _utc_stamp(value: ColumnElement[str]) -> ColumnElement[int]:
    """用整数微秒统一历史 ISO 时区，不依赖 SQLite 的时区范围或舍入。"""
    offset = _iso_offset(value)
    body = case(
        (offset != "", func.substr(value, 1, func.length(value) - func.length(offset))),
        (func.substr(value, -1) == "Z", func.substr(value, 1, func.length(value) - 1)),
        else_=value,
    )
    seconds = cast(func.strftime("%s", func.substr(value, 1, 19)), BigInteger)
    fraction = case((func.substr(body, 20, 1) == ".", func.substr(body, 21)), else_="")
    offset_seconds = (
        cast(func.substr(offset, 2, 2), Integer) * 3600
        + cast(func.substr(offset, 5, 2), Integer) * 60
        + cast(func.substr(offset, 8, 2), Integer)
    )
    offset_fraction = case((func.substr(offset, 10, 1) == ".", func.substr(offset, 11)), else_="")
    sign = case((func.substr(offset, 1, 1) == "-", -1), else_=1)
    return (
        seconds * 1_000_000
        + _micros(fraction)
        - sign * (offset_seconds * 1_000_000 + _micros(offset_fraction))
    )


class SqlRunRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def record_llm_call(self, call: LLMCall, now: str) -> None:
        self._db.write(
            llm_call.insert().values(
                task=call.task,
                model=call.model,
                prompt_version=call.prompt_version,
                input_tokens=call.input_tokens,
                output_tokens=call.output_tokens,
                cost_usd=call.cost_usd,
                ok=call.ok,
                paper_id=call.paper_id,
                scope_id=call.scope_id,
                created_at=now,
            )
        )

    def llm_cost_since(self, since: str, *, task: str | None = None) -> float:
        statement = select(func.coalesce(func.sum(llm_call.c.cost_usd), 0.0).label("total")).where(
            llm_call.c.created_at >= func.date(func.substr(literal(since), 1, 10), "-2 days"),
            _utc_stamp(llm_call.c.created_at) >= _utc_stamp(literal(since)),
        )
        if task is not None:
            statement = statement.where(llm_call.c.task == task)
        return float(self._db.fetch(statement)[0].total)

    def llm_unpriced_tokens_since(self, since: str) -> int:
        total = func.coalesce(
            func.sum(llm_call.c.input_tokens + llm_call.c.output_tokens), 0
        ).label("total")
        statement = select(total).where(
            llm_call.c.cost_usd.is_(None),
            llm_call.c.created_at >= func.date(func.substr(literal(since), 1, 10), "-2 days"),
            _utc_stamp(llm_call.c.created_at) >= _utc_stamp(literal(since)),
        )
        return int(self._db.fetch(statement)[0].total)

    def llm_cost_for_paper(self, paper_id: str) -> float:
        rows = self._db.fetch(
            select(func.coalesce(func.sum(llm_call.c.cost_usd), 0.0).label("total")).where(
                llm_call.c.paper_id == paper_id
            )
        )
        return float(rows[0].total)

    def llm_cost_for_scope(self, scope_id: str) -> float:
        rows = self._db.fetch(
            select(func.coalesce(func.sum(llm_call.c.cost_usd), 0.0).label("total")).where(
                llm_call.c.scope_id == scope_id
            )
        )
        return float(rows[0].total)

    def llm_call_count(self, task: str | None = None) -> int:
        statement = select(func.count().label("n")).select_from(llm_call)
        if task:
            statement = statement.where(llm_call.c.task == task)
        return int(self._db.fetch(statement)[0].n)

    def average_llm_cost(
        self, task: str, *, exclude_prompt_version: str | None = None
    ) -> float | None:
        statement = select(func.avg(llm_call.c.cost_usd).label("average")).where(
            llm_call.c.task == task
        )
        if exclude_prompt_version is not None:
            statement = statement.where(llm_call.c.prompt_version != exclude_prompt_version)
        rows = self._db.fetch(statement)
        return float(rows[0].average) if rows[0].average is not None else None
