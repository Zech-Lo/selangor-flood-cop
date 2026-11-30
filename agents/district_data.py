"""
District reference data for the Selangor flood-response MAS.

Two independent, sourced inputs per district:

  * TERRAIN  — extracted from open remote sensing (Copernicus GLO-30 DEM +
    MERIT Hydro + ESA WorldCover) in the Phase-2 terrain pipeline.
      hand_m : Height Above Nearest Drainage, 25th-percentile, metres.
               Low  -> water reaches the ground quickly (more susceptible).
      imperv : impervious-surface fraction (0-1). High -> fast runoff.

  * POPULATION — Department of Statistics Malaysia (DOSM), 2020 census,
    district totals. Used for the EXPOSURE term. GAUL spellings
    'Ulu Langat' / 'Ulu Selangor' normalised to 'Hulu ...' to match terrain.

These feed the UNDRR risk composite (see risk_agent.py). Nothing here is
invented: terrain is measured, population is the published census.
"""

# name -> dict(hand_m, imperv, population)
DISTRICTS = {
    "Sabak Bernam":   {"hand_m": 0.35, "imperv": 0.02, "population":  110_500},
    "Kuala Selangor": {"hand_m": 0.35, "imperv": 0.05, "population":  301_600},
    "Hulu Selangor":  {"hand_m": 9.89, "imperv": 0.03, "population":  259_800},
    "Gombak":         {"hand_m": 9.92, "imperv": 0.15, "population":  985_400},
    "Klang":          {"hand_m": 0.11, "imperv": 0.33, "population": 1_183_000},
    "Petaling":       {"hand_m": 3.46, "imperv": 0.57, "population": 2_370_600},
    "Hulu Langat":    {"hand_m": 9.90, "imperv": 0.19, "population": 1_516_600},
    "Kuala Langat":   {"hand_m": 0.37, "imperv": 0.09, "population":  329_000},
    "Sepang":         {"hand_m": 0.28, "imperv": 0.18, "population":  350_400},
}

# provenance strings for reports / audit
SOURCES = {
    "terrain":    "Copernicus GLO-30 DEM; MERIT Hydro (Yamazaki 2019); ESA WorldCover",
    "population": "Department of Statistics Malaysia, Census 2020 (district totals)",
}
