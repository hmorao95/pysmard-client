# Test fixtures

The JSON files named after SMARD's own files are real answers of
`https://www.smard.de/app/`, recorded on 5 December 2026 and **trimmed**
(most rows of each chunk, and most entries of each index, were removed; the
rows kept are unchanged):

- `index_4068_DE_hour.json`, `4068_DE_hour_1794783600000.json`,
  `4068_DE_hour_1795993200000.json`: photovoltaic generation in Germany,
  hourly (the second chunk keeps SMARD's trailing `null` values).
- `index_410_DE_hour.json`, `410_DE_hour_1792360800000.json`: grid load in
  Germany, hourly, trimmed to 25 October 2026 (25 hours: the clocks went back).
- `index_410_DE_day.json` (whole) and `410_DE_day_1767222000000.json`: grid
  load in Germany, daily, 2026.
- `table_1225_DE_quarterhour_1647817200000.json`: quarter-hour table data of
  offshore wind generation in Germany, week of 21 March 2022.

They are volume series only (MWh). **No price data is included**: SMARD says
the licensing of wholesale prices is under legal review. Tests of price
series build synthetic answers with made-up values in `tests/test_pysmard.py`
(marked there as synthetic), as do the tests of errors, retries and updates.

Source: Bundesnetzagentur | SMARD.de, https://www.smard.de. Licence:
Creative Commons Attribution 4.0 (CC BY 4.0,
https://creativecommons.org/licenses/by/4.0/), per
https://www.smard.de/home/datennutzung (read 5 December 2026). The files were
trimmed as described above. SMARD accepts no liability for the correctness or
completeness of the data.
