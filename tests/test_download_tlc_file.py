from unittest.mock import patch

from ride_demand.ingestion.downloader import download_tlc_file


def test_download_tlc_file_skips_if_file_exists(tmp_path):
    fake_file = tmp_path / "data" / "bronze" / "fhvhv_tripdata_2021-01.parquet"
    fake_file.parent.mkdir(parents=True, exist_ok=True)
    fake_file.touch()

    with (
        patch("ride_demand.ingestion.downloader.PROJECT_ROOT", tmp_path),
        patch("ride_demand.ingestion.downloader.urllib.request.urlretrieve") as mock_urlretrieve,
    ):
        test_file = download_tlc_file("fhvhv", 2021, 1)
        mock_urlretrieve.assert_not_called()
        assert test_file == fake_file
