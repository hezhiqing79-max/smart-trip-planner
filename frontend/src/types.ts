// Mirrors the JSON contracts of the process-trip service (see docs/api/process-trip.json).

export const INTERESTS = ["culture", "history", "nature", "family", "sightseeing"] as const;
export type Interest = (typeof INTERESTS)[number];

export type WeatherLabel = "great" | "fair" | "poor" | "unknown";
export type Setting = "indoor" | "outdoor" | "mixed";

export interface POI {
  id: string;
  name: string;
  category: string;
  lat: number;
  lon: number;
  notable: boolean;
}

export interface Stop {
  order: number;
  poi: POI;
  setting: Setting;
  visit_minutes: number;
  leg_km: number;
}

export interface DayPlan {
  date: string;
  outdoor_score: number;
  label: WeatherLabel;
  summary: string | null;
  stops: Stop[];
  walking_km: number;
  total_minutes: number;
  notes: string[];
}

export interface TraceStep {
  step: string;
  service: string;
  call: string;
  status: number | null;
  ms: number;
}

export interface Orchestration {
  total_ms: number;
  steps: TraceStep[];
}

export interface City {
  name: string;
  display_name: string;
  country?: string | null;
  lat: number;
  lon: number;
  source: string;
}

export interface Plan {
  id: number;
  href: string;
  owner: string;
  city: City;
  start_date: string;
  days: DayPlan[];
  warnings: string[];
  sources: Record<string, string>;
  created_at: string;
  updated_at: string;
  links: Record<string, string>;
  orchestration: Orchestration | null;
}

export interface PlanSummary {
  id: number;
  href: string;
  city: string;
  start_date: string;
  days: number;
  updated_at: string;
}

export interface DayChange {
  date: string;
  old_score: number;
  new_score: number;
  old_label: WeatherLabel;
  new_label: WeatherLabel;
  added: string[];
  removed: string[];
}

export interface RefreshResult {
  changed: boolean;
  changes: DayChange[];
  plan: Plan;
}

export interface PlanRequest {
  city: string;
  start_date: string;
  days: number;
  interests: Interest[];
  max_stops_per_day: number;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface Health {
  status: "ok" | "degraded";
  dependencies: Record<string, "up" | "down">;
}
