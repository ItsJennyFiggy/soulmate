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


def test_rank_weights_trust_and_low_bitrate_mp3():
    from app.slskd import rank_results

    def resp(user, files, free=True):
        r = _resp(files, free=free)
        r["username"] = user
        return _norm_response(r)

    good_flac = resp("u1", [_file("a\\x.flac", size=80_000_000, length=200)])   # ~3200 kbps
    low_mp3 = resp("u2", [_file("b\\y.mp3", size=1_000_000, length=200)])       # 40 kbps -> counts 0
    trusted_mp3 = resp("u3", [_file("c\\z.mp3", size=8_000_000, length=200)])   # 320 kbps
    ranked = rank_results(
        [good_flac, low_mp3, trusted_mp3],
        weights={"free_slot": 1, "unlocked": 1, "lossless": 2, "avg_kbps": 0.01,
                 "trusted": 5, "queue_penalty": 0.01},
        trust={"u3": {"score": 1.0}},
        min_mp3_kbps=320,
    )
    # trusted 320kbps mp3 should beat untrusted low-bitrate mp3; flac still wins on lossless+kbps
    assert ranked[0]["username"] == "u1"
    assert ranked[1]["username"] == "u3"
    assert ranked[2]["username"] == "u2"


def test_user_trust_scores_completed_enqueues(settings, dbp, tmp_path):
    from app import db
    from app.trust import user_trust

    complete = tmp_path / "complete"
    (complete / "Album").mkdir(parents=True)
    (complete / "Album" / "song.flac").write_bytes(b"x")
    db.insert_enqueue(dbp, "q1", "gooduser", [{"filename": "a\\Album\\song.flac"}])
    db.insert_enqueue(dbp, "q2", "baduser", [{"filename": "b\\Album\\never.flac"}])
    trust = user_trust(dbp, complete)
    assert trust["gooduser"]["score"] == 1.0
    assert trust["baduser"]["score"] == 0.0
    assert trust["gooduser"]["completed"] == 1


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


@respx.mock
async def test_ping_hits_application_endpoint(tmp_path):
    route = respx.get("http://slskd.test/api/v0/application").mock(
        return_value=httpx.Response(200, json={"version": "0.22.0"}))
    s = Settings(data_dir=tmp_path, slskd_base_url="http://slskd.test", slskd_api_key="k")
    client = SlskdClient(s)
    out = await client.ping()
    assert out["connected"] is True
    assert out["version"] == "0.22.0"
    assert isinstance(out["latency_ms"], int)
    assert route.called
    await client.close()


@respx.mock
async def test_ping_reports_unreachable_slskd(tmp_path):
    respx.get("http://slskd.test/api/v0/application").mock(return_value=httpx.Response(503))
    s = Settings(data_dir=tmp_path, slskd_base_url="http://slskd.test", slskd_api_key="k")
    client = SlskdClient(s)
    out = await client.ping()
    assert out["connected"] is False
    assert "error" in out
    await client.close()


def test_queue_depth_counts_active_and_queued_only():
    from app.slskd import queue_depth

    payload = [
        {"username": "peer-a", "files": [
            {"filename": "a.flac", "state": "InProgress"},
            {"filename": "b.flac", "state": "Queued"},
            {"filename": "c.flac", "state": "Completed"},
        ]},
        {"username": "peer-b", "files": [
            {"filename": "d.flac", "state": "Errored"},
        ]},
        {"username": "peer-c", "files": []},  # no files recorded
    ]
    assert queue_depth(payload) == 2
    assert queue_depth([]) == 0
    assert queue_depth(None) == 0
    # user-level state (the mock payload shape) also counts
    assert queue_depth([{"username": "peer-d", "state": "Queued", "files": []}]) == 1

