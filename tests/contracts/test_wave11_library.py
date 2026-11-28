import sqlite3
from dataclasses import replace
from pathlib import Path

import httpx
from tests.contracts.test_zotero_local_writer import KEY, FakeZotero, entry

from litgleaner.adapters.zotero.library import LocalLibrary
from litgleaner.adapters.zotero.writer_local import ZoteroLocalLibrary


def test_second_pdf_note_update_and_attachment_deduplication():
    remote = FakeZotero()
    writer = ZoteroLocalLibrary({}, api_key=KEY, transport=httpx.MockTransport(remote))
    item = entry(translated_pdf=b"%PDF-translated", translated_pdf_filename="translated.pdf")
    first = writer.save(item)
    children = [
        obj["data"]
        for obj in remote.objects.values()
        if obj["data"].get("parentItem") == first.item_key
    ]
    assert sorted(child["title"] for child in children if child["itemType"] == "attachment") == [
        "Full Text PDF",
        "Translated PDF",
    ]
    count = len(remote.objects)
    writer.save(item)
    assert len(remote.objects) == count
    assert not [request for request in remote.requests if request.method == "PATCH"]
    updated = replace(item, note_html=item.note_html + "<p>User annotation</p>")
    writer.save(updated)
    notes = [
        obj["data"] for obj in remote.objects.values() if obj["data"].get("itemType") == "note"
    ]
    assert len(notes) == 1 and "User annotation" in notes[0]["note"]
    patches = [request for request in remote.requests if request.method == "PATCH"]
    assert len(patches) == 1 and "If-Unmodified-Since-Version" in patches[0].headers
    writer.close()


def test_sqlite_read_tag_ignores_deleted_items(tmp_path):
    path = tmp_path / "zotero.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript((Path(__file__).parents[1] / "fixtures/zotero/schema.sql").read_text())
        db.executescript(
            "CREATE TABLE tags(tagID INTEGER PRIMARY KEY,name TEXT);"
            "CREATE TABLE itemTags(itemID INTEGER,tagID INTEGER);"
            "INSERT INTO tags VALUES(1,'已读');"
            "INSERT INTO items(itemID,itemTypeID,libraryID,key) VALUES(1,22,1,'A'),(2,22,1,'B');"
            "INSERT INTO itemDataValues VALUES(1,'10.1000/read',NULL),(2,'10.1000/deleted',NULL);"
            "INSERT INTO itemData VALUES(1,8,1),(2,8,2);"
            "INSERT INTO itemTags VALUES(1,1),(2,1);"
            "INSERT INTO deletedItems(itemID) VALUES(2);"
        )
    assert LocalLibrary(tmp_path).read_identifiers() == ("10.1000/read",)


def test_local_api_read_tag_paginates():
    requests = []

    def remote(request):
        requests.append(request)
        if request.url.path == "/api/":
            return httpx.Response(200, headers={"Zotero-Server-ID": "offline"})
        assert request.url.params["tag"] == "已读"
        start = int(request.url.params["start"])
        return httpx.Response(
            200,
            json=[
                {
                    "key": str(index),
                    "data": {"itemType": "journalArticle", "DOI": f"10.1000/{index}"},
                }
                for index in range(start, min(start + 100, 101))
            ],
        )

    writer = ZoteroLocalLibrary({}, api_key=KEY, transport=httpx.MockTransport(remote))
    assert len(writer.read_identifiers()) == 101
    assert requests[-1].url.params["start"] == "100"
    writer.close()
