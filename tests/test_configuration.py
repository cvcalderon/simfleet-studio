from __future__ import annotations

import random
import unittest

from simfleet_web.configuration import (
    TRANSPORT_TYPES,
    default_config,
    effective_osrm_profile,
    is_public_osrm_host,
    normalize_config,
    point_in_bbox,
    predefined_config,
    speed_to_config_value,
    validate_config,
)


class ConfigurationTests(unittest.TestCase):
    def test_default_configuration_is_independent(self) -> None:
        first = default_config()
        second = default_config()
        first["fleets"][0]["name"] = "changed"
        self.assertEqual("fleet1", second["fleets"][0]["name"])

    def test_default_is_empty_and_predefined_is_ready_to_run(self) -> None:
        empty = default_config()
        predefined = predefined_config()
        self.assertEqual("", empty["simulation_name"])
        self.assertEqual([], empty["transports"])
        self.assertEqual([], empty["customers"])
        self.assertEqual(2, len(predefined["transports"]))
        self.assertEqual(6, len(predefined["customers"]))
        self.assertEqual([], validate_config(predefined))

    def test_normalize_accepts_single_fleet_object_and_preserves_unknown_fields(self) -> None:
        config = normalize_config(
            {
                "fleets": {"name": "fleet"},
                "transports": [],
                "customers": [],
                "custom_extension": {"enabled": True},
            }
        )
        self.assertEqual([{"name": "fleet"}], config["fleets"])
        self.assertEqual({"enabled": True}, config["custom_extension"])

    def test_validate_detects_duplicate_agents(self) -> None:
        config = default_config()
        agent = {
            "name": "transport1",
            "class": "example.Transport",
            "position": [39.4, -0.3],
        }
        config["transports"] = [agent, dict(agent)]
        errors = validate_config(config)
        self.assertTrue(any("Duplicate name" in item["message"] for item in errors))

    def test_validate_requires_customer_destination(self) -> None:
        config = default_config()
        config["customers"] = [
            {
                "name": "customer1",
                "class": "example.Customer",
                "position": [39.4, -0.3],
            }
        ]
        errors = validate_config(config)
        self.assertTrue(
            any(item["path"] == "customers[0].destination" for item in errors)
        )

    def test_point_in_bbox_center_and_seeded_random(self) -> None:
        bbox = [[10.0, 20.0], [12.0, 24.0]]
        self.assertEqual([11.0, 22.0], point_in_bbox(bbox, "center"))
        point = point_in_bbox(bbox, "random", random.Random(7))
        self.assertGreaterEqual(point[0], 10.0)
        self.assertLessEqual(point[0], 12.0)
        self.assertGreaterEqual(point[1], 20.0)
        self.assertLessEqual(point[1], 24.0)

    def test_transport_speed_conversion_uses_educational_scale(self) -> None:
        for speed in (5, 10, 15, 20, 40, 50, 80, 120):
            self.assertEqual(int(speed * 60 / 4.3 + 0.5), speed_to_config_value(speed))

    def test_public_osrm_host_forces_driving_profile(self) -> None:
        self.assertTrue(is_public_osrm_host(""))
        self.assertTrue(is_public_osrm_host("http://router.project-osrm.org/"))
        self.assertTrue(is_public_osrm_host("https://router.project-osrm.org"))
        self.assertEqual(
            "driving",
            effective_osrm_profile(
                "bike", "http://router.project-osrm.org/"
            ),
        )
        self.assertEqual(
            "bike",
            effective_osrm_profile("bike", "http://localhost:5001/"),
        )
        self.assertEqual(
            "foot",
            effective_osrm_profile("delivery", "http://localhost:5002/"),
        )

    def test_transport_type_icons_and_profiles_match_the_generator_rules(self) -> None:
        expected = {
            "truck": ("truck", "package", "driving"),
            "taxi": ("taxi", "customer", "driving"),
            "bike": ("bike", "package", "bike"),
            "delivery": ("customer", "package", "foot"),
        }
        actual = {
            name: (
                definition["transport_icon"],
                definition["customer_icon"],
                definition["osrm_profile"],
            )
            for name, definition in TRANSPORT_TYPES.items()
        }
        self.assertEqual(expected, actual)

    def test_normalize_applies_transport_and_customer_rules(self) -> None:
        config = default_config()
        config["route_host"] = "http://localhost:5000/"
        config["transports"] = [
            {
                "name": "bike1",
                "class": "example.Transport",
                "position": [39.4, -0.3],
                "speed": 250,
                "icon": "bike",
            },
            {
                "name": "courier1",
                "class": "example.Transport",
                "position": [39.4, -0.3],
                "speed": 80,
                "icon": "customer",
            },
        ]
        config["customers"] = [
            {
                "name": "taxi-customer",
                "class": "example.Customer",
                "position": [39.4, -0.3],
                "destination": [39.5, -0.2],
                "icon": "customer",
            }
        ]

        normalized = normalize_config(config)

        self.assertEqual("bike", normalized["transports"][0]["icon"])
        self.assertEqual("bike", normalized["transports"][0]["osrm_profile"])
        self.assertEqual("customer", normalized["transports"][1]["icon"])
        self.assertEqual("foot", normalized["transports"][1]["osrm_profile"])
        self.assertEqual("customer", normalized["customers"][0]["icon"])
        self.assertTrue(
            all(
                "transport_type" not in agent
                for agent in normalized["transports"] + normalized["customers"]
            )
        )

    def test_normalize_removes_legacy_transport_type_keys(self) -> None:
        config = default_config()
        config["transports"] = [
            {
                "name": "delivery1",
                "class": "example.Transport",
                "position": [39.4, -0.3],
                "speed": 80,
                "transport_type": "delivery",
                "icon": "customer",
            }
        ]
        config["customers"] = [
            {
                "name": "package1",
                "class": "example.Customer",
                "position": [39.4, -0.3],
                "destination": [39.5, -0.2],
                "transport_type": "delivery",
                "icon": "package",
            }
        ]

        normalized = normalize_config(config)

        self.assertNotIn("transport_type", normalized["transports"][0])
        self.assertNotIn("transport_type", normalized["customers"][0])


if __name__ == "__main__":
    unittest.main()
