import math
from typing import Tuple

from backend.config import settings

# Representative city centers matching the 6 dataset cities
CITY_CENTERS: dict[str, Tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


def resolve_user_coords(city: str | None, lat: float | None, lng: float | None) -> Tuple[float, float]:
    if lat is not None and lng is not None:
        return float(lat), float(lng)
    key = (city or "Bengaluru").strip().lower()
    return CITY_CENTERS.get(key, CITY_CENTERS["bengaluru"])


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_travel_minutes(
    restaurant_lat: float,
    restaurant_lng: float,
    restaurant_city: str,
    user_city: str | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> int:
    u_lat, u_lng = resolve_user_coords(user_city or restaurant_city, user_lat, user_lng)
    dist_km = haversine_km(u_lat, u_lng, restaurant_lat, restaurant_lng)
    # Deterministic urban courier model: 4 min dispatch/pickup + ~2.0 min per km (30 km/h average)
    # Capped sensibly for intra-city vs cross-city
    travel = round(4 + dist_km * 2.0)
    return max(5, travel)


def compute_dish_eta(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    restaurant_city: str,
    user_city: str | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> int:
    travel = compute_travel_minutes(
        restaurant_lat=restaurant_lat,
        restaurant_lng=restaurant_lng,
        restaurant_city=restaurant_city,
        user_city=user_city,
        user_lat=user_lat,
        user_lng=user_lng,
    )
    return int(prep_minutes) + travel


def compute_delivery_fee(subtotal: int) -> int:
    if subtotal <= 0:
        return 0
    if subtotal >= settings.FREE_DELIVERY_MIN_SUBTOTAL:
        return 0
    return settings.DEFAULT_DELIVERY_FEE
