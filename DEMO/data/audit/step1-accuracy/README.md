# Step 1: an informal accuracy check of the extractors (2026-11-26)

The statements of three runs on `eval-100` read against their source: the reference
(`eval100-deepseek-v4.1-flash`), `eval100-glm-5.3-flash` and `eval100-deepseek-v4-flash`.
It follows the design of ROADMAP 8.8 with one labeller (Claude, in the session that chose the
extractor) and no agreement measured, so it informed the choice; the correctness review
(`../correctness/`) extended it.

- **The sheet.** `make_sheet.py` (seed 20261126) draws 50 units, 25 narrative sentences and
  25 chronology entries from 38 minisites, and writes `sheet.md`: each unit with the one
  before it, and every statement each run extracted from it, as A, B and C in an order drawn
  per unit. `key.json` says which run is which letter. To label the sheet again blind, read
  only `sheet.md`.
- **The labels.** `labels.txt` holds one line per unit and run: whether the unit is complete
  (every fact with all its participants: y, p, n), then a code for each statement. The codes
  are listed at the top of the file. `tally.py` reads the key and counts per run; it also
  counts completeness against the prompt's rule that a fact with no entity is not extracted
  (four units have none).
- **Silent sentences.** `silent.py` lists the narrative sentences one run leaves without
  statements while the other does not, with a sample of each.

- **Hy4-flash, added afterwards.** `make_sheet2.py` draws the same 50 units and writes
  `sheet2.md`, with Hy4-flash and GLM-5.3-Flash as A and B (`key2.json`). That part is not
  blind: GLM-5.3-Flash's statements repeat, word for word, those of `sheet.md`, so its side
  was recognised and not labelled again. Hy4-flash's labels are in `labels2.txt`, and
  `tally2.py` sets them beside the other three.

Run from `DEMO/`: `python data/audit/step1-accuracy/tally.py` (and `tally2.py`).

| | Reference | GLM-5.3-Flash | V4 Flash 0731 |
|---|---|---|---|
| Statements | 86 | 75 | 71 |
| false or garbled | 3 (3%) | 3 (4%) | 6 (8%) |
| a role or the date wrong | 5 (6%) | 2 (3%) | 6 (8%) |
| faithful, less than the unit gives | 17 (20%) | 3 (4%) | 7 (10%) |
| correct | 61 (71%) | 67 (89%) | 52 (73%) |
| Units complete, against the prompt's rule | 29 of 50 | 33 of 50 | 21 of 50 |

On the 100, GLM-5.3-Flash leaves 20.0% of the narrative sentences without a statement,
against 11.9% for the reference. That gap is 198 sentences where only GLM-5.3-Flash is
silent and 45 where only the reference is. A sample of 30 of the first kind held 12 facts
with an entity that it missed; 18 had none to extract. Of 12 of the second kind, 9 were
misses by the reference.
