export interface User {
  id: string;
  email: string;
  is_admin: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface LinkItem {
  id: string;
  user_id: string;
  code: string;
  destination_url: string;
  is_custom: boolean;
  is_active: boolean;
  expires_at: string | null;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface LinkListResponse {
  items: LinkItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AliasAvailability {
  available: boolean;
  alias: string;
}

export interface DailyClicksItem {
  date: string;
  total_clicks: number;
  unique_visitors: number;
}

export interface ReferrerCountItem {
  referrer_domain: string;
  count: number;
}

export interface DeviceCountItem {
  device_category: string;
  count: number;
}

export interface LinkAnalytics {
  link_id: string;
  code: string;
  start_date: string | null;
  end_date: string | null;
  total_clicks: number;
  bot_clicks: number;
  sum_of_daily_unique_visitors: number;
  clicks_by_day: DailyClicksItem[];
  top_referrers: ReferrerCountItem[];
  devices: DeviceCountItem[];
}

export interface PublicConfig {
  app_name: string;
  public_base_url: string;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}
