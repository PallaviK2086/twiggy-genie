from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", min_length=1, max_length=120)
    diet: str = Field(default="veg")
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=50, le=50000)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    diet: Optional[str] = None
    allergens: Optional[List[str]] = None
    city: Optional[str] = None
    budget: Optional[int] = Field(default=None, ge=50, le=50000)
    lat: Optional[float] = None
    lng: Optional[float] = None


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=50, le=50000)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    diet: str
    allergens: List[str]
    city: str
    budget: int
    lat: Optional[float] = None
    lng: Optional[float] = None
    is_eval: bool = False


class AuthResponse(BaseModel):
    token: str
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)


class PreviewOrderRequest(BaseModel):
    high_value_approved: bool = False
    budget_override_approved: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=8)
    high_value_approved: bool = False
    budget_override_approved: bool = False


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=4000)
    stream: bool = False


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: List[Any] = Field(default_factory=list)
    created_at: datetime
