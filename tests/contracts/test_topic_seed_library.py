import hashlib

from tests.contracts.test_zotero_local import FakeZotero

from litgleaner.adapters.zotero.library import LocalLibrary


def test_seed_collection_key_name_path_and_safe_snapshot(tmp_path):
    zot = FakeZotero(tmp_path)
    item = zot.item(
        "STUDY",
        title="Study",
        abstractNote="Abstract",
        DOI="10.1000/abc",
        publicationTitle="Journal",
        ISSN="0378-5955",
        archiveID="2601.00001",
    )
    zot.collection("Research", "ROOT", ())
    zot.collection("Seeds", "CHILD", (item,))
    zot.conn.execute("UPDATE collections SET parentCollectionID=1 WHERE key='CHILD'")
    zot.conn.commit()
    before = hashlib.sha256(zot.db.read_bytes()).hexdigest()
    reader = LocalLibrary(tmp_path)
    entries = reader.read_collection("ROOT/CHILD")
    assert entries == reader.read_collection("Research/Seeds")
    assert entries == reader.read_collection("CHILD") == reader.read_collection("Seeds")
    assert len(entries) == 1 and entries[0].title == "Study"
    assert entries[0].doi == "10.1000/abc" and entries[0].venue == "Journal"
    assert entries[0].issn == "0378-5955" and entries[0].preprint_id == "2601.00001"
    assert reader.read_collection("Missing") == ()
    assert reader.read_collection("Research/Missing") == ()
    assert hashlib.sha256(zot.db.read_bytes()).hexdigest() == before
    zot.conn.close()


def test_unavailable_collection_database_returns_empty(tmp_path):
    reader = LocalLibrary(tmp_path)
    assert reader.read_collection("Seeds") == ()


def test_collection_isolates_user_library_and_rejects_ambiguous_names(tmp_path):
    zot = FakeZotero(tmp_path)
    regular = zot.item("STUDY", title="Study")
    removed = zot.item("TRASH", title="Trash")
    note = zot.item("NOTE", "note", title="Note")
    group = zot.item("GROUP", title="Group paper", library=2)
    zot.trash(removed)
    zot.collection("Seeds", "FIRST", (regular, removed, note, group))
    zot.collection("Seeds", "SECOND", ())
    reader = LocalLibrary(tmp_path)
    assert reader.read_collection("Seeds") == ()
    assert [seed.title for seed in reader.read_collection("FIRST")] == ["Study"]
    assert reader.read_collection("' OR 1=1 --") == ()
    zot.conn.close()
    (tmp_path / "zotero.sqlite").write_bytes(b"invalid")
    assert reader.read_collection("Seeds") == ()
