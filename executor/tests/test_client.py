from agent.client import ExecutorClient


def test_download_material_reuses_existing_immutable_cache_file(tmp_path) -> None:
    destination = tmp_path / "asset-1" / "video.mp4"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"already-downloaded")

    client = ExecutorClient.__new__(ExecutorClient)

    class UnexpectedHttpClient:
        def stream(self, *_: object, **__: object):
            raise AssertionError("existing cache file must not be downloaded or replaced")

    client.client = UnexpectedHttpClient()

    result = client.download_material("/assets/asset-1/video", destination)

    assert result == destination
    assert destination.read_bytes() == b"already-downloaded"
