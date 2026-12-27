import asyncio
from contextlib import asynccontextmanager
import json
from typing import Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from backend import agent, auth, commerce_service
from backend.config import settings
from backend.database import Base, SessionLocal, engine, get_db
from backend.guardrails import GuardrailViolation, normalize_allergens, normalize_diet
from backend.mcp_server import create_mcp_server
from backend.models import ChatMessage, ChatSession, User
from backend.schemas import (
    AddToCartRequest,
    AuthResponse,
    ChatRequest,
    EvalTokenRequest,
    LoginRequest,
    PlaceOrderRequest,
    PreviewOrderRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UpdateCartItemRequest,
    UserOut,
)
from backend.seed import seed_database
from backend.simulator import order_simulator_loop


def _serialize_user(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        email=u.email,
        name=u.name,
        diet=u.diet,
        allergens=list(u.allergens or []),
        city=u.city,
        budget=u.budget,
        lat=u.lat,
        lng=u.lng,
        is_eval=bool(u.is_eval),
    )


def create_app() -> FastAPI:
    mcp_server, mcp_asgi_app = create_mcp_server()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            seed_database(db, force=False)

        stop_event = asyncio.Event()
        sim_task: Optional[asyncio.Task] = None
        if settings.ENABLE_ORDER_SIMULATOR:
            sim_task = asyncio.create_task(order_simulator_loop(stop_event))

        async with mcp_server.session_manager.run():
            try:
                yield
            finally:
                stop_event.set()
                if sim_task is not None:
                    sim_task.cancel()
                    try:
                        await sim_task
                    except asyncio.CancelledError:
                        pass

    app = FastAPI(
        title="Twiggy + Genie API",
        version="1.0.0",
        description="Twiggy Commerce Backend, Remote MCP Server (/mcp), and Genie AI Ordering Assistant",
        lifespan=lifespan,
    )
    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(GuardrailViolation)
    async def guardrail_exception_handler(request: Request, exc: GuardrailViolation):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error": exc.code, "message": exc.message},
        )

    app.include_router(router)
    app.mount("/", mcp_asgi_app)
    return app


router = APIRouter()


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    from backend.models import Dish, Restaurant

    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "restaurants": db.query(Restaurant).count(),
        "dishes": db.query(Dish).count(),
        "mcp_endpoint": "/mcp",
    }


# ---------------- AUTH ----------------


