"""按任务键前缀统计状态：调研进度只读计数，前缀必须精确匹配。"""

import pytest

from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.store import JobSpec


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'counts.db'}"
    upgrade_database(url)
    result = SqlStore(url)
    yield result
    result.dispose()


def test_counts_group_by_status_and_match_prefix_exactly(store):
    for key in ("p:run:1:triage:a", "p:run:1:triage:b", "p:run:1:triage:c", "p:run:1:parse:a"):
        store.jobs.enqueue(JobSpec(key, "survey_child", {}), "t")
    store.jobs.enqueue(JobSpec("pXrun:1:triage:z", "survey_child", {}), "t")
    store.jobs.mark_done("p:run:1:triage:a", "t")
    store.jobs.mark_dead("p:run:1:triage:b", "boom", "t")
    assert store.jobs.count_by_prefix("p:run:1:triage:") == {"done": 1, "dead": 1, "pending": 1}
    assert store.jobs.count_by_prefix("p:run:1:parse:") == {"pending": 1}
    assert store.jobs.count_by_prefix("p:run:2:") == {}
