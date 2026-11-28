"""旧迁移升级到最新版本时，逐项核对明确允许的变化。"""

import re

from ulid import ULID

FTS_RAW_COLUMNS = "rowid,kind,id,paper_id,page,authorship,source_version,title,text"
_SEARCH_TRIGGERS = ("search_", "qa_search_", "knowledge_search_")
_NORMALIZE = "litgleaner_search_normalize_v1"

QA_THREAD_TRIGGERS = {"qa_validate_thread"}
AUDIT_TRIGGERS = {"miss_log_no_update", "miss_log_no_delete"}
MEMORY_TRIGGERS = {
    f"memory_{kind}_{event}"
    for kind in ("answer_card", "canvas", "node", "edge")
    for event in ("insert", "update", "delete")
}
CANVAS_TABLES = {"canvas", "canvas_node", "canvas_edge", "canvas_note_revision"}
CANVAS_TRIGGERS = {
    f"canvas_note_revision_no_{action}" for action in ("update", "delete", "replace")
}

CAPTURE_TABLES = {"source_capture_attempt", "source_capture_input"}
LEARNING_TABLES = {
    "explanation",
    "answer_card",
    "answer_evaluation",
    "mastery_event",
    "paper_correction",
    "concept_link",
    "concept_merge_candidate",
    "concept_decision",
}
LEARNING_TRIGGERS = {
    f"{table}_no_{event}" for table in sorted(LEARNING_TABLES) for event in ("update", "delete")
}

CAPTURE_TRIGGERS = {
    "source_capture_attempt_transition",
    "source_capture_attempt_no_replace",
    "source_capture_input_append",
    "source_capture_input_no_update",
    "source_capture_input_no_delete",
}

RELATION_TRIGGERS = {
    "memory_admission_no_update",
    "memory_admission_no_delete",
    "memory_admission_no_replace",
    "memory_admission_rowid",
    "relate_batch_no_update",
    "relate_batch_no_delete",
    "relate_batch_no_replace",
    "relate_batch_rowid",
    "relate_batch_json",
    "paper_relation_no_update",
    "paper_relation_no_delete",
    "paper_relation_no_replace",
    "paper_relation_rowid",
    "paper_relation_json",
    "paper_relation_source",
    "paper_relation_evidence",
    "paper_relation_supersession_insert",
    "paper_relation_supersession_update",
    "paper_relation_library",
}


def assert_feedback_extension(before, after, keys, current_keys):
    """校验旧字段原样保留，额外只含两个NULL列和指定FK。"""
    assert after == [(*row, None, None) for row in before]
    old = {tuple(row[2:]) for row in keys}
    expected = old | {("paper_relation", "relation_id", "id", "NO ACTION", "NO ACTION", "NONE")}
    assert {tuple(row[2:]) for row in current_keys} == expected
    assert len(current_keys) == len(keys) + 1


def assert_search_upgrade_triggers(before, current):
    """普通触发器SQL原样；搜索同名且显式保护UDF与两个规范副本。"""
    for name, sql in before.items():
        assert name in current
        upgraded = current[name]
        if not name.startswith(_SEARCH_TRIGGERS):
            assert upgraded == _legacy_trigger(name, sql)
            continue
        assert upgraded.count(f"BEGIN SELECT {_NORMALIZE}(NULL);") == 1
        inserts = sql.count("INSERT INTO memory_fts")
        assert upgraded.count("INSERT INTO memory_fts") == inserts
        if inserts:
            columns = FTS_RAW_COLUMNS.removeprefix("rowid,") + ",search_title,search_text"
            assert upgraded.count(f"INSERT INTO memory_fts({columns})") == inserts
            assert upgraded.count(f"{_NORMALIZE}(projected.title)") == inserts
            assert upgraded.count(f"{_NORMALIZE}(projected.text)") == inserts
        assert _restore_search_trigger(upgraded, inserts) == sql


def _legacy_trigger(name, sql):
    if name == "knowledge_immutable_concept_occurrence":
        fields = (
            "concept_id",
            "paper_id",
            "role",
            "definition",
            "page",
            "bbox",
            "verified",
            "input_hash",
            "producer_version",
            "created_at",
        )
        same = " AND ".join(f"NEW.{field} IS OLD.{field}" for field in fields)
        condition = f"WHEN NOT (OLD.kind IS NULL AND NEW.kind IS NOT NULL AND {same}) "
        assert sql.count("BEGIN SELECT") == 1
        return sql.replace("BEGIN SELECT", condition + "BEGIN SELECT", 1)
    if name == "qa_validate_identity":
        assert sql.count("role IS NOT new.role OR") == 1
        return sql.replace(
            "role IS NOT new.role OR", "thread_id IS NOT new.thread_id OR role IS NOT new.role OR"
        )
    if name == "qa_validate_parent":
        assert sql.count("paper_id=new.paper_id") == 1
        return sql.replace(
            "paper_id=new.paper_id", "paper_id IS new.paper_id AND thread_id=new.thread_id"
        )
    return sql


