from __future__ import annotations

import copy
import math
import random
from typing import Any


PUBLIC_OSRM_HOSTS = {
    "http://router.project-osrm.org",
    "https://router.project-osrm.org",
}


EXECUTION_SECONDS_PER_SIM_MIN = 4.3
TIME_SCALE = 60.0 / EXECUTION_SECONDS_PER_SIM_MIN
POLICY_PREFIX = "simfleet.common.lib.fleet.strategies.logisticfleetmanager."
POLICIES = {
    "S1 — Minimum Estimated Time": POLICY_PREFIX + "MinimumEstimatedTimeRequestBehaviour",
    "S2 — Minimum Workload": POLICY_PREFIX + "MinimumWorkloadRequestBehaviour",
    "S3 — Epsilon Constraint": POLICY_PREFIX + "EpsilonConstraintRequestBehaviour",
}
S1, S2, S3 = POLICIES.values()
FLEET_CLASS = "simfleet.common.lib.fleet.models.logisticfleetmanager.LogisticFleetManagerAgent"
TRANSPORT_CLASS = "simfleet.common.lib.transports.models.taxi.TaxiAgent"
CUSTOMER_CLASS = "simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent"
TRANSPORT_STRATEGY = "simfleet.common.lib.transports.strategies.taxi.FSMTaxiBehaviour"
CUSTOMER_STRATEGY = "simfleet.common.lib.customers.strategies.taxicustomer.AcceptFirstRequestBehaviour"
METRICS_CLASS = "simfleet.metrics.lib.mobilitystatistics.MobilityStatisticsClass"


def finite_number(value: Any, minimum: float = 0, strict: bool = False) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return False
    return math.isfinite(number) and (number > minimum if strict else number >= minimum)


def speed_to_config_value(speed_kmh: int | float) -> int:
    """Nominal km/h to integer accelerated km/h (half-up for nonnegative speeds)."""
    return math.floor(float(speed_kmh) * TIME_SCALE + 0.5)


TRANSPORT_TYPES: dict[str, dict[str, Any]] = {
    "truck": {
        "transport_icon": "truck",
        "customer_icon": "package",
        "osrm_profile": "driving",
        "speeds": {
            f"{speed} km/h": speed_to_config_value(speed)
            for speed in (40, 50, 80, 120)
        },
        "default_speed": speed_to_config_value(50),
    },
    "taxi": {
        "transport_icon": "taxi",
        "customer_icon": "customer",
        "osrm_profile": "driving",
        "speeds": {
            f"{speed} km/h": speed_to_config_value(speed)
            for speed in (40, 50, 80, 120)
        },
        "default_speed": speed_to_config_value(50),
    },
    "bike": {
        "transport_icon": "bike",
        "customer_icon": "package",
        "osrm_profile": "bike",
        "speeds": {
            f"{speed} km/h": speed_to_config_value(speed)
            for speed in (10, 15, 20)
        },
        "default_speed": speed_to_config_value(15),
    },
    "delivery": {
        "transport_icon": "customer",
        "customer_icon": "package",
        "osrm_profile": "foot",
        "speeds": {
            f"{speed} km/h": speed_to_config_value(speed)
            for speed in (5, 10)
        },
        "default_speed": speed_to_config_value(5),
    },
}


BASE_CONFIG: dict[str, Any] = {
    "fleets": [
        {
            "name": "fleet1",
            "password": "secret",
            "class": (
                "simfleet.common.lib.fleet.models.logisticfleetmanager."
                "LogisticFleetManagerAgent"
            ),
            "fleet_type": "logistic",
        }
    ],
    "transports": [],
    "customers": [],
    "stations": [],
    "stops": [],
    "lines": [],
    "vehicles": [],
    "simulation_name": "",
    "max_time": None,
    "coords": [40.4168, -3.7038],
    "zoom": 6,
    "transport_strategy": (
        "simfleet.common.lib.transports.strategies.taxi.FSMTaxiBehaviour"
    ),
    "customer_strategy": (
        "simfleet.common.lib.customers.strategies.taxicustomer."
        "AcceptFirstRequestBehaviour"
    ),
    "fleetmanager_strategy": "",
    "mobility_metrics": (
        "simfleet.metrics.lib.mobilitystatistics.MobilityStatisticsClass"
    ),
    "route_host": "http://router.project-osrm.org/",
    "fleetmanager_name": "fleetmanager",
    "fleetmanager_password": "fleetmanager_passwd",
    "host": "localhost",
    "http_port": 9000,
    "http_ip": "localhost",
}

