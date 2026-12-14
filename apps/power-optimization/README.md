
## Zweck

Ermittelt die kleinste konstante Ladeleistung eines Busdepot-Speichers, bei der der Speicher über ein Jahr mit täglichem Energiebedarf nie leer läuft.

## Algorithmus

Speichermodell (Einheiten: kWh, kW, h). Jeder Tag wird in `k` Segmente geteilt (k = 1, 2, 3 bedeutet 0, 1, 2 Zwischenladungen). Jedes Segment lädt zuerst und fährt dann:

    for Tag in Reihenfolge:           # Start beim Tag mit minimalem Bedarf, Speicher 0, Wrap-around
      for j in range(k):
        s_start = min(C, s_prev + P * h * w[j])
        seg_bedarf = bedarf[Tag] * u[j]
        defizit = max(0, seg_bedarf - s_start)       # je Segment, nicht kumulativ
        s_prev = max(0, s_start - seg_bedarf)        # nach einem Defizit weiter mit 0

- `h` = gesamte Ladestunden pro Tag (Summe des Ladeprofils, z. B. 8 h); die Leistung `P` skaliert damit nur mit 1/h.
- `C = capacity * intermediate_charging_factor + extra_capacity` (im Segmentmodell ist der Faktor 1, also `C = capacity + extra_capacity`).
- `w` = `charging_shares` (Ladezeitanteile je Segment, Summe 1), `u` = `demand_shares` (Bedarfsanteile je Segment, Summe 1, Standard gleich 1/k). Beides ist in `StorageParams` konfigurierbar (gleiche Länge k, nicht negativ, Summe 1).
- Standard-Ladeanteile „nachts lang, zwischendurch kurz“ (`general.default_charging_shares`): k=1 [1], k=2 [0.875, 0.125], k=3 [0.75, 0.125, 0.125] (bei 8 h: 6 h + 1 h + 1 h). Bedarfsanteile je 1/k.
- Das Simulationsergebnis enthält je Tag (Kalenderreihenfolge) `start_storage_kwh` (nach der ersten Ladung), `deficit_kwh` (Summe der Segmentdefizite) und `end_storage_kwh` sowie optional die Segmentarrays `segment_start_storage_kwh`, `segment_deficit_kwh`, `segment_end_storage_kwh` (Form Tage x k).
- **Unzulässige Tage:** ist ein Segmentbedarf `Bedarf * u[j] > C`, hilft keine Leistung. Diese Tage werden als `infeasible_days` (Kalenderindizes) gemeldet; das Ergebnis ist unzulässig (`power_kw = nan`, `feasible = False`), es wird nicht gesucht. `main.py` zeigt „nicht machbar“.

Zwei Ansätze für die Zwischenladung:

- **Segmentmodell (bevorzugt, physikalisch konsistent):** Zwischenladung hilft nur innerhalb des Tages; der Speicher darf nie über `C` hinaus laden.
- **Kapazitätsfaktor (`intermediate_charging_factor`, nur zum Vergleich, Standard 1):** `C_eff = capacity * Faktor + extra_capacity`, im Vergleich mit einem Segment pro Tag (Varianten ×2 und ×3 in Tabelle (d) der Szenarioanalyse). Optimistisch, weil die vergrößerte Kapazität auch über mehrere Tage puffern darf.

Leistungssuche (`optimize_charging_power`, Bisektion): Zulässigkeit ist monoton in `P`. Intervall `lo = mean(Bedarf) / h` (Energiebilanz, wird direkt zurückgegeben, falls zulässig), `hi = max über Tage und Segmente von Bedarf * u[j] / (h * w[j])` (jedes Segment wird aus leerem Speicher voll geladen; ohne unzulässige Tage immer zulässig; für k = 1 ist das `max(Bedarf) / h`). Entscheidung zu `w[j] = 0`: ein Segment mit `u[j] > 0` und `w[j] = 0` wird abgelehnt (`ValueError`), da es nur aus dem Übertrag versorgt werden könnte und die obere Schranke dann nicht existierte. Das Intervall wird halbiert, bis `hi - lo < tol_kw`; `hi` wird zurückgegeben. Das Ergebnis enthält die Intervallhistorie und die finale Simulation.