@router.post("/api/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    diet_norm = normalize_diet(payload.diet)
    allergens_norm = normalize_allergens(payload.allergens)

    user = User(
        email=email,
        name=payload.name.strip(),
        hashed_password=auth.hash_password(payload.password),
        diet=diet_norm,
        allergens=allergens_norm,
        city=payload.city.strip() or "Bengaluru",
        budget=payload.budget,
        is_eval=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = auth.create_access_token(user.id)
    return AuthResponse(token=token, access_token=token, user=_serialize_user(user))


@router.post("/api/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not auth.verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = auth.create_access_token(user.id)
    return AuthResponse(token=token, access_token=token, user=_serialize_user(user))


@router.get("/api/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(auth.get_current_user)):
    return _serialize_user(current_user)


@router.put("/api/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.diet is not None:
        current_user.diet = normalize_diet(payload.diet)
    if payload.allergens is not None:
        current_user.allergens = normalize_allergens(payload.allergens)
    if payload.city is not None:
        current_user.city = payload.city.strip()
    if payload.budget is not None:
        current_user.budget = payload.budget
    if payload.lat is not None:
        current_user.lat = payload.lat
    if payload.lng is not None:
        current_user.lng = payload.lng
    db.commit()
    db.refresh(current_user)
    return _serialize_user(current_user)


# ---------------- EVALUATION AUTH ----------------


@router.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    diet_norm = normalize_diet(payload.diet)
    allergens_norm = normalize_allergens(payload.allergens)
    user = User(
        email=f"eval_{auth.hash_password('eval')[-10:].replace('/', 'x')}_{id(payload)}@eval.twiggy.local",
        name="Eval User",
        hashed_password=auth.hash_password("eval-isolated-secret"),
        diet=diet_norm,
        allergens=allergens_norm,
        city=(payload.city or "Bengaluru").strip(),
        budget=payload.budget,
        is_eval=True,
    )
    # Ensure unique email using uuid in default id
    import uuid

    uid = str(uuid.uuid4())
    user.id = uid
    user.email = f"eval_{uid}@eval.twiggy.local"
    db.add(user)
    db.commit()
    db.refresh(user)
    token = auth.create_access_token(user.id)
    return {
        "token": token,
        "user_id": user.id,
        "diet": user.diet,
        "allergens": user.allergens,
        "city": user.city,
        "budget": user.budget,
    }


# ---------------- COMMERCE ----------------


@router.get("/api/restaurants")
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    veg_only: Optional[bool] = None,
    jain_friendly: Optional[bool] = None,
    max_price: Optional[int] = Query(default=None, ge=1),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    min_spice: Optional[int] = Query(default=None, ge=1, le=5),
    max_spice: Optional[int] = Query(default=None, ge=1, le=5),
    exclude_allergens: Optional[str] = None,
    max_eta: Optional[int] = Query(default=None, ge=1),
    q: Optional[str] = None,
    open_only: bool = False,
    limit: int = Query(default=30, ge=1, le=120),
    current_user: Optional[User] = Depends(auth.get_optional_user),
    db: Session = Depends(get_db),
):
    allergens_list = (
        [a.strip() for a in exclude_allergens.split(",") if a.strip()]
        if exclude_allergens
        else None
    )
    items = commerce_service.search_restaurants(
        db=db,
        user=current_user,
        city=city,
        cuisine=cuisine,
        diet=diet,
        veg_only=veg_only,
        jain_friendly=jain_friendly,
        max_price=max_price,
        min_rating=min_rating,
        min_spice=min_spice,
        max_spice=max_spice,
        exclude_allergens=allergens_list,
        max_eta=max_eta,
        q=q,
        open_only=open_only,
        limit=limit,
    )
    return {"restaurants": items, "count": len(items)}


@router.get("/api/restaurants/{restaurant_id}")
def get_restaurant(
    restaurant_id: str,
    current_user: Optional[User] = Depends(auth.get_optional_user),
    db: Session = Depends(get_db),
):
    return commerce_service.get_restaurant(db=db, restaurant_id=restaurant_id, user=current_user)


@router.get("/api/restaurants/{restaurant_id}/menu")
def get_restaurant_menu(
    restaurant_id: str,
    max_price: Optional[int] = Query(default=None, ge=1),
    max_eta: Optional[int] = Query(default=None, ge=1),
    min_spice: Optional[int] = Query(default=None, ge=1, le=5),
    max_spice: Optional[int] = Query(default=None, ge=1, le=5),
    only_safe: bool = False,
    current_user: Optional[User] = Depends(auth.get_optional_user),
    db: Session = Depends(get_db),
):
    return commerce_service.get_menu(
        db=db,
        restaurant_id=restaurant_id,
        user=current_user,
        max_price=max_price,
        max_eta=max_eta,
        min_spice=min_spice,
        max_spice=max_spice,
        only_safe=only_safe,
    )


@router.get("/api/dishes")
def list_dishes(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    restaurant_id: Optional[str] = None,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    max_price: Optional[int] = Query(default=None, ge=1),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    min_spice: Optional[int] = Query(default=None, ge=1, le=5),
    max_spice: Optional[int] = Query(default=None, ge=1, le=5),
    exclude_allergens: Optional[str] = None,
    max_eta: Optional[int] = Query(default=None, ge=1),
    q: Optional[str] = None,
    open_only: bool = True,
    limit: int = Query(default=40, ge=1, le=100),
    current_user: Optional[User] = Depends(auth.get_optional_user),
    db: Session = Depends(get_db),
):
    allergens_list = (
        [a.strip() for a in exclude_allergens.split(",") if a.strip()]
        if exclude_allergens
        else None
    )
    items = commerce_service.search_dishes(
        db=db,
        user=current_user,
        city=city,
        cuisine=cuisine,
        restaurant_id=restaurant_id,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        max_price=max_price,
        min_rating=min_rating,
        min_spice=min_spice,
        max_spice=max_spice,
        exclude_allergens=allergens_list,
        max_eta=max_eta,
        q=q,
        open_only=open_only,
        limit=limit,
    )
    return {"dishes": items, "count": len(items)}


# ---------------- CART ----------------


@router.post("/api/cart/items")
def add_cart_item(
    payload: AddToCartRequest,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.add_to_cart(
        db=db,
        user=current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_cart=payload.replace_cart,
    )


@router.get("/api/cart")
def get_cart(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.view_cart(db=db, user=current_user)


@router.put("/api/cart/items/{item_id}")
def update_cart_item(
    item_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.update_cart_item(
        db=db, user=current_user, item_id=item_id, quantity=payload.quantity
    )


@router.delete("/api/cart/items/{item_id}")
def delete_cart_item(
    item_id: str,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.remove_cart_item(db=db, user=current_user, item_id=item_id)


@router.delete("/api/cart")
def clear_user_cart(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.clear_cart(db=db, user=current_user)


# ---------------- ORDERS ----------------


@router.post("/api/orders/preview")
def preview_user_order(
    payload: Optional[PreviewOrderRequest] = None,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    body = payload or PreviewOrderRequest()
    return commerce_service.preview_order(
        db=db,
        user=current_user,
        high_value_approved=body.high_value_approved,
        budget_override_approved=body.budget_override_approved,
    )


@router.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.place_order(
        db=db,
        user=current_user,
        confirmation_id=payload.confirmation_id,
        high_value_approved=payload.high_value_approved,
        budget_override_approved=payload.budget_override_approved,
    )


@router.get("/api/orders")
def get_orders(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    orders = commerce_service.list_orders(db=db, user=current_user)
    return {"orders": orders, "count": len(orders)}


@router.get("/api/orders/{order_id}")
def get_order(
    order_id: str,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.track_order(db=db, user=current_user, order_id=order_id)


@router.post("/api/orders/{order_id}/cancel")
def cancel_user_order(
    order_id: str,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_service.cancel_order(db=db, user=current_user, order_id=order_id)


# ---------------- GENIE CHAT ----------------


@router.get("/api/chat/sessions")
def list_chat_sessions(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc())
        .all()
    )
    return {
        "sessions": [
            {
                "id": s.id,
                "title": s.title,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            }
            for s in sessions
        ]
    }


@router.post("/api/chat/sessions")
def create_chat_session(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    s = ChatSession(user_id=current_user.id, title="New Order Chat", memory_json={})
    db.add(s)
    db.commit()
    db.refresh(s)
    return {"id": s.id, "title": s.title}


@router.get("/api/chat/sessions/{session_id}")
def get_chat_session(
    session_id: str,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    s = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == s.id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return {
        "id": s.id,
        "title": s.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_calls": m.tool_calls_json or [],
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in msgs
        ],
    }


@router.delete("/api/chat/sessions/{session_id}")
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    s = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.post("/api/chat")
def chat_with_genie(
    payload: ChatRequest,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    result = agent.process_chat_message(
        db=db,
        user=current_user,
        message=payload.message,
        session_id=payload.session_id,
    )
    if not payload.stream:
        return result

    async def event_stream():
        for tc in result.get("tool_calls", []):
            yield f"data: {json.dumps({'type': 'tool_call', 'tool_call': tc})}\n\n"
            await asyncio.sleep(0.01)
        words = result["reply"].split(" ")
        chunk_size = 6
        for i in range(0, len(words), chunk_size):
            part = " ".join(words[i : i + chunk_size])
            if i + chunk_size < len(words):
                part += " "
            yield f"data: {json.dumps({'type': 'delta', 'content': part})}\n\n"
            await asyncio.sleep(0.01)
        yield f"data: {json.dumps({'type': 'done', 'payload': result})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


app = create_app()
