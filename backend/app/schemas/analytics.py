from datetime import date
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class DailyClicksItem(BaseModel):
    date: date
    total_clicks: int
    unique_visitors: int


class ReferrerCountItem(BaseModel):
    referrer_domain: str
    count: int


class DeviceCountItem(BaseModel):
    device_category: str
    count: int


class LinkAnalyticsResponse(BaseModel):
    link_id: UUID
    code: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    total_clicks: int
    bot_clicks: int
    sum_of_daily_unique_visitors: int
    clicks_by_day: list[DailyClicksItem]
    top_referrers: list[ReferrerCountItem]
    devices: list[DeviceCountItem]