Template-Iteration (`optimize_charging_power_iterative`, zum Vergleich beibehalten): Start bei `P = mean(Bedarf) / h`, simulieren; bei einem Defizit `P += Defizit(erstes Defizit-Segment in Simulationsreihenfolge) / h` (Regel der Vorlage, geteilt durch `h`, nicht durch `h * w[j]`) und wiederholen. Sie überschießt: Eine höhere Leistung lädt auch alle vorangehenden Tage mit, daher wird das Defizit des ersten Defizittages überkompensiert; `P` wird nie gesenkt. Beispiel: Bedarf 10, 100, 10, 10, 10 mit `h = 1` und ausreichender Kapazität (Start an Tag 0): Die erste Iterierte `mean / h = 28 kW` lässt an Tag 1 ein Defizit von 54 kWh, die Regel springt auf 82 kW, das Minimum liegt aber bei 55 kW, weil Tag 0 bereits für Tag 1 lädt.

## Ablauf

1. Bedarfsprofile erzeugen. Die Skripte schreiben nach `<repo-root>/dataset/`: je Referenzjahr `daily_demand_<year>.csv` und `daily_demand_eval_samples_<year>.npy` sowie den Wetter-Cache `weather_zurich_daily.csv`. Reihenfolge: zuerst `explore_weather_zurich.py`, dann `prepare_optimization_data.py`.

        # with the energy-comsumption venv active (or run the cells interactively in VSCode)
        cd apps/energy-comsumption
        python scripts/explore_weather_zurich.py        # downloads/caches Zurich weather (dataset/weather_zurich_daily.csv)
        python scripts/prepare_optimization_data.py     # bootstrap demand for the reference years

2. In diesem Verzeichnis installieren und ausführen (`main.py` für die Auslegung, `scenario_analysis.py` für die Szenarioanalyse):

        uv sync --all-packages
        uv run --no-active main.py [--capacities KWH ...] [--segments K ...] [--factors F ...] [--extra-capacity KWH] [--charging-hours N] [--years Y [Y ...]] [--plot-capacity KWH] [--plot-segments K] [--plot-factor F]

   - `--capacities`: Batteriekapazitäten in kWh (Standard 350 500 600 780).
   - `--segments`: Segmente pro Tag k (k − 1 Zwischenladungen) mit den Standardanteilen (Standard 1 2 3).
   - `--factors`: optimistische Kapazitätsfaktoren ≥ 1, nur zum Vergleich (Standard 1).
   - `--extra-capacity`: zusätzliche Kapazität in kWh, die jedem `C_eff` addiert wird (Standard 0, Platzhalter).
   - `--charging-hours N`: volle Leistung in den Stunden 0 bis N−1 jedes Tages (Standard 8, Platzhalter).
   - `--years`: Teilmenge der Referenzjahre (Standard: alle `daily_demand_<year>.csv`-Dateien).
   - `--plot-capacity`, `--plot-segments`, `--plot-factor`: schränken den Speicherplot auf diese Kapazität, Segmentzahl bzw. diesen Faktor ein. Standard: je Kapazität die kleinste zulässige Variante (wenigste Segmente, dann kleinster Faktor) im Auslegungsjahr.

   Für jede Kombination Jahr × Kapazität × Segmente × Faktor werden die Bisektion und zum Vergleich die Template-Iteration ausgeführt. Die Tabelle zeigt die Leistung je Jahr, die Auslegungsleistung (Maximum über die Jahre, mit dem maßgebenden Jahr), die Auslegungsleistung der Iteration und die maximale Zahl unzulässiger Tage. Kombinationen mit unzulässigen Tagen werden als „nicht machbar“ ausgegeben. Plots: Speicherstand am Tagesanfang und -ende mit dem Bedarf (Auslegungsjahr) sowie eine Heatmap der Auslegungsleistung nach Kapazität × Variante (Segmente und Faktor).

3. Tests (prüfen das Speichermodell in `general/tests/test_optimization.py` und `test_segments.py`):

        uv run --no-active --all-packages pytest -q general/tests

## Annahmen und Grenzen

