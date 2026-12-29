# Auslegung der Nachtladeleistung eines Busdepot-Speichers

## Zweck

Ermittelt die kleinste konstante Nachtladeleistung, mit der ein Bus-Speicher (Kapazität `C`) über ein Jahr mit täglichem Energiebedarf nie leer läuft, und prüft, wie sicher diese Auslegung bei zufälligem Bedarf ist. Zusätzlich zur Nachtladung kann es Zwischenladungen am Depot geben (Hamburger Referenz: 150 kW).

## Ablauf

1. Bedarfsprofile erzeugen (mit der Umgebung von `apps/energy-comsumption`):

        cd apps/energy-comsumption
        python scripts/prepare_optimization_data.py

   Das Skript lädt bei Bedarf das Zürcher Wetter (`dataset/weather_zurich_daily.csv`) und schreibt nach `dataset/` je Referenzjahr (1996, 2010, 2022) `bus_day_demand_<year>.csv` (Auslegung: je Datum eine Zeile je passendem Busstag, Tagesbedarf mit Quantil 50/90/95/99 % je Fahrt), `daily_demand_<year>.csv` (Vergleichsprofile; Spalten `date`, `weekday`, `month`, `temperature_c`, `energy_q50_kwh`, `energy_q90_kwh`, `energy_q95_kwh`, `energy_q100_kwh`, `energy_mean_kwh`) und `daily_demand_eval_samples_<year>.npy` (unabhängige Evaluationssamples, Tage × 500).