# Educational template adapted from proposal 1: standard Truck catalogue speed (50 km/h).
# The historical 830-speed evidence remains unchanged in the regression fixtures.
PREDEFINED_CONFIG: dict[str, Any] = {'fleets': [{'name': 'fleet1',
             'password': 'secret',
             'class': 'simfleet.common.lib.fleet.models.logisticfleetmanager.LogisticFleetManagerAgent',
             'fleet_type': 'logistic'}],
 'transports': [{'class': 'simfleet.common.lib.transports.models.taxi.TaxiAgent',
                 'position': [39.45594456640764, -0.40754556655883795],
                 'name': 'transport1',
                 'speed': TRANSPORT_TYPES['truck']['default_speed'],
                 'osrm_profile': 'driving',
                 'fleet_type': 'logistic',
                 'icon': 'truck',
                 'password': 'secret',
                 'optional': {'fleet': 'fleet1@localhost', 'educational_workload': True}},
                {'class': 'simfleet.common.lib.transports.models.taxi.TaxiAgent',
                 'position': [39.45594456640764, -0.40754556655883795],
                 'name': 'transport2',
                 'speed': TRANSPORT_TYPES['truck']['default_speed'],
                 'osrm_profile': 'driving',
                 'fleet_type': 'logistic',
                 'icon': 'truck',
                 'password': 'secret',
                 'optional': {'fleet': 'fleet1@localhost', 'educational_workload': True}}],
 'customers': [{'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer1',
                'fleet_type': 'logistic',
                'delay': 5,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.4836403441484, -0.3271865844726563]},
               {'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer2',
                'fleet_type': 'logistic',
                'delay': 70,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.45866162554803, -0.39709568023681646]},
               {'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer3',
                'fleet_type': 'logistic',
                'delay': 230,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.44368334657621, -0.39323329925537115]},
               {'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer4',
                'fleet_type': 'logistic',
                'delay': 295,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.4958614080154, -0.37190437316894537]},
               {'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer5',
                'fleet_type': 'logistic',
                'delay': 90,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.449118315199826, -0.3346109390258789]},
               {'class': 'simfleet.common.lib.customers.models.taxicustomer.TaxiCustomerAgent',
                'position': [39.45594456640764, -0.40754556655883795],
                'name': 'customer6',
                'fleet_type': 'logistic',
                'delay': 150,
                'icon': 'package',
                'password': 'secret',
                'destination': [39.46793858882705, -0.4027605056762696]}],
 'stations': [],
 'stops': [],
 'lines': [],
 'vehicles': [],
 'simulation_name': 'valencia_contrastivo',
 'max_time': 380,
 'coords': [39.469707, -0.376335],
 'zoom': 12,
 'transport_strategy': 'simfleet.common.lib.transports.strategies.taxi.FSMTaxiBehaviour',
 'customer_strategy': 'simfleet.common.lib.customers.strategies.taxicustomer.AcceptFirstRequestBehaviour',
 'fleetmanager_strategy': 'simfleet.common.lib.fleet.strategies.logisticfleetmanager.MinimumEstimatedTimeRequestBehaviour',
 'mobility_metrics': 'simfleet.metrics.lib.mobilitystatistics.MobilityStatisticsClass',
 'route_host': 'http://router.project-osrm.org/',
 'fleetmanager_name': 'fleetmanager',
 'fleetmanager_password': 'fleetmanager_passwd',
 'host': 'localhost',
 'http_port': 9000,
 'http_ip': 'localhost'}

OPTIONS: dict[str, Any] = {
    "fleet_classes": {
        "Logistic Fleet Manager": (
            "simfleet.common.lib.fleet.models.logisticfleetmanager."
            "LogisticFleetManagerAgent"
        )
    },
    "transport_classes": {
        "Taxi / Truck": "simfleet.common.lib.transports.models.taxi.TaxiAgent"
    },
    "customer_classes": {
        "Taxi Customer / Package": (
            "simfleet.common.lib.customers.models.taxicustomer."
            "TaxiCustomerAgent"
        )
    },
    "transport_strategies": {
        "Taxi / Truck Behaviour": (
            "simfleet.common.lib.transports.strategies.taxi.FSMTaxiBehaviour"
        )
    },
    "customer_strategies": {
        "Accept First Request": (
            "simfleet.common.lib.customers.strategies.taxicustomer."
            "AcceptFirstRequestBehaviour"
        )
    },
    "fleetmanager_strategies": POLICIES,
    "epsilon_strategy": S3,
    "execution_seconds_per_sim_min": EXECUTION_SECONDS_PER_SIM_MIN,
    "time_scale": TIME_SCALE,
    "transport_types": TRANSPORT_TYPES,
    "transport_icons": ["truck", "taxi", "bike", "customer"],
    "customer_icons": ["package", "customer"],
}


