import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.commerce_service import ORDER_FLOW
from backend.config import settings
from backend.database import SessionLocal
from backend.models import Order


def advance_orders_once(db: Session, interval_seconds: int | None = None) -> int:
    step_seconds = interval_seconds if interval_seconds is not None else settings.ORDER_SIMULATOR_INTERVAL_SECONDS
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=step_seconds)

    active_orders = (
        db.query(Order)
        .filter(Order.status.in_(ORDER_FLOW[:-1]))
        .all()
    )
    changed = 0
    for order in active_orders:
        updated_at = order.status_updated_at or order.created_at or now
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if updated_at <= cutoff:
            idx = ORDER_FLOW.index(order.status)
            if idx + 1 < len(ORDER_FLOW):
                order.status = ORDER_FLOW[idx + 1]
                order.status_updated_at = now
                changed += 1
    if changed:
        db.commit()
    return changed


async def order_simulator_loop(stop_event: asyncio.Event):
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                advance_orders_once(db)
        except Exception:
            pass
        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=max(2, min(settings.ORDER_SIMULATOR_INTERVAL_SECONDS, 10)),
            )
        except asyncio.TimeoutError:
            continue
