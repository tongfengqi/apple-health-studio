export type RangeKey = "30d" | "90d" | "1y" | "all";

export type NavTab = "overview" | "body" | "sleep" | "stress" | "radar" | "fitness" | "datahub";

export interface BodyRecord {
  day: string;
  weight_kg: number;
  weight_ema7: number;
  weight_ema14: number;
  body_fat_pct: number | null;
  body_fat_ema7: number | null;
  lean_mass_kg: number | null;
  fat_mass_kg: number | null;
  bmi: number | null;
  ffmi: number | null;
  source: string;
}

export interface SleepNight {
  day: string;
  bedtime_ts: number;
  wake_ts: number;
  bedtime_offset_hr: number;
  wake_offset_hr: number;
  in_bed_min: number;
  total_sleep_min: number;
  total_sleep_hr?: number;
  deep_min: number;
  core_min: number;
  rem_min: number;
  unspecified_min: number;
  awake_min: number;
  awakenings: number;
  efficiency_pct: number;
  sleep_score: number;
  sleeping_hr_min: number | null;
  sleeping_hr_avg: number | null;
  resp_rate_avg: number | null;
  spo2_avg: number | null;
  spo2_min: number | null;
  nocturnal_hrv: number | null;
  nap_min: number;
  primary_source: string;
  sleep_debt_7d_hr?: number;
}

export interface StressFactor {
  key: string;
  label: string;
  detail: string;
  impact: number;
}

export interface StressRecord {
  day: string;
  stress_score: number;
  recovery_score: number;
  stress_level: string;
  hrv_z: number | null;
  rhr_z: number | null;
  sleep_strain_z: number | null;
  resp_acwr_z: number | null;
  hrv_baseline_mean: number | null;
  hrv_baseline_sd: number | null;
  rhr_baseline_mean: number | null;
  rhr_baseline_sd: number | null;
  daytime_nonworkout_hr_avg: number | null;
  daytime_arousal_min: number | null;
  factors: StressFactor[];
  hrv_sdnn?: number | null;
  rhr?: number | null;
  active_kcal?: number | null;
  daylight_min?: number | null;
  total_sleep_min?: number | null;
  sleep_score?: number | null;
  bedtime_offset_hr?: number | null;
}

export interface BootstrapResponse {
  app_name: string;
  profile: Record<string, string>;
  date_bounds: { min_day: string; max_day: string };
  counts: Record<string, number>;
  latest_import: any;
  latest_pillars: {
    body: BodyRecord | null;
    sleep: SleepNight | null;
    stress: StressRecord | null;
  };
}
