"""Strict Pydantic v2 API models for inventory, dealers, and orders."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class StockCreate(StrictModel):
    part_name: NonEmptyString
    part_no: NonEmptyString
    stock_quantity: int = Field(default=0, ge=0)
    price: float = Field(default=0, ge=0)
    with_gst_price: float = Field(default=0, ge=0)
    without_gst_price: float = Field(default=0, ge=0)
    price_gst_percent: float = Field(default=0, ge=0, le=100)
    location_name: str | None = None
    part_images: list[str] = Field(default_factory=list)
    location_images: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def normalize_prices(self):
        if self.with_gst_price <= 0 and self.price > 0:
            object.__setattr__(self, "with_gst_price", self.price)
        if self.without_gst_price <= 0 and self.with_gst_price > 0:
            if self.price_gst_percent > 0:
                base_price = self.with_gst_price / (1 + self.price_gst_percent / 100)
                object.__setattr__(self, "without_gst_price", round(base_price, 2))
            else:
                object.__setattr__(self, "without_gst_price", self.with_gst_price)
        elif self.without_gst_price > 0 and self.with_gst_price <= 0 and self.price_gst_percent > 0:
            with_gst_price = self.without_gst_price * (1 + self.price_gst_percent / 100)
            object.__setattr__(self, "with_gst_price", round(with_gst_price, 2))
        if self.price_gst_percent <= 0:
            calculated = ((self.with_gst_price - self.without_gst_price) / self.without_gst_price * 100) if self.without_gst_price > 0 else 0
            object.__setattr__(self, "price_gst_percent", round(calculated, 2))
        return self


class StockUpdate(StrictModel):
    part_name: NonEmptyString
    part_no: NonEmptyString
    location_name: str | None = None
    stock_quantity: int = Field(ge=0)
    price: float = Field(default=0, ge=0)
    with_gst_price: float = Field(default=0, ge=0)
    without_gst_price: float = Field(default=0, ge=0)
    price_gst_percent: float = Field(default=0, ge=0, le=100)

    @model_validator(mode="after")
    def normalize_prices(self):
        if self.with_gst_price <= 0 and self.price > 0:
            object.__setattr__(self, "with_gst_price", self.price)
        if self.without_gst_price <= 0 and self.with_gst_price > 0:
            if self.price_gst_percent > 0:
                base_price = self.with_gst_price / (1 + self.price_gst_percent / 100)
                object.__setattr__(self, "without_gst_price", round(base_price, 2))
            else:
                object.__setattr__(self, "without_gst_price", self.with_gst_price)
        elif self.without_gst_price > 0 and self.with_gst_price <= 0 and self.price_gst_percent > 0:
            with_gst_price = self.without_gst_price * (1 + self.price_gst_percent / 100)
            object.__setattr__(self, "with_gst_price", round(with_gst_price, 2))
        if self.price_gst_percent <= 0:
            calculated = ((self.with_gst_price - self.without_gst_price) / self.without_gst_price * 100) if self.without_gst_price > 0 else 0
            object.__setattr__(self, "price_gst_percent", round(calculated, 2))
        return self


class StockResponse(StrictModel):
    s_no: int
    part_name: str
    part_no: str
    stock_quantity: int
    price: float = 0
    with_gst_price: float = 0
    without_gst_price: float = 0
    price_gst_percent: float = 0
    part_images: list[str] = Field(default_factory=list)
    location_name: str | None = None
    location_images: list[str] = Field(default_factory=list)
    updated_at: str | None = None

    @field_validator("part_images", "location_images", mode="before")
    @classmethod
    def decode_image_paths(cls, value: object) -> object:
        """Accept the JSON text stored in SQLite and expose it as a list."""
        if isinstance(value, str):
            return json.loads(value)
        return value


class DealerCreate(StrictModel):
    name: NonEmptyString
    ph_no: str | None = None
    address: str | None = None


DealerUpdate = DealerCreate


class DealerResponse(StrictModel):
    s_no: int
    name: str
    ph_no: str | None = None
    address: str | None = None


class OrderItemCreate(StrictModel):
    stock_s_no: int = Field(gt=0)
    quantity: int = Field(gt=0)
    unit_price: float = Field(default=0, ge=0)


class OrderCreate(StrictModel):
    dealer_s_no: int = Field(gt=0)
    items: list[OrderItemCreate] = Field(min_length=1)
    gst_percent: float = Field(default=0, ge=0, le=100)


class OrderItemResponse(StrictModel):
    stock_s_no: int
    quantity: int
    part_name: str | None = None
    part_no: str | None = None


class OrderResponse(StrictModel):
    order_id: int
    dealer_s_no: int
    order_date: str | None = None
    status: str
    items: list[OrderItemResponse] = Field(default_factory=list)


WarehouseRegion = Literal["NORTH", "SOUTH", "EAST", "WEST", "CENTRAL", "CABIN"]


class WarehouseZoneFields(StrictModel):
    zone_code: NonEmptyString
    label: NonEmptyString
    region: WarehouseRegion
    x_pct: float = Field(ge=0, le=100)
    y_pct: float = Field(ge=0, le=100)
    w_pct: float = Field(gt=0, le=100)
    h_pct: float = Field(gt=0, le=100)
    color: str = Field(default="#e2e8f0", pattern=r"^#[0-9A-Fa-f]{6}$")

    @field_validator("zone_code")
    @classmethod
    def normalize_zone_code(cls, value: str) -> str:
        return value.strip().upper().replace(" ", "-")

    @model_validator(mode="after")
    def keep_zone_inside_canvas(self):
        if self.x_pct + self.w_pct > 100 or self.y_pct + self.h_pct > 100:
            raise ValueError("Zone coordinates and size must fit inside the 100% floor canvas")
        return self


WarehouseZoneCreate = WarehouseZoneFields
WarehouseZoneUpdate = WarehouseZoneFields


class WarehouseZoneResponse(WarehouseZoneFields):
    zone_id: int


AuthRole = Literal["admin", "user"]
EmailAddress = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=6,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class AuthOtpRequest(StrictModel):
    role: AuthRole
    email: EmailAddress
    setup_key: str = Field(default="", max_length=256)


class AuthOtpVerify(StrictModel):
    role: AuthRole
    email: EmailAddress
    otp: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=256)
    setup_key: str = Field(default="", max_length=256)


class AuthLogin(StrictModel):
    role: AuthRole
    email: EmailAddress
    password: str = Field(min_length=1, max_length=256)
