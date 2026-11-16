"""掌握程度与复习间隔：从事件按时间顺序算出，纯函数，规则变了零费用重算（第 12.7 节）。

规则（ADR 0007）：
- 读过含该概念的论文只能到“见过”；只有经过评价的用户回答、复习或用户修改能更高。
- 回答评价只升不降；用户修改直接定级，之后的评价和复习仍可在此基础上提升。
- 在学（要学、写过回答）或已掌握（能解释及以上）的概念进入复习，不用记的退出（ADR 0022）：
  记得进一档，模糊停在原档，忘了回到第一档；忘了不降级。
- 在“能解释”上累计记得达到次数后升到“能应用”；自评不能单独升到“能解释”。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from litgleaner.domain.hashing import stable_hash

MasteryLevel = Literal[0, 1, 2, 3]
Stance = Literal["track", "dismiss"]
EventKind = Literal["evaluation", "review", "override", "track", "dismiss"]
Rating = Literal["remembered", "fuzzy", "forgot"]
QuestionKind = Literal["understand", "compare", "transfer"]
Verdict = Literal["correct", "missing", "misunderstood"]
Overall = Literal["correct", "partial", "incorrect"]

UNSEEN, SEEN, EXPLAIN, APPLY = 0, 1, 2, 3
POLICY_VERSION = "mastery-v3"


@dataclass(frozen=True)
class MasteryEvent:
    id: str
    concept_id: str
    kind: EventKind
    level: int | None  # 只有 override 有：用户定的等级
    rating: Rating | None  # 只有 review 有
    source_id: str | None  # 评价的编号
    created_at: str
    # evaluation 只记评价事实，等级由规则在计算时得出，规则变了零费用重算
    question_kind: QuestionKind | None = None
    verdict: Verdict | None = None
    overall: Overall | None = None


@dataclass(frozen=True)
class MasteryPolicy:
    intervals: tuple[int, ...] = (1, 3, 7, 14, 30)
    remembers_to_apply: int = 3
    new_per_day: int = 5
    session_limit: int = 20

    @property
    def policy_hash(self) -> str:
        return stable_hash(
            {
                "version": POLICY_VERSION,
                "intervals": list(self.intervals),
                "remembers_to_apply": self.remembers_to_apply,
                "new_per_day": self.new_per_day,
                "session_limit": self.session_limit,
            }
        )


DEFAULT_POLICY = MasteryPolicy()


def planned(level: int, *, tracked: bool, dismissed: bool, answered: bool) -> bool:
    return not dismissed and (tracked or answered or level >= EXPLAIN)


@dataclass(frozen=True)
class MasteryState:
    level: int
    overridden: bool
    due_at: str | None  # None 表示不在复习计划里
    step: int
    remembered: int
    reviews: int
    policy_hash: str
    tracked: bool = False
    dismissed: bool = False
    answered: bool = False
    first_reviewed_at: str | None = None
    last_activity_at: str | None = None

    @property
    def in_plan(self) -> bool:
        return planned(
            self.level, tracked=self.tracked, dismissed=self.dismissed, answered=self.answered
        )


def evaluation_level(kind: QuestionKind, verdict: Verdict, overall: Overall) -> int:
    """回答评价能证明的等级：概念讲对到“能解释”；对比、迁移题整题答对才到“能应用”。"""
    if verdict != "correct":
        return SEEN
    return APPLY if kind != "understand" and overall == "correct" else EXPLAIN


def _evaluated(event: MasteryEvent) -> int:
    if event.question_kind is None or event.verdict is None or event.overall is None:
        return UNSEEN
    return evaluation_level(event.question_kind, event.verdict, event.overall)


def _later(at: str, days: int) -> str:
    return (datetime.fromisoformat(at) + timedelta(days=days)).isoformat()


def _clamp(level: int | None) -> int:
    return max(UNSEEN, min(APPLY, level if level is not None else UNSEEN))


Step = tuple[str, MasteryEvent | None]


def _timeline(events: Iterable[MasteryEvent], answered_at: str | None) -> list[Step]:
    steps: list[tuple[datetime, str, Step]] = [
        (datetime.fromisoformat(e.created_at), e.id, (e.created_at, e)) for e in events
    ]
    if answered_at is not None:
        steps.append((datetime.fromisoformat(answered_at), "", (answered_at, None)))
    return [step for _, _, step in sorted(steps, key=lambda item: (item[0], item[1]))]


@dataclass
class _Fold:
    policy: MasteryPolicy
    level: int
    overridden: bool = False
    tracked: bool = False
    dismissed: bool = False
    answered: bool = False
    step: int = 0
    remembered: int = 0
    reviews: int = 0
    due: str | None = None
    first_review: str | None = None
    last: str | None = None

    @property
    def in_plan(self) -> bool:
        return planned(
            self.level, tracked=self.tracked, dismissed=self.dismissed, answered=self.answered
        )

    def interval(self) -> int:
        intervals = self.policy.intervals or (1,)
        return intervals[min(self.step, len(intervals) - 1)]

    def review(self, at: str, rating: Rating | None) -> None:
        if not self.in_plan:
            return
        self.reviews += 1
        self.first_review = self.first_review or at
        if rating == "remembered":
            self.step += 1
            if self.level >= EXPLAIN:
                self.remembered += 1
            if self.level == EXPLAIN and self.remembered >= self.policy.remembers_to_apply:
                self.level = APPLY
        elif rating == "forgot":
            self.step = 0
        self.due = _later(at, self.interval())

    def change(self, event: MasteryEvent | None) -> None:
        if event is None:
            self.answered = True
        elif event.kind == "override":
            self.level, self.overridden, self.dismissed = _clamp(event.level), True, False
        elif event.kind == "evaluation":
            self.level = max(self.level, _evaluated(event))
        elif event.kind == "track":
            self.tracked, self.dismissed = True, False
        elif event.kind == "dismiss":
            self.tracked, self.dismissed = False, True

    def apply(self, at: str, event: MasteryEvent | None) -> None:
        self.last = at
        if event is not None and event.kind == "review":
            self.review(at, event.rating)
            return
        before_level, before_plan = self.level, self.in_plan
        self.change(event)
        if self.level < EXPLAIN:
            self.remembered = 0
        if not self.in_plan:
            self.due, self.step = None, 0
        elif not before_plan or self.due is None or before_level < EXPLAIN <= self.level:
            self.due = _later(at, (self.policy.intervals or (1,))[0])


def compute_mastery(
    events: Iterable[MasteryEvent],
    *,
    seen: bool,
    answered_at: str | None = None,
    policy: MasteryPolicy = DEFAULT_POLICY,
) -> MasteryState:
    fold = _Fold(policy, SEEN if seen else UNSEEN)
    for at, event in _timeline(events, answered_at):
        fold.apply(at, event)
    return MasteryState(
        fold.level,
        fold.overridden,
        fold.due,
        fold.step,
        fold.remembered,
        fold.reviews,
        policy.policy_hash,
        fold.tracked,
        fold.dismissed,
        fold.answered,
        fold.first_review,
        fold.last,
    )


def is_due(state: MasteryState, now: str) -> bool:
    return state.due_at is not None and datetime.fromisoformat(
        state.due_at
    ) <= datetime.fromisoformat(now)
