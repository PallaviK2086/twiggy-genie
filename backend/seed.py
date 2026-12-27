import csv
import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import Base, SessionLocal, engine
from backend.guardrails import normalize_allergens
from backend.models import Dish, Restaurant


def _safe_float(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _safe_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return bool(value)


def _normalize_veg_type(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in {"veg", "vegetarian"}:
        return "veg"
    if val in {"egg", "eggetarian"}:
        return "egg"
    if val in {"nonveg", "non-veg", "non_veg", "non vegetarian"}:
        return "nonveg"
    return "unknown"


def _parse_allergens(raw: Any) -> tuple[list[str], bool]:
    if raw is None:
        return [], False
    if isinstance(raw, list):
        return normalize_allergens(raw), True
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return [], True
        parts = [p.strip() for p in stripped.replace(",", ";").split(";") if p.strip()]
        return normalize_allergens(parts), True
    return [], False


def _load_records(json_path: Path, csv_path: Path) -> list[dict]:
    if json_path.exists():
        with json_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    raise FileNotFoundError(f"Neither {json_path} nor {csv_path} exists.")


def seed_database(db: Session, data_dir: str | Path | None = None, force: bool = False) -> dict[str, int]:
    Base.metadata.create_all(bind=engine)
    existing_restaurants = db.query(Restaurant).count()
    existing_dishes = db.query(Dish).count()
    if not force and existing_restaurants >= 120 and existing_dishes >= 3000:
        return {"restaurants": existing_restaurants, "dishes": existing_dishes, "seeded": 0}

    root = Path(data_dir or settings.DATA_DIR)
    restaurants_raw = _load_records(root / "restaurants.json", root / "restaurants.csv")
    dishes_raw = _load_records(root / "dishes.json", root / "dishes.csv")

    r_count = 0
    for item in restaurants_raw:
        rid = str(item.get("id", "")).strip()
        if not rid:
            continue
        obj = db.get(Restaurant, rid)
        if not obj:
            obj = Restaurant(id=rid)
            db.add(obj)
        obj.name = str(item.get("name") or f"Restaurant {rid}").strip()
        obj.city = str(item.get("city") or "Bengaluru").strip()
        obj.cuisine = str(item.get("cuisine") or "Indian").strip()
        obj.description = str(item.get("description") or "").strip()
        obj.lat = _safe_float(item.get("lat"), 12.9716)
        obj.lng = _safe_float(item.get("lng"), 77.5946)
        obj.rating = _safe_float(item.get("rating"), 4.0)
        obj.open_hours = str(item.get("open_hours") or "10:00-23:00").strip()
        obj.is_open = _safe_bool(item.get("is_open"), True)
        obj.price_band = max(1, min(4, _safe_int(item.get("price_band"), 2)))
        r_count += 1

    db.flush()

    d_count = 0
    for item in dishes_raw:
        did = str(item.get("id", "")).strip()
        rid = str(item.get("restaurant_id", "")).strip()
        if not did or not rid:
            continue
        obj = db.get(Dish, did)
        if not obj:
            obj = Dish(id=did)
            db.add(obj)
        allergens, allergens_known = _parse_allergens(item.get("allergens"))
        obj.restaurant_id = rid
        obj.name = str(item.get("name") or f"Dish {did}").strip()
        obj.veg_type = _normalize_veg_type(item.get("veg_type"))
        obj.jain_friendly = _safe_bool(item.get("jain_friendly"), False)
        obj.spice_level = max(1, min(5, _safe_int(item.get("spice_level"), 2)))
        obj.allergens = allergens
        obj.allergens_known = allergens_known
        obj.price = max(1, _safe_int(item.get("price"), 200))
        obj.prep_minutes = max(5, _safe_int(item.get("prep_minutes"), 15))
        obj.rating = _safe_float(item.get("rating"), 4.0)
        d_count += 1

    db.commit()
    return {"restaurants": r_count, "dishes": d_count, "seeded": 1}


if __name__ == "__main__":
    with SessionLocal() as session:
        stats = seed_database(session, force=True)
        print(f"Seeded database: {stats}")
