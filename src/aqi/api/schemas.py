"""Pydantic response models of the API (PLAN 6.1). Only our own derived outputs (ADR-009)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Category(BaseModel):
    name: str = Field(description="Indian NAQI category of 24-hour PM2.5")
    colour: str
    text: str = Field(description="Readable text colour on `colour`")


class ActiveModel(BaseModel):
    horizon: int
    run_id: str
    model_name: str


class Health(BaseModel):
    status: str = Field(description="ok | degraded (database unreachable)")
    database: bool
    active_models: list[ActiveModel]
    latest_issue_date: date | None = None
    latest_features_date: date | None = None
    latest_attribution_date: date | None = None
    disclaimer: str


class ForecastItem(BaseModel):
    horizon: int
    target_date: date
    p10: float = Field(description="µg/m³; 80% split-conformal interval lower end")
    p50: float
    p90: float
    p_severe: float | None = Field(description="P(PM2.5 > 250 µg/m³)")
    alert: bool = Field(description="p_severe at or above the model's fixed alert threshold")
    category: Category | None


class Forecast(BaseModel):
    issue_date: date = Field(description="Issued 18:00 IST on this day")
    run_id: str
    items: list[ForecastItem]


class ForecastPoint(BaseModel):
    issue_date: date
    target_date: date
    p10: float
    p50: float
    p90: float
    alert: bool
    observed: float | None = Field(description="Delhi daily PM2.5 of the target day, if valid")


class AttributionDay(BaseModel):
    date: date
    season: int
    pm25_obs: float | None
    pm25_pred: float
    pm25_nofire: float | None
    fire_ugm3: float | None
    stubble_share: float | None = Field(description="Attributable under model assumptions")
    share_lo: float | None
    share_hi: float | None


class Attribution(BaseModel):
    variant: str
    validated: bool = Field(description="True for the variant that passed the validity checks")
    note: str
    days: list[AttributionDay]


class ObservedDay(BaseModel):
    date: date
    pm25: float
    p25: float | None
    p75: float | None
    n_sites: int
    category: Category | None


class WhatIf(BaseModel):
    date: date
    reduction_pct: float
    pm25_pred: float = Field(description="Nowcast with the actual fires (in-sample)")
    pm25_scenario: float | None
    pm25_nofire: float | None
    note: str
