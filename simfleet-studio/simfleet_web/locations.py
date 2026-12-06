from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


SPAIN_CITIES: list[dict[str, Any]] = [
    {"name": "A Coruña", "coords": [43.3623, -8.4115], "zoom": 12},
    {"name": "Alicante", "coords": [38.3452, -0.4810], "zoom": 12},
    {"name": "Barcelona", "coords": [41.3874, 2.1686], "zoom": 12},
    {"name": "Bilbao", "coords": [43.2630, -2.9350], "zoom": 12},
    {"name": "Córdoba", "coords": [37.8882, -4.7794], "zoom": 12},
    {"name": "Gijón", "coords": [43.5322, -5.6611], "zoom": 12},
    {"name": "Granada", "coords": [37.1773, -3.5986], "zoom": 12},
    {"name": "Las Palmas de Gran Canaria", "coords": [28.1235, -15.4363], "zoom": 12},
    {"name": "Madrid", "coords": [40.4168, -3.7038], "zoom": 12},
    {"name": "Málaga", "coords": [36.7213, -4.4214], "zoom": 12},
    {"name": "Murcia", "coords": [37.9922, -1.1307], "zoom": 12},
    {"name": "Palma", "coords": [39.5696, 2.6502], "zoom": 12},
    {"name": "Pamplona", "coords": [42.8125, -1.6458], "zoom": 12},
    {"name": "Salamanca", "coords": [40.9701, -5.6635], "zoom": 12},
    {"name": "Santa Cruz de Tenerife", "coords": [28.4636, -16.2518], "zoom": 12},
    {"name": "Seville", "coords": [37.3891, -5.9845], "zoom": 12},
    {"name": "Valencia", "coords": [39.4699, -0.3763], "zoom": 12},
    {"name": "Valladolid", "coords": [41.6523, -4.7245], "zoom": 12},
    {"name": "Vigo", "coords": [42.2406, -8.7207], "zoom": 12},
    {"name": "Vitoria-Gasteiz", "coords": [42.8467, -2.6727], "zoom": 12},
    {"name": "Zaragoza", "coords": [41.6488, -0.8891], "zoom": 12},
]

LOCATION_CATALOG = [{"name": "Spain", "code": "ES", "cities": SPAIN_CITIES}]


class GeocodingError(RuntimeError):
    pass


def geocode_city(query: str) -> dict[str, Any] | None:
    parameters = urlencode(
        {"q": query, "format": "jsonv2", "addressdetails": 1, "limit": 1}
    )
    request = Request(
        f"https://nominatim.openstreetmap.org/search?{parameters}",
        headers={"User-Agent": "MultiAgentSimulator/0.1"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise GeocodingError("The public city service is unavailable.") from exc

    if not payload:
        return None
    item = payload[0]
    return {
        "name": item.get("display_name", query),
        "coords": [float(item["lat"]), float(item["lon"])],
        "zoom": 12,
        "source": "nominatim",
    }