- Tagesenergiebilanz mit grober Segmentierung des Tages (k Segmente mit festen Lade- und Bedarfsanteilen); keine feinere Dynamik innerhalb der Segmente.
- Keine Ladeverluste.
- Keine maximale Netzleistung.
- Zwischenladung wird als Segmente modelliert (bevorzugt); der Kapazitätsfaktor ist optimistisch und nur zum Vergleich da. Die Anteile `w`, `u` sind Annahmen und nicht validiert.
- Die Platzhalter `CHARGING_HOURS` und `EXTRA_CAPACITY_KWH` in `main.py` sind nicht validiert. Die Eingaben werden nur auf Gültigkeit geprüft (Kapazität ≥ 0, Faktor ≥ 1, Ladeprofil mit 24 Werten in [0, 1] und Summe > 0), nicht auf Plausibilität.

## Annahmen Bedarfsprofil (prepare_optimization_data.py)

- Energiemodell: NGBoost-Modell mit Gamma-Verteilung je Fahrt, mit denselben Merkmalen (`TRAINING_COLUMNS`) und Einstellungen (500 Schätzer, Lernrate 0,03, Seed 42) wie `train_ngboost_model.py`. Die Geschwindigkeitsvariante (`train_ngboost_model_optimization.py`) war schlechter und wird nicht verwendet. Fahrten werden einzeln vorhergesagt; ein Busstag ist die Summe seiner Fahrten.
- Referenzjahre 1996 (kälteste), 2010 (meiste Heizgradtage) und 2022 (wärmste) für Zürich. Grundlage ist die Tagesmitteltemperatur aus Open-Meteo (ERA5-Reanalyse, keine Stationsmessung). Alle Tage des Jahres, Schaltjahre haben 366 Tage.
- Busstage für jedes Datum werden per Bootstrap mit Zurücklegen gezogen: Kandidaten sind Busstage mit demselben Wochentag und einem Monat im Umkreis von ±1 (zirkulär). Fallen weniger als 10 Kandidaten an, wird nur nach Wochentag gezogen. Je gezogener Fahrt wird ein Energiewert aus ihrer vorhergesagten Verteilung gezogen und je Busstag summiert.
- Temperatureingang: Zürcher Wetter direkt, ohne Offset. Jede gezogene Fahrt erhält die Tagesmitteltemperatur (`temperature_2m_mean` aus `weather_zurich_daily.csv`) des Referenzdatums als Temperaturmerkmal.
- Je Datum werden in einem reproduzierbaren Bootstrap (Seed 42) 1000 Busstage gezogen: Die ersten 500 (Designset) ergeben die Quantilspalten `energy_q50_kwh`, `energy_q90_kwh`, `energy_q95_kwh`, `energy_q100_kwh` (zusätzlich `energy_mean_kwh`, `energy_std_kwh`). Die übrigen 500 (unabhängige Ziehungen) bilden das Evaluationsset und werden als `dataset/daily_demand_eval_samples_<year>.npy` gespeichert (Form Tage × 500, float32, Kalenderreihenfolge wie die CSV).
- `demand_kwh` entspricht `energy_q95_kwh` (95-%-Quantil der gezogenen Tagesenergie, aus Gründen der Abwärtskompatibilität beibehalten; von `main.py` verwendet).
- **q100 = empirisches Maximum** der 500 Designsamples. Das 100-%-Quantil einer Gamma-Verteilung ist unendlich, daher wird das Maximum der N Samples verwendet. Es ist keine physikalische Grenze und wächst mit N (Extremwerteffekt).
- Ein Tagesbedarf entspricht der Energie eines einzelnen Busstags (aus den historischen Busdaten), nicht einer Flotte.

## Depot-Zwischenladung (Hamburger Referenz)

Erweiterung des Segmentmodells um feste Zwischenladungen am Depot (`general.depot_intermediate_params`, `StorageParams.fixed_charges_kwh`):