def assert_qa_thread_extension(before, after):
    assert len(before) == len(after)
    assert before == [row[:-1] for row in after]
    threads = {}
    for original, upgraded in zip(before, after, strict=True):
        assert len(original) == 9 and len(upgraded) == 10
        thread_id = upgraded[-1]
        assert str(ULID.from_str(thread_id)) == thread_id
        paper_id = original[1]
        assert threads.setdefault(paper_id, thread_id) == thread_id
    assert len(set(threads.values())) == len(threads)


def assert_qa_thread_snapshots(before, after):
    assert before.keys() == after.keys()
    assert_qa_thread_extension(before["qa_message"], after["qa_message"])
    for table in before.keys() - {"qa_message"}:
        assert_added_columns(table, before[table], after[table])


def _assert_qa_thread_definition(before, after, *, threaded=True):
    original, _old_rootpage = before
    upgraded, rootpage = after
    original = re.sub(r"\s+", "", original)
    upgraded = re.sub(r"\s+", "", upgraded).replace('"qa_message"', "qa_message")
    replacements = [
        ("idVARCHARPRIMARYKEYNOTNULL,", "idVARCHARNOTNULL,"),
        ("parent_idVARCHARREFERENCESqa_message(id),", "parent_idVARCHAR,"),
        ("created_atVARCHARNOTNULL,", "created_atVARCHARNOTNULL,PRIMARYKEY(id),"),
    ]
    if threaded:
        replacements.extend(
            [
                ("paper_idVARCHARREFERENCESpaper(id),", "paper_idVARCHARNOTNULL,"),
                ("thread_idVARCHARNOTNULLREFERENCESqa_thread(id),", ""),
                ("UNIQUE(thread_id,request_id)", "UNIQUE(paper_id,request_id)"),
            ]
        )
    else:
        replacements.append(
            ("paper_idVARCHARNOTNULLREFERENCESpaper(id),", "paper_idVARCHARNOTNULL,")
        )
    for current, previous in replacements:
        assert upgraded.count(current) == 1
        upgraded = upgraded.replace(current, previous, 1)
    upgraded = upgraded[:-1] + (
        ",FOREIGNKEY(paper_id)REFERENCESpaper(id),FOREIGNKEY(parent_id)REFERENCESqa_message(id))"
    )
    assert upgraded == original
    assert type(rootpage) is int and rootpage > 0


def _assert_qa_thread_preserved(
    before, after, keys, current_keys, *, definitions, current_definitions
):
    assert_qa_thread_extension(before, after)
    original = {tuple(row[2:]) for row in keys}
    extra = ("qa_thread", "thread_id", "id", "NO ACTION", "NO ACTION", "NONE")
    assert {tuple(row[2:]) for row in current_keys} == original | {extra}
    assert len(current_keys) == len(keys) + 1
    _assert_qa_thread_definition(definitions, current_definitions)


def assert_legacy_roundtrip(before, after):
    rows, keys, definitions, triggers = before
    current_rows, current_keys, current_definitions, current_triggers = after
    assert rows == current_rows and keys == current_keys and triggers == current_triggers
    assert definitions.keys() == current_definitions.keys()
    _assert_qa_thread_definition(
        definitions["qa_message"], current_definitions["qa_message"], threaded=False
    )
    assert {key: value for key, value in definitions.items() if key != "qa_message"} == {
        key: value for key, value in current_definitions.items() if key != "qa_message"
    }


def _restore_search_trigger(upgraded, inserts):
    """独立逆还原0020包装，确保原始DELETE、WHERE与八列投影逐字保留。"""
    columns = FTS_RAW_COLUMNS.removeprefix("rowid,")
    prefix = (
        f"INSERT INTO memory_fts({columns},search_title,search_text) "
        f"SELECT projected.*,{_NORMALIZE}(projected.title),"
        f"{_NORMALIZE}(projected.text) FROM (WITH projected({columns}) AS ("
    )
    suffix = ") SELECT * FROM projected) AS projected"
    wrapped = re.compile(re.escape(prefix) + "(.*?)" + re.escape(suffix), re.DOTALL)
    restored = upgraded.replace(f"BEGIN SELECT {_NORMALIZE}(NULL);", "BEGIN ", 1)
    restored, count = wrapped.subn(
        lambda match: f"INSERT INTO memory_fts({columns}) " + match[1], restored
    )
    assert count == inserts
    return restored


