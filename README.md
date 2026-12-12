<div align="center">

# PCB_PI Skill

### Gerbers in. Voltage drop, hot spots and a 3D answer out.

A [Claude Code](https://claude.com/claude-code) skill that checks the DC power integrity and heating of a circuit board.<br>
It solves current and heat together, in 3D, with the parts fitted.

<img src="docs/demo/temperature.jpg" width="49%" alt="3D temperature of the demo board at 10 A"> <img src="docs/demo/inner_layer.jpg" width="49%" alt="Current density on inner layer 2 of the demo board">

**The bundled 4-layer demo board at 10 A.**<br>
Left: temperature with the parts fitted. Right: current crowding on inner layer 2.

</div>

---

## What it answers

- **Does load regulation hold?** Output voltage over a sweep of load currents, with the source voltage held fixed.
- **How hot does it get, and how fast?** MOSFET, resistor and diode temperature from load-on until it settles or reaches its limit.
- **Where is the voltage lost?** The drop in each stretch of copper, each via group and each part.
- **Where is the copper too narrow?** Current density on every layer.
- **Which part would run cooler?** Replacement parts, simulated on the same board.

## Quick start

```bash
git clone https://github.com/Hitheshkaranth/PCB_PI_Skill ~/.claude/skills/pcb-pi-analysis
```

Open Claude Code in the folder that holds your Gerbers and ask in your own words:

> check the PI on this board at 2, 5 and 10 A and tell me how hot the MOSFET gets

or type `/pcb-pi-analysis`. Claude asks for anything the files cannot tell it, such as copper weight, wire gauge or room temperature.

**You need** Python 3.10 or later, and Edge or Chrome for the pictures. The first run builds its own Python environment in `~/.cache/pcb-pi-analysis`, so yours is left alone. Word is only needed to refresh the contents list when adding to an existing Word document.

## What you get

| Output | What is in it |
|---|---|
| **3D page** | One HTML file that works offline. Switch part, load, time, layer and view, and point at copper to read its values |
| **Word report** | Findings, tables, charts and 3D pictures, as a new file or as an appendix on a copy of your document |
| **Data** | `results.json` and `summary.md` with every number |

---

## Worked example: an O-ring board

The board pictures for this example are kept private, so it is told in numbers only.

A 5.4 V source feeds the load through one MOSFET, M1. The bench test showed low output voltage and a hot M1 at 7.3 A. The question was why, and which part would fix it.

### 1. Find where the voltage goes

The copper was read from the Gerbers, the parts fitted, and 7.3 A passed through it. M1 loses 460 mV. The board copper loses 25 mV. **The part is the problem, not the layout.**

### 2. Watch it heat up

M1 junction, typical part, 27 °C room: 94 °C after 10 s, 155 °C after 40 s, and past its 175 °C limit at 62 s.

### 3. Compare parts at 7.3 A

| M1 | Output | Regulation (limit 2.4 %) | M1 heat | M1 temperature |
|---|---:|---:|---:|---|
| SQJ476EP, typical | 4.846 V | 10.25 % | 3.36 W | 🔴 passes 175 °C in 62 s |
| SQJ476EP, maximum | 4.788 V | 11.34 % | 3.79 W | 🔴 passes 175 °C in 28 s |
| PSMN3R7-100BSEJ | 5.280 V | 2.22 % | 0.24 W | 🟢 45 °C |
| **SQJ180EP, maximum** | **5.287 V** | **2.10 %** | **0.19 W** | 🟢 **42 °C** |

SQJ180EP fits the same footprint and stays inside the 2.4 % limit up to 8.3 A. At 9.2 A it goes over, at 2.70 %. It has been simulated only, and still needs a bench test.

### 4. Check it against the bench

| Reading | Measured | Simulated | |
|---|---:|---:|---|
| SQJ476EP, 0.7 A: output | 5.386 V | 5.370 V | 0.016 V low |
| SQJ476EP, 7.3 A, 30 to 40 s: output | 4.900 V | 4.885 to 4.911 V | inside the range |
| SQJ476EP, 7.3 A, 30 to 40 s: M1 | 110 °C | 140 to 155 °C | 30 °C high |
| PSMN3R7-100BSEJ, 7.3 A: M1 | 46 °C | 45 °C | 1 °C low |

The 30 °C gap is shown, not tuned away. The camera reads the case and the model reports the junction, which may explain part of it. The wire gauge and the board thickness are assumed values.

### 5. Run the same test on the next revision (X2)

Revision X2 came back with two changes: M1 is now an SQJ138EP (1.8 mΩ maximum against 38 mΩ), and the input and output copper are pours on both layers, joined by 42 vias, 20 of them under the M1 drain pad. The same inputs were used: 5.4 V held fixed, 27 °C room, 1 oz copper.

| At 7.3 A | Output | Regulation (limit 2.4 %) | M1 temperature | Board copper drop |
|---|---:|---:|---|---:|
| X1, SQJ476EP, typical | 4.846 V | 10.25 % | 🔴 passes 175 °C in 62 s | ~25 mV |
| X2 copper, SQJ476EP, typical | 4.921 V | 8.87 % | 🔴 144 °C | 6 mV |
| **X2, SQJ138EP, maximum** | **5.313 V** | **1.61 %** | 🟢 **33 °C** | **5 mV** |

**The new MOSFET is what fixes the board.** The pours cut the copper drop five times over, but with the old part M1 would still settle at 144 °C. With the SQJ138EP the board passes with margin: 2.03 % and 37 °C at 9.2 A, and 2.07 % and 60 °C at 9.2 A in a 50 °C room. Thinner copper, one wire on TP2, 20 AWG wires and smaller vias each moved the result by less than 0.02 points and 2 °C.

At 7.3 A the board now takes 16 mV, 11 mV of it in M1, and the source, wires and connectors 68 mV. That outside resistance was carried over from the X1 bench reading. The X2 package had no drill file, so holes were placed where a round pad sits on both layers and the via size was assumed. X2 has not been on the bench yet, so these results are simulated only.

#### X2 with 2 oz copper

The same X2 run was repeated with 2 oz copper (0.070 mm) on both layers, from a package that now includes the drill file. The drill file confirmed all 51 holes the earlier run had inferred, in position and size. A 1 oz case in the same run reproduces the earlier X2 result exactly.

| At 7.3 A, SQJ138EP maximum | Output | Regulation (limit 2.4 %) | M1 temperature | Board copper drop | Copper heat |
|---|---:|---:|---|---:|---:|
| X2, 1 oz | 5.313 V | 1.61 % | 🟢 33 °C | 5.0 mV | 0.037 W |
| **X2, 2 oz** | **5.315 V** | **1.57 %** | 🟢 **32 °C** | **2.8 mV** | **0.020 W** |

Doubling the copper halves the copper loss but moves regulation by only 0.04 points, because the drop is set by M1 (13 mV) and by the source, wires and connectors outside the board (68 mV). With the old SQJ476EP on the 2 oz copper the board would still fail: 8.1 % and 122 °C. 2 oz still passes at 9.2 A (1.98 %, 35 °C) and in a 50 °C room (2.01 %, 59 °C at 9.2 A).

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
  C[Parts, wires, datasheets] --> D[board.json]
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
PY=$(python scripts/setup_env.py | tail -1)
"$PY" scripts/make_example.py demo                           # sample 4-layer board
"$PY" scripts/simulate.py demo/board.json out                # one to two minutes
"$PY" scripts/make_viewer.py out page.html --shots shots     # 3D page and pictures
"$PY" scripts/make_report.py out report.docx --shots shots   # Word report
```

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
| `docs/` | Pictures of the demo board used on this page |

</details>

## License

MIT, see [LICENSE](LICENSE). three.js in `assets/` keeps its own MIT licence.
