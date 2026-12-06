from __future__ import annotations

import unittest

from simfleet_web.locations import LOCATION_CATALOG


class LocationCatalogTests(unittest.TestCase):
    def test_spain_catalog_contains_major_cities(self) -> None:
        spain = next(country for country in LOCATION_CATALOG if country["code"] == "ES")
        names = {city["name"] for city in spain["cities"]}
        self.assertGreaterEqual(len(names), 20)
        self.assertIn("Madrid", names)
        self.assertIn("Barcelona", names)
        self.assertIn("Valencia", names)


if __name__ == "__main__":
    unittest.main()