def _assert_search_index_definition(before, current):
    original, _rootpage = before
    upgraded, rootpage = current
    old_columns = "title,text,tokenize='trigram'"
    new_columns = "title UNINDEXED,text UNINDEXED,search_title,search_text,tokenize='trigram'"
    assert original.count(old_columns) == 1
    assert upgraded == original.replace(old_columns, new_columns, 1)
    assert type(rootpage) is int and rootpage >= 0


def _assert_unpriced_cost_definition(before, current):
    """0025 只去掉 cost_usd 的 NOT NULL（ADR 0013），不重建表、根页不变。"""
    original, rootpage = before
    upgraded, current_rootpage = current
    assert original.count("cost_usd FLOAT NOT NULL") == 1
    assert upgraded == original.replace("cost_usd FLOAT NOT NULL", "cost_usd FLOAT", 1)
    assert current_rootpage == rootpage


def _assert_wait_source_definition(before, current):
    original, rootpage = before
    upgraded, current_rootpage = current
    extension = ", wait_source VARCHAR"
    assert original.count(extension) == 0
    assert upgraded.count(extension) == 1
    assert upgraded.replace(extension, "", 1) == original
    assert current_rootpage == rootpage


_KIND_EXTENSION = (
    ", kind VARCHAR CONSTRAINT ck_concept_kind CHECK "
    "(kind IS NULL OR kind IN ('method','dataset','metric','task','theory','tool','other'))"
)
_SOURCE_EXTENSION = (
    ", source VARCHAR NOT NULL DEFAULT 'model' CONSTRAINT ck_concept_merge_source CHECK "
    "((source='model' AND guide_id IS NOT NULL) OR (source='rule' AND guide_id IS NULL))"
)
_FULLTEXT_EXTENSION = (
    ", source_sha256 VARCHAR, source_format VARCHAR CONSTRAINT ck_fulltext_source_format "
    "CHECK (source_format IS NULL OR source_format IN ('html', 'jats_xml')), "
    "source_provider VARCHAR"
)
ADDED_COLUMN_VALUES = {"job": None, "concept_occurrence": None, "concept_merge_candidate": "model"}


def _assert_extended_definition(before, current, extension, rewrites=()):
    original, rootpage = before
    upgraded, current_rootpage = current
    assert original.count(extension) == 0 and upgraded.count(extension) == 1
    restored = upgraded.replace(extension, "", 1)
    for old, new in rewrites:
        assert restored.count(new) == 1
        restored = restored.replace(new, old, 1)
    assert restored == original
    assert current_rootpage == rootpage


def assert_added_columns(table, before, after):
    if table == "fulltext":
        assert after == [(*row, None, None, None) for row in before]
    elif table in ADDED_COLUMN_VALUES:
        assert after == [(*row, ADDED_COLUMN_VALUES[table]) for row in before]
    else:
        assert before == after


def _assert_definition(table, before, current):
    if table == "memory_fts":
        _assert_search_index_definition(before, current)
    elif table == "llm_call":
        _assert_unpriced_cost_definition(before, current)
    elif table == "job":
        _assert_wait_source_definition(before, current)
    elif table == "concept_occurrence":
        _assert_extended_definition(before, current, _KIND_EXTENSION)
    elif table == "concept_merge_candidate":
        rewrite = ("guide_id VARCHAR NOT NULL,", "guide_id VARCHAR,")
        _assert_extended_definition(before, current, _SOURCE_EXTENSION, (rewrite,))
    elif table == "fulltext":
        _assert_extended_definition(before, current, _FULLTEXT_EXTENSION)
    else:
        assert before == current


def assert_legacy_preserved(before, after, keys, current_keys, *, definitions, current_definitions):
    assert before.keys() == after.keys() == keys.keys() == current_keys.keys()
    for table in before:
        if table == "qa_message":
            _assert_qa_thread_preserved(
                before[table],
                after[table],
                keys[table],
                current_keys[table],
                definitions=definitions[table],
                current_definitions=current_definitions[table],
            )
            continue
        if table != "feedback":
            assert_added_columns(table, before[table], after[table])
            assert keys[table] == current_keys[table]
            _assert_definition(table, definitions[table], current_definitions[table])
            continue
        assert_feedback_extension(before[table], after[table], keys[table], current_keys[table])
        sql, rootpage = current_definitions[table]
        for fragment in (
            ", relation_id VARCHAR REFERENCES paper_relation(id)",
            ", payload TEXT CHECK(payload IS NULL OR CASE WHEN json_valid(payload) "
            "THEN json_type(payload)='object' ELSE 0 END)",
        ):
            assert sql.count(fragment) == 1
            sql = sql.replace(fragment, "", 1)
        assert (sql, rootpage) == definitions[table]
