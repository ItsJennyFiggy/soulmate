from __future__ import annotations

import httpx
import respx

from app.settings import Settings
from app.slskd import SlskdClient, _norm_response, rank_results


def _resp(files, locked=(), free=True, queue=0):
    return {
        "username": "user",
        "hasFreeUploadSlot": free,
        "queueLength": queue,
        "lockedFileCount": len(locked),
        "lockedFiles": [{"filename": n} for n in locked],
        "files": files,
    }


def _file(name, size=1000, length=100, ext=None, locked=False):
    return {"filename": name, "size": size, "length": length,
            "extension": ext or name.rsplit(".", 1)[-1], "isLocked": locked}


def test_norm_response_marks_locked_and_computes_bitrate():
    r = _norm_response(_resp([
        _file("a\\Folder\\01.flac", size=8_000_000, length=200),
        _file("a\\Folder\\02.flac", locked=True),
    ], locked=["a\\Folder\\02.flac"]))
    f0, f1 = r["files"]
    assert f0["name"] == "a\\Folder\\01.flac"
    assert f0["extension"] == "flac"
    assert f0["bitrate"] == 320
    assert f0["locked"] is False
    assert f1["locked"] is True
    assert r["free_upload_slot"] is True


def test_rank_prefers_unlocked_lossless_with_free_slot():
    locked_flac = _resp([_file("x\\a.flac", locked=True)], locked=["x\\a.flac"], free=True)
    locked_flac["username"] = "lockeduser"
    good_mp3 = _resp([_file("y\\b.mp3")], free=True, queue=5)
    good_mp3["username"] = "mp3user"
    good_flac = _resp([_file("z\\c.flac"), _file("z\\d.flac")], free=True, queue=2)
    good_flac["username"] = "flacuser"
    ranked = rank_results([_norm_response(r) for r in (locked_flac, good_mp3, good_flac)])
    assert ranked[0]["username"] == "flacuser"   # lossless + complete folder first
    assert ranked[-1]["username"] == "lockeduser"  # fully locked folder last


@respx.mock
async def test_enqueue_uses_per_user_path_with_filename_field(tmp_path):
    route = respx.post("http://slskd.test/api/v0/transfers/downloads/someuser").mock(
        return_value=httpx.Response(201, json={"enqueued": [{"id": "x"}]})
    )
    s = Settings(data_dir=tmp_path, slskd_base_url="http://slskd.test", slskd_api_key="k")
    client = SlskdClient(s)
    out = await client.enqueue_downloads("someuser", [{"name": "a\\b.flac", "size": 10}])
    assert out == {"enqueued": [{"id": "x"}]}
    body = route.calls[0].request.content
    assert b'"filename": "a\\\\b.flac"' in body or b'"filename":"a\\\\b.flac"' in body
    await client.close()