- Je Bus Nachtladung mit fester Dauer `h_night` (4/8/12/16 h) und gesuchter Leistung `P_night` (Bisektion). Zusätzlich `n_inter` ∈ {0, 1, 2} Zwischenladungen pro Tag mit **fester** Leistung `P_inter = 150 kW` (Depotlader Hamburg) und Dauer `t_inter` ∈ {0,5, 1, 2} h. Die Dauern gelten zusätzlich zur Nachtladung.
- Der Tag hat `k = 1 + n_inter` Segmente mit gleichen Bedarfsanteilen `u_j = 1/k`. Segment 0 wird von `P_night * h_night` vorgeladen, Segment `j ≥ 1` von der festen Energie `P_inter * t_inter` (unabhängig von `P_night`). Je Segment: `s_start = min(C, s_prev + charge_j)`, `defizit = max(0, d * u_j - s_start)`, `s_prev = max(0, s_start - d * u_j)`. Start am Tag mit minimalem Bedarf, leerer Speicher, Wrap-around wie bisher.
- Bei `fixed_charges_kwh = None` (Standard) ist das Verhalten unverändert; `n_inter = 0` entspricht exakt dem Ein-Segment-Modell.
- Ladeanteile `w_j` dürfen Null sein, wenn feste Ladungen gesetzt sind (`w_0 > 0` Pflicht, Summe 1).
- Bisektion: `lo = 0`, `hi = C / (h * w_0)` (Nachtladung allein füllt den Speicher; mehr Leistung ändert nichts). Bleibt bei `hi` ein Defizit, reichen Übertrag und feste Zwischenladung nicht: Ergebnis unzulässig (`power_kw = nan`, `infeasible_days` = Tage mit Defizit bei `hi`), ebenso bei Segmentbedarf > `C`. Reicht `P = 0`, wird 0 zurückgegeben. `optimize_charging_power_iterative` unterstützt feste Ladungen nicht (`ValueError`). `evaluate_design` berücksichtigt sie.
- Befund: Solange die Kapazität nicht begrenzt, bestimmt nur die gesamte feste Zwischenenergie die nötige Nachtleistung (z. B. n=2, 0,5 h und n=1, 1 h ergeben dieselbe Leistung).

Aufruf:

    uv run --no-active main.py --depot [--capacities KWH ...] [--charging-hours N] [--intermediate-power KW] [--intermediate-hours H ...] [--intermediate-count N ...]
    uv run --no-active scenario_analysis.py --depot [--capacities ...] [--hours H ...] [--quantiles Q ...] [--intermediate-power KW] [--intermediate-hours H ...] [--intermediate-count N ...]

`main.py --depot` gibt je Kapazität × Variante `P_night` je Jahr und die Auslegungsleistung aus (Standard: Nachtladung 8 h, 150 kW, Zwischenladungen 0 1 2 mit 0,5 1 2 h). `scenario_analysis.py --depot` wertet Kapazität × Nachtstunden × Variante × Quantil mit `evaluate_design` aus, schreibt `dataset/scenario_results_depot.csv` und druckt (e) `P_night`, (f) Defizittage/Jahr und (g) Anteil Jahre mit Defizit / ungedeckte kWh (8 h, q95; schlechtestes Jahr). Die bisherige Analyse läuft dann nicht.

Annahmen: 150-kW-Depotlader (Hamburg), nur je Bus betrachtet, keine Depotspitze und keine Gleichzeitigkeit zwischen Bussen, keine Ladeverluste, Zwischenladezeit zusätzlich zur Nachtladung, gleiche Bedarfsanteile je Segment.

## Szenarioanalyse: Wert von Sicherheitszuschlägen (scenario_analysis.py)

Frage: Lohnt sich ein höheres Bedarfsquantil als Auslegungsbasis (Sicherheitszuschlag), und wie viel?

    uv run --no-active scenario_analysis.py [--capacities KWH ...] [--segments K ...] [--factors F ...] [--hours H ...] [--quantiles Q ...] [--years Y ...] [--n-years N]

Standard: Kapazitäten 350/500/600/780 kWh, Segmente 1/2/3, Faktor 1, Ladestunden 4/8/12/16 (volle Leistung in den ersten N Stunden), Quantile 50/90/95/100 (Prozent, 100 = empirisches Maximum), alle Referenzjahre, 1000 synthetische Jahre. Das ergibt 192 Kombinationen mit bis zu 576 Bisektionen und bis zu 1152 Evaluationen (Eigenleistung und Auslegungsleistung je Jahr). Die Laufzeit wird am Ende ausgegeben.

Für jede Kombination Jahr × Kapazität × Segmente × Faktor × Ladestunden × Quantil gilt:

