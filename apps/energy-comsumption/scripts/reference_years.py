from energy_consumption.optimization_data import load_zurich_daily_weather

weather_df = load_zurich_daily_weather()
year_table = weather_df.groupby(weather_df.index.year).agg(
    mean_c=("temperature_2m_mean", "mean"),
    ice_days=("temperature_2m_max", lambda daily_maximum: int((daily_maximum < 0).sum())),
)
print(year_table.round(2).to_string())
print(
    f"coldest {year_table['mean_c'].idxmin()}, warmest {year_table['mean_c'].idxmax()}, "
    f"most ice days {year_table['ice_days'].idxmax()}"
)
