from infrastructure.check_playable import JamendoClient, make_result


class FakeClient:
    def __init__(self, track=None, probe=(True, 206, None)):
        self.track = track
        self.probe = probe

    def fetch_track(self, jamendo_id):
        return self.track

    def probe_stream(self, stream_url):
        return self.probe


def test_make_result_returns_playable_for_reachable_stream():
    result = make_result(
        {"recording_id": "r1", "jamendo_id": 123, "title": "A song"},
        FakeClient({
            "id": "123", "audio": "https://stream.example/audio.mp3",
            "audiodownload_allowed": False,
        }),
    )
    assert result["api_found"] is True
    assert result["is_playable"] is True
    assert result["probe_status"] == 206
    assert result["stream_url"] == "https://stream.example/audio.mp3"
    assert result["audiodownload_allowed"] is False


def test_make_result_handles_missing_jamendo_id_without_api_call():
    result = make_result({"recording_id": "r2", "jamendo_id": None, "title": "B song"}, FakeClient())
    assert result["api_found"] is False
    assert result["is_playable"] is False
    assert result["error_message"].startswith("missing_jamendo_id")


def test_make_result_handles_track_not_found():
    result = make_result({"recording_id": "r3", "jamendo_id": 456, "title": "C song"}, FakeClient())
    assert result["api_found"] is False
    assert result["error_message"].startswith("track_not_found")


def test_make_result_marks_unreachable_stream_not_playable():
    result = make_result(
        {"recording_id": "r4", "jamendo_id": 789, "title": "D song"},
        FakeClient({"id": "789", "audio": "https://stream.example/missing.mp3"}, (False, 404, "not found")),
    )
    assert result["api_found"] is True
    assert result["is_playable"] is False
    assert result["probe_status"] == 404


def test_make_result_keeps_download_permission_separate_from_streaming():
    result = make_result(
        {"recording_id": "r5", "jamendo_id": 100, "title": "E song"},
        FakeClient({"id": "100", "audio": "https://stream.example/audio.mp3", "audiodownload_allowed": False}),
    )
    assert result["is_playable"] is True
    assert result["audiodownload_allowed"] is False


def test_probe_stream_rejects_non_https_urls_without_network_call():
    client = JamendoClient("test", 2, "mp32", retries=0)
    try:
        ok, status, error = client.probe_stream("http://not-secure.example/audio.mp3")
    finally:
        client.close()
    assert ok is False
    assert status is None
    assert error.startswith("invalid_stream_url")