def default_config() -> dict[str, Any]:
    return copy.deepcopy(BASE_CONFIG)


def predefined_config() -> dict[str, Any]:
    return copy.deepcopy(PREDEFINED_CONFIG)


def normalize_config(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Configuration must be a JSON object.")

    config = copy.deepcopy(value)
    fleets = config.get("fleets", [])
    if isinstance(fleets, dict):
        config["fleets"] = [fleets]
    elif not isinstance(fleets, list):
        config["fleets"] = []

    for key in ("transports", "customers", "stations", "stops", "lines", "vehicles"):
        if not isinstance(config.get(key), list):
            config[key] = []

    coords = config.get("coords")
    if isinstance(coords, str):
        parts = [part.strip() for part in coords.strip("[]").split(",")]
        if len(parts) == 2:
            try:
                config["coords"] = [float(parts[0]), float(parts[1])]
            except ValueError:
                pass

    route_host = str(config.get("route_host", "") or "")
    for transport in config["transports"]:
        if not isinstance(transport, dict):
            continue
        transport_type = infer_transport_type(transport)
        definition = TRANSPORT_TYPES[transport_type]
        transport.pop("transport_type", None)
        transport["icon"] = definition["transport_icon"]
        transport["osrm_profile"] = effective_osrm_profile(
            transport_type, route_host
        )

    for customer in config["customers"]:
        if isinstance(customer, dict):
            customer.pop("transport_type", None)
    return config


def validate_config(value: Any) -> list[dict[str, str]]:
    try:
        config = normalize_config(value)
    except ValueError as exc:
        return [{"path": "$", "message": str(exc)}]

    errors: list[dict[str, str]] = []

    def error(path: str, message: str) -> None:
        errors.append({"path": path, "message": message})

    if not str(config.get("simulation_name", "")).strip():
        error("simulation_name", "Simulation name is required.")
    if not finite_number(config.get("max_time"), strict=True):
        error("max_time", "Maximum time must be a finite positive number (execution seconds).")
    strategy = config.get("fleetmanager_strategy")
    if strategy not in POLICIES.values():
        error("fleetmanager_strategy", "Select one of the three educational strategies.")

    if len(config["fleets"]) != 1:
        error("fleets", "Exactly one educational fleet is required.")
    else:
        fleet = config["fleets"][0]
        if not isinstance(fleet, dict):
            error("fleets[0]", "Fleet must be an object.")
        else:
            for field in ("name", "class", "fleet_type"):
                if not isinstance(fleet.get(field), str) or not fleet[field].strip():
                    error(f"fleets[0].{field}", "This field is required.")
            if fleet.get("class") != FLEET_CLASS or fleet.get("fleet_type") != "logistic":
                error("fleets[0]", "Use the educational LogisticFleetManagerAgent and logistic fleet type.")
            if fleet.get("strategy") is not None and fleet.get("strategy") != strategy:
                error("fleets[0].strategy", "Fleet strategy conflicts with the global strategy.")
            optional = fleet.get("optional")
            if optional is None:
                optional = {}
            if not isinstance(optional, dict):
                error("fleets[0].optional", "Expected an object.")
            else:
                for key in optional.keys() - {"epsilon_time_s", "epsilon_workload_s"}:
                    error(f"fleets[0].optional.{key}", "Unsupported FleetManager option.")
                for key in ("epsilon_time_s", "epsilon_workload_s"):
                    path = f"fleets[0].optional.{key}"
                    val = optional.get(key)
                    if strategy == S3:
                        if key not in optional or not ((key == "epsilon_time_s" and val is None) or finite_number(val)):
                            error(path, "A finite non-negative tolerance is required; only time may be null.")
                    elif strategy in (S1, S2) and val is not None:
                        error(path, "Tolerance does not apply to S1/S2.")

    for field, expected in (("transport_strategy", TRANSPORT_STRATEGY),
                            ("customer_strategy", CUSTOMER_STRATEGY),
                            ("mobility_metrics", METRICS_CLASS)):
        if config.get(field, expected) != expected:
            error(field, "Not supported by the educational scenario.")

    fleet = config["fleets"][0] if len(config["fleets"]) == 1 and isinstance(config["fleets"][0], dict) else {}
    host = config.get("host")
    if not isinstance(host, str) or not host.strip():
        error("host", "XMPP host is required.")
    jid = f"{fleet.get('name')}@{host}"
    names: set[str] = {fleet["name"]} if isinstance(fleet.get("name"), str) else set()
    for key in ("stations", "stops", "lines", "vehicles"):
        if config[key]:
            error(key, "Not supported in the educational logistics scenario.")


    for collection in ("transports", "customers"):
        if not config[collection]:
            error(collection, f"At least one {collection[:-1]} is required.")
        for index, agent in enumerate(config[collection]):
            path = f"{collection}[{index}]"
            if not isinstance(agent, dict):
                error(path, "Agent must be an object.")
                continue
            raw_name = agent.get("name")
            name = raw_name.strip() if isinstance(raw_name, str) else ""
            if not name:
                error(f"{path}.name", "Name is required.")
            elif name in names:
                error(f"{path}.name", f"Duplicate name: {name}.")
            names.add(name)
            if not valid_position(agent.get("position")):
                error(f"{path}.position", "Position must be [latitude, longitude].")
            if collection == "customers" and not valid_position(agent.get("destination")):
                error(
                    f"{path}.destination",
                    "Destination must be [latitude, longitude].",
                )
            expected_class = TRANSPORT_CLASS if collection == "transports" else CUSTOMER_CLASS
            if agent.get("class") != expected_class:
                error(f"{path}.class", "Agent class is not supported by the educational core.")
            expected_strategy = TRANSPORT_STRATEGY if collection == "transports" else CUSTOMER_STRATEGY
            if agent.get("strategy") is not None and agent.get("strategy") != expected_strategy:
                error(f"{path}.strategy", "Unsupported agent strategy override.")
            if agent.get("fleet_type") != "logistic":
                error(f"{path}.fleet_type", "Expected logistic fleet type.")
            if "delay" in agent and agent["delay"] is not None and not finite_number(agent["delay"]):
                error(f"{path}.delay", "Delay must be finite and non-negative (execution seconds).")
            if collection == "transports":
                if not finite_number(agent.get("speed"), strict=True):
                    error(f"{path}.speed", "Speed must be a finite positive number (accelerated km/h).")
                optional = agent.get("optional")
                if not isinstance(optional, dict) or optional.get("educational_workload") is not True:
                    error(f"{path}.optional.educational_workload", "Educational workload must be true.")
                if not isinstance(optional, dict) or optional.get("fleet") != jid:
                    error(f"{path}.optional.fleet", "Transport must reference the configured FleetManager JID.")

    coords = config.get("coords")
    if coords not in (None, "") and not valid_position(coords):
        error("coords", "Coordinates must be [latitude, longitude].")

    for field in ("zoom", "http_port", "xmpp_port"):
        if field in config and config[field] not in (None, ""):
            try:
                number = int(config[field])
                if number < 0:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                error(field, "Value must be a non-negative integer.")

    return errors


def valid_position(value: Any) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return False
    try:
        latitude = float(value[0])
        longitude = float(value[1])
    except (TypeError, ValueError):
        return False
    return -90 <= latitude <= 90 and -180 <= longitude <= 180


def is_public_osrm_host(route_host: str) -> bool:
    normalized = str(route_host or "").strip().lower().rstrip("/")
    return not normalized or normalized in PUBLIC_OSRM_HOSTS


def infer_transport_type(agent: dict[str, Any]) -> str:
    icon = str(agent.get("icon", "")).strip().lower()
    return {
        "taxi": "taxi",
        "bike": "bike",
        "customer": "delivery",
    }.get(icon, "truck")


def effective_osrm_profile(transport_type: str, route_host: str) -> str:
    if is_public_osrm_host(route_host):
        return "driving"
    definition = TRANSPORT_TYPES.get(transport_type, TRANSPORT_TYPES["truck"])
    return str(definition["osrm_profile"])


def point_in_bbox(
    bbox: list[list[float]], mode: str = "random", rng: random.Random | None = None
) -> list[float]:
    if len(bbox) != 2 or not all(valid_position(point) for point in bbox):
        raise ValueError("BBox must contain two valid coordinate points.")
    latitude_min, latitude_max = sorted((float(bbox[0][0]), float(bbox[1][0])))
    longitude_min, longitude_max = sorted((float(bbox[0][1]), float(bbox[1][1])))
    if mode == "center":
        return [
            (latitude_min + latitude_max) / 2,
            (longitude_min + longitude_max) / 2,
        ]
    generator = rng or random
    return [
        generator.uniform(latitude_min, latitude_max),
        generator.uniform(longitude_min, longitude_max),
    ]
