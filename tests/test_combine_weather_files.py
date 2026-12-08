import json
from unittest.mock import patch

from ride_demand.features.weather import combine_weather_files


def test_combine_weather_files(tmp_path):
    fake_data = {
        "hourly": {
            "time": ["2021-01-01T00:00", "2021-01-01T01:00"],
            "temperature_2m": [3.9, 3.7],
            "precipitation": [0.0, 0.0],
            "rain": [0.0, 0.0],
            "snowfall": [0.0, 0.0],
            "wind_speed_10m": [12.6, 12.4],
        }
    }

    fake_file_path = (
        tmp_path / "data" / "external" / "weather" / "zone_1_weather_2021-01-01_to_2026-06-30.json"
    )
    fake_file_path.parent.mkdir(parents=True, exist_ok=True)

    with open(fake_file_path, "w") as f:
        json.dump(fake_data, f)

    with patch("ride_demand.features.weather.PROJECT_ROOT", tmp_path):
        location_list = [1]
        result = combine_weather_files(location_list, "2021-01-01", "2026-06-30")
        assert result.shape == (2, 7)
        assert (result["location_id"] == 1).all()
