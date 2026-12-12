<div align="center">

<img src="https://cdn.simpleicons.org/claude/D97757" width="56" alt="Claude">

# PCB_PI Skill

### Gerbers in. Voltage drop, hot spots and a 3D answer out.

A [Claude Code](https://claude.com/claude-code) skill that checks the DC power integrity and heating of a circuit board.<br>
It reads your Gerbers and schematic, solves current and heat together in 3D with the parts fitted, and tells you what passes and what fails.

[![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757?style=for-the-badge&logo=claude&logoColor=white)](https://claude.com/claude-code)
[![License: MIT](https://img.shields.io/badge/license-MIT-3DA639?style=for-the-badge)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows_·_macOS_·_Linux-555?style=for-the-badge)

<img src="docs/gifs/hero_x1_heating.gif" width="680" alt="A board heating up in 3D: the MOSFET M1 passes its 175 °C limit">

**A real board that failed on the bench, simulated.** At 7.3 A the MOSFET M1 loses 460 mV and passes its 175 °C limit 62 s after load-on.<br>
The output sags to 4.846 V, 10.25 % against a 2.4 % limit. The bench measured 4.90 V.

[Usage](#usage) · [What you get](#what-you-get) · [Worked example](#worked-example-a-board-that-failed) · [How it works](#how-it-works) · [How far to trust it](#how-far-to-trust-it)

</div>

---

## What it answers

| | Question | What you get back |
|:---:|---|---|
| ⚡ | **Does load regulation hold?** | Output voltage over a sweep of load currents, with the source held fixed |
| 🔥 | **How hot does it get, and how fast?** | MOSFET, resistor and diode temperature from load-on until it settles or hits its limit |
| 📉 | **Where is the voltage lost?** | The drop in each stretch of copper, each via group and each part |
| 🧭 | **Where is the copper too narrow?** | Current density on every layer, necks and vias included |
| 🔁 | **Which part would run cooler?** | Replacement parts simulated on the same board and footprint |

---

## Usage

### 1. Install

The skill is a folder in your Claude Code skills directory.

```bash
# macOS / Linux
git clone https://github.com/Hitheshkaranth/PCB_PI_Skill ~/.claude/skills/pcb-pi-analysis
```

```powershell
# Windows (PowerShell)
git clone https://github.com/Hitheshkaranth/PCB_PI_Skill "$env:USERPROFILE\.claude\skills\pcb-pi-analysis"
```

**You need** Python 3.10 or later, and Edge or Chrome for the 3D pictures. Word is only needed to refresh the contents list when results are added to an existing Word document.

The first run builds a private Python environment in `~/.cache/pcb-pi-analysis` (a few minutes, once), so your own Python is left alone. To update later: `git -C ~/.claude/skills/pcb-pi-analysis pull`.

### 2. Put the files in one folder

| File | Needed? | Why |
|---|:---:|---|
| Gerber zip or folder | **Yes** | The copper, exactly as it will be built |
| Drill file | Recommended | Vias and holes. Without it, holes are inferred from round pads on both layers and Claude says so |
| Schematic (PDF) | Recommended | So the current path from input to output is followed correctly |
| BOM or parts list | Recommended | Which part is really fitted, and what is not fitted |
| Datasheets of the hot parts | Helpful | RDS(on) typical and maximum, its temperature curve, RthJC |
| Bench readings, thermal photos, test report | Optional | To compare the simulation with measurement |

### 3. Ask in your own words

Open Claude Code in that folder and ask, or type `/pcb-pi-analysis`:

> check the PI on FAB-BOARD-X1.zip at 2, 5 and 10 A and tell me how hot the MOSFET gets

More prompts that work:

```text
will Q3 overheat at 8 A? the schematic and datasheet are in this folder
the bench showed 4.90 V at 7.3 A and M1 at 110 °C. why, and which part would fix it?
find a MOSFET in the same footprint as M1 that keeps regulation under 2.4 %
check the same for FAB-BOARD-X2.zip with copper thickness of 2 oz
add the results as APPENDIX C to TestReport.docx
```

### 4. Answer the few questions it asks

The Gerbers do not hold everything. Claude asks **once**, for all the gaps together, and says what it would assume:

| Input | Typical answer |
|---|---|
| Source voltage, and where it is held | `5.4 V, held at the supply` |
| Copper weight of each layer | `1 oz outer, 0.5 oz inner` |
| Room temperature | `27 °C`; the hottest room the product must work in is run too |
| Wires: gauge, length, how many | `2 × 18 AWG, 300 mm` |
| Enclosure, airflow, heatsink | `open air` |

If you are away or say "go on", it uses the assumed values and lists them in the report.

### 5. Watch it work

| Step | What Claude does | Time |
|---|---|---|
| Read | Reads every layer, the drill file and the silkscreen, and draws them on a mm grid to check | seconds |
| Describe | Writes one `board.json`: parts, pads, the current path, the cases to run | a few minutes |
| Check | Prints every copper resistance and checks one against a hand calculation | seconds |
| Run | Typical and worst-case part over all loads, replacement parts, thin copper, hot room | 2 to 10 min |
| Verify | Heat in equals heat out within 2 %, a finer mesh agrees, results move the right way | seconds |
| Deliver | The 3D page, the Word report and a plain answer: pass or fail, up to what load, what fails first | a minute |

The 2 oz rerun of the board below took 11 minutes from the question to the finished report.

### 6. Follow up

| You want | Say |
|---|---|
| A cooler part | `suggest a replacement for M1` |
| A what-if | `what if the copper is 2 oz` · `what if it runs in a 50 °C room` |
| A new revision | `check the same for <new zip>`. The earlier value is kept as a comparison case |
| A comparison with the bench | Give the readings. One output reading calibrates the resistance outside the board; the rest are compared, not tuned |
| An appendix in your report | `add this to <report>.docx as APPENDIX C` |

---

## What you get

| Output | What is in it |
|---|---|
| 🧊 **3D page** | One HTML file that works offline. Switch part, load, time, colour, layer and view, and point at copper to read its values |
| 📄 **Word report** | Findings first, then tables, charts and 3D pictures, as a new file or as an appendix on a copy of your document |
| 🗂️ **Data** | `results.json` and `summary.md` with every number |

<div align="center">
<img src="docs/gifs/viewer_x1.gif" width="900" alt="The 3D page: heating over time, then voltage drop, current density and the assembly">
<br><sub>The 3D page: M1 heating from 10 s to the limit, then copper voltage drop, current density and the assembled board.</sub>
</div>

<br>

<img src="docs/example/page.jpg" alt="The interactive 3D page with findings and charts">

---

## Worked example: a board that failed

**An O-ring board, revision X1.** A 5.4 V source feeds the load through one MOSFET, M1. On the bench the output sagged and M1 ran hot at 7.3 A. The question was why, and which part would fix it.

### 1. Read the copper

The layers come straight from the Gerbers, drawn on a millimetre grid with net numbers, so that terminals can be placed and checked.

| Top | Bottom |
|:---:|:---:|
| <img src="docs/example/layer_top.jpg" alt="Top copper with nets"> | <img src="docs/example/layer_bottom.jpg" alt="Bottom copper with nets"> |

### 2. Fit the parts

<div align="center"><img src="docs/example/assembly.jpg" width="70%" alt="Assembled board model"></div>

### 3. Pass current through it

| Current density | Voltage lost in copper |
|:---:|:---:|
| <img src="docs/example/current_density.jpg" alt="Current density on the top copper"> | <img src="docs/example/voltage_drop.jpg" alt="Voltage drop along the copper"> |

M1 loses 460 mV at 7.3 A. The board copper loses 25 mV. **The part is the problem, not the layout.**

### 4. Watch it heat up

| After 10 s: 94 °C | After 40 s: 155 °C | Past the limit: 181 °C |
|:---:|:---:|:---:|
| <img src="docs/example/temp_after_10s.jpg" alt="Temperature after 10 s"> | <img src="docs/example/temp_after_40s.jpg" alt="Temperature after 40 s"> | <img src="docs/example/temp_sqj476ep_typical.jpg" alt="Temperature past the limit"> |

<sub>Each picture has its own colour scale. Temperatures are M1 junction, typical part, 27 °C room.</sub>

| Top | Bottom | M1 close up |
|:---:|:---:|:---:|
| <img src="docs/example/temp_top.jpg" alt="Temperature from the top"> | <img src="docs/example/temp_bottom.jpg" alt="Temperature from the bottom"> | <img src="docs/example/temp_m1_closeup.jpg" alt="Temperature around M1"> |

### 5. Sweep the load

<div align="center">
<img src="docs/gifs/bench_x1_sweep.gif" width="680" alt="Virtual bench: an electronic load sweeps from 0.7 to 7.3 A while the voltage and temperature dials move into the red">
<br><sub>A virtual bench drawn from the simulated results: as the load turns up from 0.7 to 7.3 A, the voltage dial falls and the temperature dial climbs into the red.</sub>
</div>

<br>

<img src="docs/example/charts.jpg" alt="Output voltage and temperature against load, and temperature over time">

### 6. Compare parts at 7.3 A

| M1 | Output | Regulation (limit 2.4 %) | M1 heat | M1 temperature |
|---|---:|---:|---:|---|
| SQJ476EP, typical | 4.846 V | 10.25 % | 3.36 W | 🔴 passes 175 °C in 62 s |
| SQJ476EP, maximum | 4.788 V | 11.34 % | 3.79 W | 🔴 passes 175 °C in 28 s |
| PSMN3R7-100BSEJ | 5.280 V | 2.22 % | 0.24 W | 🟢 45 °C |
| **SQJ180EP, maximum** | **5.287 V** | **2.10 %** | **0.19 W** | 🟢 **42 °C** |

| SQJ476EP, maximum | PSMN3R7-100BSEJ | SQJ180EP, maximum |
|:---:|:---:|:---:|
| <img src="docs/example/temp_sqj476ep_maximum.jpg" alt="SQJ476EP maximum"> | <img src="docs/example/temp_psmn3r7.jpg" alt="PSMN3R7-100BSEJ"> | <img src="docs/example/temp_sqj180ep.jpg" alt="SQJ180EP maximum"> |

SQJ180EP fits the same footprint and stays inside the 2.4 % limit up to 8.3 A. At 9.2 A it goes over, at 2.70 %. It has been simulated only, and still needs a bench test.

### 7. Check it against the bench

| Reading | Measured | Simulated | |
|---|---:|---:|---|
| SQJ476EP, 0.7 A: output | 5.386 V | 5.370 V | 0.016 V low |
| SQJ476EP, 7.3 A, 30 to 40 s: output | 4.900 V | 4.885 to 4.911 V | inside the range |
| SQJ476EP, 7.3 A, 30 to 40 s: M1 | 110 °C | 140 to 155 °C | 30 °C high |
| PSMN3R7-100BSEJ, 7.3 A: M1 | 46 °C | 45 °C | 1 °C low |

The 30 °C gap is shown, not tuned away. The camera reads the case and the model reports the junction, which may explain part of it. The wire gauge and the board thickness are assumed values.

### 8. The next revision passes

Revision X2 came back with a new MOSFET, SQJ138EP (1.8 mΩ maximum against 38 mΩ), and input and output pours on both layers joined by 42 vias. The same test was run on it.

| At 7.3 A | Output | Regulation (limit 2.4 %) | M1 temperature | Board copper drop |
|---|---:|---:|---|---:|
| X1, SQJ476EP, typical | 4.846 V | 10.25 % | 🔴 passes 175 °C in 62 s | ~25 mV |
| X2 copper, SQJ476EP, typical | 4.921 V | 8.87 % | 🔴 144 °C | 6 mV |
| X2, SQJ138EP, maximum, 1 oz | 5.313 V | 1.61 % | 🟢 33 °C | 5.0 mV |
| **X2, SQJ138EP, maximum, 2 oz** | **5.315 V** | **1.57 %** | 🟢 **32 °C** | **2.8 mV** |

**The new MOSFET is what fixes the board.** The pours cut the copper drop five times over, but with the old part M1 would still settle at 144 °C. Doubling the copper to 2 oz halves the copper loss and moves regulation by only 0.04 points, because what is left is M1 (13 mV) and the source, wires and connectors outside the board (68 mV). X2 still passes at 9.2 A (1.98 %, 35 °C on 2 oz) and in a 50 °C room. X2 has not been on the bench yet, so these results are simulated only.

---

## Multilayer boards

Inner planes, vias and ground return are solved too. This made-up 4-layer load switch is the bundled test case.

| Assembly | Temperature at 10 A | Current on inner layer 2 |
|:---:|:---:|:---:|
| <img src="docs/demo/assembly.jpg" alt="Demo board assembly"> | <img src="docs/demo/temperature.jpg" alt="Demo board temperature"> | <img src="docs/demo/inner_layer.jpg" alt="Demo board inner layer current density"> |

## How it works

```mermaid
flowchart LR
  A[Gerber and drill files] --> B[Copper and nets]
  C[Schematic, parts, wires, datasheets] --> D[board.json]
  B --> D
  D --> E[Current in 3D copper]
  E --> F[Device loss]
  F --> G[Heat in board, parts, wires]
  G -- resistance rises with temperature --> E
  G --> H[3D page, Word report, data]
```

Copper resistance and MOSFET on-resistance rise with temperature, so the two problems are solved together, step by step from load-on. That is how the model finds thermal runaway.

## How far to trust it

`selftest.py` checks the solver against textbook answers, including strip resistance, I²R heat, plate temperature and heat balance.

- **Copper voltage drop:** within a few percent, if the copper thickness is right.
- **Temperature rise:** usually within 10 to 25 % once settled. Wires, airflow and board material matter most.
- **Not covered:** signal integrity, impedance, EMI, decoupling, switching transients and airflow patterns.

More in [references/method.md](references/method.md). A simulation narrows down what to test. It does not replace the test.

## Run it without Claude

```bash
PY=$(python scripts/setup_env.py | tail -1)                  # private environment, first run takes a few minutes
"$PY" scripts/selftest.py                                    # textbook checks, seconds
"$PY" scripts/make_example.py demo                           # sample 4-layer board
"$PY" scripts/simulate.py demo/board.json out --check        # copper resistances only, seconds
"$PY" scripts/simulate.py demo/board.json out                # full run, one to two minutes
"$PY" scripts/make_viewer.py out page.html --shots shots     # 3D page and pictures
"$PY" scripts/make_report.py out report.docx --shots shots   # Word report
```

| Option | Use |
|---|---|
| `simulate.py --coarse 1.5` | A quick look on a coarser mesh |
| `simulate.py --only typ,max` | Run only the named cases |
| `simulate.py --jobs 8` | How many runs go side by side (default: cores minus two) |
| `make_report.py --base existing.docx --title "APPENDIX C: SIMULATION"` | Add the results to a copy of your own report |
| `retext.py board.json out` | Change findings or notes without running again |

Every setting in `board.json` is described in [references/board-json.md](references/board-json.md).

<details>
<summary><b>Troubleshooting</b></summary>

| Problem | Fix |
|---|---|
| `no Edge or Chrome found` | Set `BROWSER_PATH` to the browser executable |
| A picture is cut or repeats at the bottom | The tool retries by itself and names any picture to check. Take it again with `shot()` from `make_viewer.py` |
| The page is over 16 MB | Set `"fields": false` on the what-if cases, or use fewer loads |
| A copper resistance is twice the hand value | Normal for a plane fed from a pin or via group. Far more than that means a wrong terminal, layer or copper weight |
| Heat in and heat out differ by more than 2 % | Run longer (`t_max`) or refine the mesh around the hot part |
| The contents list in Word is out of date | Run `scripts/word_update.ps1` (Windows with Word) |

</details>

<details>
<summary><b>What is in this repository</b></summary>

| Path | Purpose |
|---|---|
| `SKILL.md` | The workflow Claude follows |
| `references/board-json.md` | Every setting in `board.json` |
| `references/method.md` | Physics, limits and accuracy |
| `references/parts.md` | Finding a part for the same footprint |
| `scripts/` | Gerber reader, solver, page and report builders |
| `assets/` | 3D page template and three.js (MIT licence) |
| `evals/` | Test case for the skill |
| `docs/` | Pictures and animations used on this page |

</details>

## License

MIT, see [LICENSE](LICENSE). three.js in `assets/` keeps its own MIT licence.

Claude and Claude Code are trademarks of Anthropic. This is an independent skill built for Claude Code, not an Anthropic product.