1. Der Bedarf ist die Spalte `energy_q<Q>_kwh`; die Auslegungsleistung wird mit `optimize_charging_power` (Bisektion) bestimmt. Unzulässige Fälle (Tage mit Bedarf > C_eff) werden erfasst und als „nicht machbar“ ausgegeben. Die Auslegungsleistung einer Kombination ist das Maximum über die Jahre (maßgebendes Jahr in der Tabelle); ist eines der Jahre unzulässig, ist die Kombination nicht machbar.
2. Ist die Kombination zulässig, wird die Auslegungsleistung mit `general.evaluate_design` gegen die Evaluationssamples jedes Referenzjahres ausgewertet (`dataset/daily_demand_eval_samples_<year>.npy`). Ebenso wird die Eigenleistung jedes Jahres ausgewertet. Berichtet wird je Kombination das schlechteste Referenzjahr.

`evaluate_design(power_kw, params, eval_samples, n_years=1000, rng_seed=0)` simuliert `n_years` synthetische Jahre. Für jeden Tag wird ein Bedarf aus den Evaluationssamples dieses Datums gezogen, und das Speichermodell wie oben wird durchlaufen (Start am Tag mit minimalem Median-Bedarf, leerer Speicher). Rückgabe: Anteil der Jahre mit mindestens einem Defizittag, Mittel und 95-%-Quantil der Defizittage je Jahr, mittlere nicht gedeckte Energie je Jahr (kWh) und das größte Tagesdefizit. Alle Auslegungen verwenden denselben Seed (gemeinsame Zufallszahlen, *common random numbers*), sodass sie direkt vergleichbar sind.

Ausgabe: `dataset/scenario_results.csv` (eine Zeile je Jahr × Kombination; Spalten `power_kw`, `design_power_kw`, `own_*` = Auswertung der Eigenleistung des Jahres, `design_*` = Auswertung der Auslegungsleistung). Konsolentabellen:

- (a) Auslegungsleistung je Kapazität × Segmente × Faktor × Stunden × Quantil,
- (b) Leistung je Jahr für einen Referenzfall (780 kWh, sonst die größte Kapazität; erste Segmentzahl und erster Faktor; 8 h, sonst die erste Stundenzahl),
- (c) Wert der Sicherheitszuschläge gegenüber dem q50-Basisfall (Leistungsänderung in kW und %, Defizittage je Jahr, Anteil Jahre mit Defizit, nicht gedeckte kWh je Jahr, kW je vermiedenem Defizittag),
- (d) Vergleich Kapazitätsfaktor ×2/×3 gegen Segmentmodell 2/3 bei 8 h und q95 (Auslegungsleistung, Defizittage je Jahr). Die Varianten sind im Skript fest vorgegeben und unabhängig von `--segments` und `--factors`.

Drei Plots: Leistung gegen Quantil je Ladestundenzahl (je Kapazität eine Teilgrafik, Variante mit den meisten zulässigen Punkten); Zielkonflikt Leistung gegen Defizittage; Heatmap des Leistungsanstiegs q95 − q50.

Vereinfachungen der Auswertung:

- Tagesbedarfe werden je Tag unabhängig gezogen; Korrelationen zwischen Tagen (Wetterperioden, flottenweite Effekte) werden ignoriert. Aufeinanderfolgende Tage mit hohem Bedarf werden daher unterschätzt.
- Die Evaluationssamples stammen aus demselben Modell und Bootstrap wie die Auslegungssamples (unabhängige Ziehungen, aber gleiche Modellfehler). Die Auswertung zeigt das Stichprobenrisiko, nicht das Modellrisiko.
- Die Referenzjahre sind feste Temperaturszenarien; die Bedarfsverteilung eines Datums ändert sich zwischen den synthetischen Jahren nicht.
- Leistung und Ladestunden wirken nur über die tägliche Ladung `P * h` (keine Dynamik innerhalb des Tages). Bei fester Kapazität, Segmentzahl und festem Quantil skaliert die Auslegungsleistung daher exakt (bis auf die Bisektionstoleranz) mit 1/h.
- q100 hängt von der Zahl der Designsamples ab (siehe oben). Der Kapazitätsfaktor ist der oben beschriebene optimistische Ansatz.
