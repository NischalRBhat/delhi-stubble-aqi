// Plain-language names for the model's features (see docs/features.md for definitions).
const NAMES = {
  pm_lag1: "PM2.5 yesterday", pm_lag2: "PM2.5 two days ago", pm_lag7: "PM2.5 a week ago",
  pm_roll3: "PM2.5, last 3 days", pm_roll7: "PM2.5, last 7 days",
  met_rh: "Humidity", met_dpd: "Dew-point depression", met_t2m: "Temperature",
  met_vent: "Ventilation (wind × mixing height)", met_ws10: "Wind speed (10 m)", met_ws100: "Wind speed (100 m)",
  met_rain24: "Rain, last 24 h", met_blh_day: "Daytime mixing height", met_blh_night_min: "Night-time mixing height",
  met_wd10_cos: "Wind direction (N–S part)", met_wd10_sin: "Wind direction (E–W part)", met_calm_hours: "Calm hours",
  day_ws10: "Wind speed (same day)", day_blh: "Mixing height (same day)", day_blh_min: "Lowest mixing height (same day)",
  day_rain: "Rain (same day)", day_rh: "Humidity (same day)", day_t2m: "Temperature (same day)",
  day_wd10_sin: "Wind direction E–W (same day)", day_wd10_cos: "Wind direction N–S (same day)",
  path_u100: "Path wind, west–east", path_v100: "Path wind, south–north", path_ws100: "Path wind speed",
  path_nw_share: "Share of hours with north-west wind on the path",
  cal_day_of_season: "Day of the season", cal_weekday: "Day of the week", cal_month: "Month", cal_diwali_window: "Diwali window",
  fire_n: "Fire detections", fire_frp: "Fire intensity (FRP)", fire_tw12: "Upwind fire load (12 h)",
  fire_tw24: "Upwind fire load (24 h)", fire_tw48: "Upwind fire load (48 h)", fire_n_src: "Fires in the source districts",
  fire_n_lag1: "Fire detections yesterday", fire_n_lag2: "Fire detections 2 days ago", fire_n_lag3: "Fire detections 3 days ago",
  fire_frp_src: "Fire intensity, source districts", fire_n_upwind: "Fires upwind of Delhi", fire_frp_other: "Fire intensity elsewhere",
  fire_tw24_lag1: "Upwind fire load yesterday", fire_tw24_lag2: "Upwind fire load 2 days ago", fire_tw24_lag3: "Upwind fire load 3 days ago",
  fire_tw24_sum3: "Upwind fire load, last 3 days", fire_frp_punjab: "Fire intensity, Punjab", fire_frp_haryana: "Fire intensity, Haryana",
  fire_tw24_per_vent: "Upwind fire load per unit of ventilation", fire_n_season_to_date: "Fires so far this season",
  fire_frp_ring_0_150: "Fire intensity within 150 km", fire_frp_ring_150_300: "Fire intensity 150–300 km",
  fire_frp_ring_300_500: "Fire intensity 300–500 km", fire_frp_ring_500plus: "Fire intensity beyond 500 km"
};
export const featureName = (f) => NAMES[f] ?? NAMES[f.replace(/_lag\d$/, "")] ?? f.replaceAll("_", " ");
export const featureGroup = (f) => ({fire: "fires", pm: "recent PM2.5", cal: "calendar"})[f.split("_")[0]] ?? "weather";
