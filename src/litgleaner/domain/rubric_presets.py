from litgleaner.domain.base import FrozenModel
from litgleaner.domain.rubric import Dimension, Rubric


def _dimension(
    key: str,
    label: str,
    question: str,
    anchors: tuple[str, str, str],
    *,
    weight: int = 20,
    fulltext: bool = False,
) -> Dimension:
    return Dimension(
        key=key,
        label=label,
        question=question,
        weight=weight,
        requires_fulltext=fulltext,
        anchors=dict(zip(("0", "3", "5"), anchors, strict=True)),
    )


DIMENSION_POOL = (
    _dimension(
        "relevance",
        "相关性",
        "这篇论文和当前研究主题有多接近？",
        ("完全无关", "同领域，可借鉴", "直接解决主题的核心问题"),
        weight=35,
        fulltext=False,
    ),
    _dimension(
        "novelty",
        "创新性",
        "是否提出了新方法或新发现？",
        ("重复已有工作", "对已有方法有实质改进", "提出全新思路并显著突破"),
        weight=25,
        fulltext=False,
    ),
    _dimension(
        "evidence",
        "证据可信度",
        "实验设计、基线对比和数据是否支撑其结论？",
        ("没有实证", "有基线对比但存在明显局限", "设计严谨且结果可复现"),
        weight=20,
        fulltext=True,
    ),
    _dimension(
        "reusability",
        "可复用性",
        "方法、代码或数据能否用到我的研究中？",
        ("无法复用", "方法可借鉴但需较多适配", "代码和数据公开，可以直接使用"),
        weight=20,
        fulltext=True,
    ),
    _dimension(
        "transferability",
        "跨域迁移",
        "核心思路能否迁移到不同的问题？",
        ("仅适用于原场景", "有可迁移的组件", "机制可直接迁移"),
    ),
    _dimension(
        "theoretical_depth",
        "理论深度",
        "是否解释了现象的机制与成立条件？",
        ("没有解释", "给出部分机制", "推导清晰且明确边界"),
    ),
    _dimension(
        "synthesis_value",
        "综述价值",
        "是否梳理脉络、争议与研究缺口？",
        ("没有梳理", "比较了主要思路", "形成可用的领域框架"),
    ),
    _dimension(
        "compute_feasibility",
        "计算可行性",
        "算力、时间和数据需求是否明确且可满足？",
        ("资源要求不可行", "需要额外资源", "常规资源即可复现"),
        fulltext=True,
    ),
    _dimension(
        "benchmark_value",
        "基准价值",
        "评测协议是否公平、可复用且覆盖关键指标？",
        ("无有效基准", "可作部分参考", "提供可靠可复用的基准"),
        fulltext=True,
    ),
    _dimension(
        "clarity",
        "表达清晰度",
        "问题、方法与结论之间的关系是否容易核查？",
        ("难以辨认", "主要结论清楚", "假设与证据链清晰"),
    ),
)
_DIMENSIONS = {dim.key: dim for dim in DIMENSION_POOL}


class RubricPreset(FrozenModel):
    id: str
    name: str
    summary: str
    rubric: Rubric


def _preset(preset_id: str, name: str, summary: str, weights: dict[str, int]) -> RubricPreset:
    rubric = Rubric.model_validate(
        {
            "id": preset_id,
            "metric": {"key": "reading_value", "label": "阅读价值分", "range": (0, 100)},
            "levels": {"min": 0, "max": 5},
            "dimensions": tuple(
                _DIMENSIONS[key].model_copy(update={"weight": weight})
                for key, weight in weights.items()
            ),
            "gates": ({"dimension": "relevance", "min_level": 2},),
            "tiers": (
                {"key": "must_read", "label": "必读", "min_score": 80},
                {"key": "digest", "label": "周报", "min_score": 60},
                {"key": "drop", "label": "不推送", "min_score": 0},
            ),
            "provisional": {"tier": "need_fulltext", "min_score": 60},
        }
    )
    return RubricPreset(id=preset_id, name=name, summary=summary, rubric=rubric)


RUBRIC_PRESETS = (
    _preset(
        "default",
        "均衡科研",
        "兼顾相关性、创新性、证据与复用。",
        {"relevance": 35, "novelty": 25, "evidence": 20, "reusability": 20},
    ),
    _preset(
        "survey_foundations",
        "开题综述与奠基",
        "优先了解理论脉络和领域缺口。",
        {"relevance": 30, "synthesis_value": 30, "theoretical_depth": 25, "clarity": 15},
    ),
    _preset(
        "engineering_repro",
        "工程复现与打榜",
        "优先考虑评测质量、复现资源和复用。",
        {
            "relevance": 20,
            "reusability": 25,
            "evidence": 15,
            "benchmark_value": 25,
            "compute_feasibility": 15,
        },
    ),
    _preset(
        "cross_domain",
        "跨界找灵感",
        "优先考虑方法迁移与新思路。",
        {"relevance": 15, "transferability": 40, "novelty": 30, "theoretical_depth": 15},
    ),
)
