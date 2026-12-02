---
trigger: glob
globs: ["**/*.py", "**/*.md", "**/*.toml", "**/*.yml"]
---

# Formatting rules

This repository has no formatter or linter config (no pyproject, setup.cfg, flake8, editorconfig, Prettier or
markdownlint) and none is installed. These rules are taken from the existing code; follow them exactly. Do not add a
formatter, linter or config file, and do not reformat lines you are not otherwise changing.

## 1. Indentation, line length and spacing

- Indent Python with 4 spaces. Never use tabs. Indent YAML (`.github/workflows/*.yml`) and TOML with 2 spaces.
- Keep every new or edited Python line at **120 characters or fewer**. Wrap long calls inside their parentheses and
  align continuation lines with the opening bracket; do not use backslashes except to continue a string
  concatenation that cannot be parenthesised.
- Wrap Markdown prose at 120 characters. Table rows, URLs and code blocks may exceed it.
- Put 2 blank lines between top-level `def`/`class` blocks and 1 blank line between methods. Do not put blank lines
  inside short functions.
- Use double quotes for all Python strings. Use single quotes only inside a double-quoted string (for example HTML
  attributes in `st.markdown(..., unsafe_allow_html=True)`); never nest double quotes inside a double-quoted f-string
  (the project supports Python 3.9).
- Use f-strings for formatting, not `%` or `.format()`.
- End every file with exactly one newline. Leave no trailing whitespace. Save files as UTF-8 with LF line endings.
- Unicode symbols are allowed in strings and comments (ṁ, Δp, γ, →, ·); keep using them for physics notation.

## 2. Naming conventions and import sorting

- Functions, variables and modules: `snake_case`. Module-level constants: `UPPER_SNAKE` (`P_TANK`, `CLIMB_ISP`).
  Classes and dataclasses: `CapWords` (`FullEngineConfig`, `JacketSolution`). Private helpers: leading underscore
  (`_rhs`, `_turn`, `_gauge_specs`).
- Keep textbook physics symbols even where PEP 8 would object: `p_c`, `T_c`, `T_wg`, `M`, `Me`, `mdot_f`, `of_in`,
  `eps`, `L_star`. Use SI units internally (Pa, K, kg/s, m) and convert only for display.
- Unit labels: data, export and summary keys put units in brackets (`"Thrust [kN]"`, `"t [s]"`); UI widget labels
  and chart axis titles put units in parentheses (`"Fuel pump pressure (bar)"`, `"Pressure (bar)"`).
- Streamlit widget keys: page prefix plus a short name (`"fe_" + "pf"`, `"fp_go"`, `"ms_<mission>"`, `"sw_param"`,
  `"exp_part"`, `"nav_<slug>"`). Never reuse a key on the same page.
- Icons: use Material Symbols (`":material/rocket_launch:"`) for headers, buttons, tabs and expanders. Do not add
  decorative emoji; emoji are only allowed as achievement badges, story-character avatars and ✅/❌ result markers.
- Import order in every module, each group separated by one blank line:
  1. `from __future__ import annotations` (required in every module that defines functions or classes);
  2. standard library (`json`, `math`, `dataclasses` ...);
  3. third-party (`numpy as np`, `pandas as pd`, `plotly.graph_objects as go`, `scipy`, `streamlit as st`);
  4. project modules.
- Inside `core/`, import siblings relatively (`from .nozzle import solve_nozzle`). In `app.py`, `game/`, `viz/`,
  `tools/` and `tests/`, import absolutely (`from core.engine import simulate_engine`).
- Within a group, sort new import lines alphabetically by module path. When you add a name to an existing
  `from x import (...)`, keep the existing order and append the new name.
- Never import Streamlit inside `core/` or `game/`; the physics model must stay separate from the UI.

## 3. Headings, lists and comment styles

- Start every Python module with a triple-double-quoted module docstring on its own lines: one summary line, a blank
  line, then the details. Name model limitations under an `ASSUMPTIONS` heading underlined with dashes:

  ```python
  """
  Regenerative cooling jacket -- a steady-flow heat exchanger.

  ASSUMPTIONS
  -----------
  * Quasi-steady wall.
  """
  ```

- Give each public function a docstring. Use a one-line `"""Sentence ending with a period."""` when one line is
  enough; otherwise summary line, blank line, details.
- Section separators inside a module: `# ` + 64 dashes + a space + a lowercase label, for example
  `# ---------------------------------------------------------------- full-engine missions`.
- Major banners in `app.py`: a line of `# ` + 69 `=`, the title line, and another `# ` + 69 `=` line.
- Inline comments: two spaces before `#`, one space after, lowercase start, no trailing period for fragments
  (`p_init = max(pa, 2000.0)  # avoid a vacuum start`). Explain *why* or the physics, not what the code says.
- In Markdown: one `#` title per file, `##` for sections, `###` below that. Use `*` for bullet lists and `1.` for
  numbered lists. Fence every code block with a language tag (`bash`, `python`). Use pipe tables for comparisons.
- Write UI copy and docs in plain sentences. Use `·` to separate short inline items in captions, labels and readouts
  (`"t = 1.950 s · p_c 40.4 bar · thrust 18.21 kN"`).

## 4. Verification commands (run all from the repository root after formatting)

Run these in order. Every command must finish with the result shown on the right.

```bash
# 1. byte-compile everything (no output = no syntax errors, including Python 3.9 f-string rules)
.venv/bin/python -m compileall -q app.py core game viz tools tests

# 2. no tabs in Python files (no output; works with macOS and GNU grep)
grep -rn $'\t' --include='*.py' app.py core game viz tests tools

# 3. no line over 120 characters in what you changed (no output):
#    3a. edited lines in tracked files
git diff -U0 HEAD -- '*.py' | grep '^+[^+]' | awk 'length > 121 {print}'
#    3b. brand-new files that git does not track yet
awk 'length > 120 {print FILENAME ":" FNR ": " length}' $(git ls-files -o --exclude-standard -- '*.py') /dev/null

# 4. no trailing whitespace or leftover conflict markers in your changes (no output)
git diff --check

# 5. full test suite: physics, conservation, missions, quizzes and Streamlit UI smoke tests (all passed)
.venv/bin/python -m pytest -q

# 6. if you touched core/, game/missions.py or core/investigations.py: the report data still builds ("wrote ...")
.venv/bin/python tools/run_investigations.py /tmp/results.json
```

If step 3 lists lines, re-wrap them. If step 5 fails, fix the code, not the test, unless the test itself is wrong.
