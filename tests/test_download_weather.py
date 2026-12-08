import urllib
from unittest.mock import patch

from shapely.geometry import Point

from ride_demand.features.weather import download_weather, download_weather_with_retry


def test_download_weather_skips_if_file_exists(tmp_path):
    fake_file = (
        tmp_path / "data" / "external" / "weather" / "zone_1_weather_2021-01-01_to_2026-06-30.json"
    )
    fake_file.parent.mkdir(parents=True, exist_ok=True)
    fake_file.touch()

    with (
        patch("ride_demand.features.weather.PROJECT_ROOT", tmp_path),
        patch("ride_demand.features.weather.urllib.request.urlretrieve") as mock_urlretrieve,
    ):
        centroid = Point(-74.17400027276295, 40.691831206401346)
        location_id = 1
        test_file = download_weather(location_id, centroid, "2021-01-01", "2026-06-30")
        mock_urlretrieve.assert_not_called()
        assert test_file == fake_file


def test_download_weather_downloads_if_file_missing(tmp_path):
    with (
        patch("ride_demand.features.weather.PROJECT_ROOT", tmp_path),
        patch("ride_demand.features.weather.urllib.request.urlretrieve") as mock_urlretrieve,
    ):
        centroid = Point(-74.17400027276295, 40.691831206401346)
        location_id = 1
        test_file = download_weather(location_id, centroid, "2021-01-01", "2026-06-30")
        mock_urlretrieve.assert_called_once()
        expected_path = (
            tmp_path
            / "data"
            / "external"
            / "weather"
            / "zone_1_weather_2021-01-01_to_2026-06-30.json"
        )
        assert test_file == expected_path


def test_download_weather_downloads_with_retry(tmp_path):
    with (
        patch("ride_demand.features.weather.PROJECT_ROOT", tmp_path),
        patch("ride_demand.features.weather.urllib.request.urlretrieve") as mock_urlretrieve,
        patch("ride_demand.features.weather.time.sleep") as mock_sleep,
    ):
        centroid = Point(-74.17400027276295, 40.691831206401346)
        location_id = 1
        mock_urlretrieve.side_effect = [
            urllib.error.HTTPError(
                url="fake", code=429, msg="Too Many Requests", hdrs=None, fp=None
            ),
            None,
        ]
        test_file = download_weather_with_retry(location_id, centroid, "2021-01-01", "2026-06-30")

        assert mock_urlretrieve.call_count == 2

        assert mock_sleep.call_count == 2
        expected_path = (
            tmp_path
            / "data"
            / "external"
            / "weather"
            / "zone_1_weather_2021-01-01_to_2026-06-30.json"
        )
        assert test_file == expected_path
