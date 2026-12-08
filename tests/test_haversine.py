import pytest

from ride_demand.features.geo import haversine_distance


def test_haversine_distance_central_park_to_jfk():
    distance = haversine_distance(40.7789, -73.9692, 40.6413, -73.7781)
    assert distance == pytest.approx(13.8, rel=0.05)


def test_haversine_distance_same_point_is_zero():
    distance = haversine_distance(40.7789, -73.9692, 40.7789, -73.9692)
    assert distance == pytest.approx(0.00, abs=0.05)