2. Auslegung und Auswertung (in diesem Verzeichnis):

        uv sync --all-packages
        uv run --no-active --all-packages python main.py [--capacities KWH ...] [--night-hours H ...] [--intermediate-count N ...] [--intermediate-hours H ...] [--intermediate-power KW] [--quantiles Q ...] [--years Y ...] [--design-year Y] [--n-years N]

   Standard: Kapazitäten 534/588/712/777 kWh (installierte Kapazität realer Gelenkbusse: MAN Lion's City 18 E mit 6 bzw. 8 Packs, Mercedes-Benz eCitaro G NMC3 bzw. NMC4; Quellen in `main.py`), 8 Nachtstunden, keine oder eine Zwischenladung mit 0,5/1/2 h bei 150 kW, Quantile je Fahrt 50/90/95/99 %, Auslegungsjahr 2010 (1996 und 2022 nur zum Vergleich), je 10 000 Jahre für Auslegung und Bewertung. Laufzeit ca. 1,5 Minuten.

3. Tests: `uv run --no-active --all-packages pytest -q general/tests`

## Modell (`general/src/general/optimization.py`)

Einheiten: kWh, kW, h. Der Tag wird in `k = 1 + n` Segmente mit gleichem Bedarfsanteil `1/k` geteilt (`n` = Zahl der Zwischenladungen). Jedes Segment lädt zuerst und fährt dann:

    für Tag in Reihenfolge:            # Start beim Tag mit minimalem Bedarf, Speicher 0, Wrap-around
      für Segment j in 0..k-1:
        start   = min(C, rest + ladung[j])
        bedarf  = tagesbedarf / k
        defizit = max(0, bedarf - start)
        rest    = max(0, start - bedarf)

- Segment 0 wird von der Nachtladung `P * night_hours` geladen (`P` wird gesucht), Segment `j >= 1` von der festen Zwischenladung `intermediate_power_kw * intermediate_hours`. Mit `n = 0` bleibt das Ein-Segment-Modell.
- **Bisektion** (`optimize_night_power`): Mehr Nachtleistung hilft immer oder schadet nie; gesucht ist die kleinste Leistung ohne Defizit im Intervall `[0, C / night_hours]` (obere Grenze: die Nachtladung füllt den Speicher von leer, mehr Leistung ändert nichts). Fünf Schritte: (1) Tage mit Segmentbedarf > `C` melden, (2) Intervall bestimmen, (3) reicht `P = 0`, ist das das Ergebnis, (4) bleibt bei der oberen Grenze ein Defizit, ist die Auslegung unzulässig ("nicht machbar"), (5) sonst halbieren, bis das Intervall kleiner als 1e-6 kW ist.
- **Auslegungsleistung** (`main.py`, `general/src/general/random_years.py`): 10 000 Zufallsjahre des Auslegungsjahres 2010 (meiste Eistage 1991-2025), je Datum ein zufälliger passender Busstag, jede Fahrt mit festem Quantil. Jedes Jahr wird einzeln optimiert, das Ergebnis ist der Median. Nicht machbare Jahre zählen als unendlich große Leistung mit; ist mindestens die Hälfte nicht machbar, ist es auch die Kombination.
- **Auswertung** (`general/src/general/evaluation.py`, `evaluate_design`): 10 000 neue Jahre, in denen jeder Tag unabhängig einen der 500 Evaluationssamples dieses Datums zieht (Bedarf je Fahrt aus der ganzen Verteilung); Kennzahlen: Anteil Jahre mit Defizit, Defizittage je Jahr (Mittel, 95-%-Quantil), ungedeckte kWh je Jahr, größtes Tagesdefizit. Ein ungezähltes Vorlaufjahr füllt den Speicher; mit leerem Start würden Defizite am ersten Tag gezählt, die im Betrieb nicht auftreten. Alle Auslegungen nutzen dieselben Zufallszahlen (vergleichbar).

Annahmen und Grenzen: Tagesenergiebilanz, keine Dynamik innerhalb der Segmente; keine Ladeverluste; keine Depotspitze und keine Gleichzeitigkeit zwischen Bussen (je Bus gerechnet); Zwischenladezeit zusätzlich zur Nachtladung; gleiche Bedarfsanteile je Segment; Tagesbedarfe der synthetischen Jahre sind unabhängig (aufeinanderfolgende Hochbedarfstage werden unterschätzt); Auslegung und Evaluationssamples stammen aus demselben Modell (gezeigt wird das Stichprobenrisiko, nicht das Modellrisiko). Der Tagesbedarf ist die Energie eines einzelnen Busstags (aus den historischen Busdaten), nicht einer Flotte.

## Bedarfsprofil

NGBoost-Modell aus Kapitel 4 (LogNormal, CRPS; Parameter in `optimization_data.SELECTED_NGBOOST_PARAMETERS`) je Fahrt, neu trainiert auf allen Fahrten; je Referenzdatum werden Busstage mit gleichem Wochentag und Monat im Umkreis von ±1 gezogen (ohne Ausweichregel; kleinster Pool 9 Busstage; Busstage mit mehr als 24 h Fahrzeit, einer von 1129, sind ausgeschlossen), jede Fahrt mit Tagesmitteltemperatur (Open-Meteo, Modell ERA5), Monat und Wochentag des Datums vorhergesagt und je Busstag summiert. Für die Auslegung gilt je Fahrt ein festes Quantil. Für die Bewertung wird je Fahrt ein Energiewert aus der Verteilung gezogen: 1000 Ziehungen je Datum (Seed 42), die ersten 500 ergeben die Vergleichsprofile (u. a. Durchschnittsprognose), die weiteren 500 das Evaluationsset. Referenzjahre: 1996 (kälteste), 2010 (meiste Eistage, d. h. Tage mit Tagesmaximum unter 0 °C), 2022 (wärmste). Details: `apps/energy-comsumption/scripts/prepare_optimization_data.py`.

## Ausgaben

`main.py` schreibt `dataset/results.csv` (eine Zeile je Kapazität × Nachtstunden × Zwischenladung × Quantil: Median je Referenzjahr `power_kw_<year>`, Anteil machbarer Jahre `share_feasible_years`, `feasible`, `design_power_kw`, `design_year` und die Kennzahlen des Auslegungsjahres) und druckt vier Tabellen (Nachtstunden 8, sonst die erste angegebene): (a) Auslegungsleistung bei q95, (b) Auslegungsleistung und Anteil der Jahre mit Defizit je Quantil, (c) Defizitkennzahlen bei q95, (d) Vergleich der Referenzjahre bei q95.

## Analysen und ihre Ergebnisse

Die Analysen sind reine Übersichtsskripte (nicht Teil der Pipeline); die Ergebnisse mit Zahlen stehen jeweils im Kommentarblock "ERGEBNIS" am Dateianfang.

- `analysis_optimization.py` (hier): Template-Iteration gegen Bisektion (die Iteration überschießt, z. B. 82 statt 55 kW), verworfener Kapazitätsfaktor ×2/×3 (zu optimistisch, ca. 74-78 kW für jede Kapazität), Subtraktion der Zwischenenergie (nur gleichwertig, solange sie den Tagesbedarf nicht übersteigt), Referenzjahre (Begründung für 2010), Einfluss der Bootstrap-Parameter (diese Teile mit dem früheren q95-Tagesprofil), Vergleich mit einfacher Ladeplanung (höchster gemessener Busstag) und Durchschnittsprognose, Einfluss der Prognose sowie die Abbildung Quantil gegen Risiko.
- `apps/energy-comsumption/scripts/analysis_weather_and_influence.py`: Wetterjahre und Einflussparameter (Temperatur, Wochentag, Monat) mit Seed-Replikaten.
- `apps/energy-comsumption/scripts/analysis_data_and_model.py`: Daten, Modellgüte, Geschwindigkeitsvariante (schlechter), Validierung des Bootstraps.
