"""The locator map: which country an area is in."""

from shapely.geometry import Point

from pixel_patrol.report.locator import home_country, load_countries, location_name

OPUK = (35.97, 45.03)  # southern Crimea
YELNYA = (33.16, 54.61)
KYIV = (30.52, 50.45)


def test_crimea_is_ukraine_occupied_by_russia():
    assert location_name(*OPUK) == "Ukraine (occupied by Russia)"
    country = home_country(*OPUK)
    assert country is not None and country.name == "Ukraine"
    russia = next(c for c in load_countries() if c.name == "Russia")
    assert not russia.geometry.contains(Point(*OPUK))


def test_other_places_keep_their_country():
    assert location_name(*YELNYA) == "Russia"
    assert location_name(*KYIV) == "Ukraine"
    assert location_name(-30.0, 40.0) == ""  # the open Atlantic
