---
name: pcb-pi-analysis
description: DC power-integrity and heating analysis of a PCB from its Gerber files. Solves current and heat together in 3D for a range of load currents, with the parts fitted, and reports voltage drop, load regulation, current density in copper necks and vias, and MOSFET, resistor or diode temperature over time. Compares replacement parts, checks against bench readings, and produces an interactive 3D page and a Word report or appendix. Use it whenever someone wants PI analysis, IR drop, voltage drop, load regulation, trace or copper heating, "will this MOSFET overheat", thermal simulation of a board, a cooler part for the same footprint, or a simulation to back up a test report, and has Gerbers or a board to describe, even if they never say "power integrity". Not for signal integrity, impedance, EMI, or AC PDN/decoupling analysis.
---

# PCB power integrity and heating

Turns fabrication files into a coupled electro-thermal model, runs it over load current, and reports the result. All board-specific facts go in one file, `board.json`. The scripts are general, so change the scripts only to fix a bug.

Work in a folder for the job (for example `<project>/pi/`), not in this skill's folder. The user's own files are read only. In every command below, `scripts/` means the `scripts` folder of this skill, so give its full path.

```
PY=$(python <skill>/scripts/setup_env.py | tail -1)     # private Python environment, first use takes a few minutes
"$PY" <skill>/scripts/selftest.py                       # textbook checks, seconds. Stop if any fail
```

## 1. Gather the inputs

Read everything the user supplied first: schematic, test report, BOM, datasheets, photographs. Most inputs are already in there. Then list what is missing.

These inputs change the answer most, so never fill them in silently:

| Input | Why it matters |
|---|---|
| Source voltage, and where it is held | Hold it at the reported value. Only the load changes, unless the user says otherwise. Held on the board or at the far end of the supply wires? The wires are counted for heat only, so put their resistance in `rest_mohm` if they are inside the regulation limit |
| Copper weight of each layer | Copper drop and neck heating scale directly with it. The Gerbers do not contain it |
| Room temperature | Every temperature shifts with it, and at high load a hot MOSFET can run away |
| Wires: gauge, length, how many | On a small board the wires carry off much of the heat |
| Enclosure, airflow, heatsink | The default is still open air |
| Device data | Typical and maximum RDS(on) at the real gate voltage, its temperature curve, RthJC |

Ask once, for all the gaps together, with the value you would otherwise assume. If the user is away or says to go on, use that value, put it in `notes`, and say in the reply which ones are assumed.

## 2. Look at the board

```
"$PY" scripts/inspect_board.py files <gerber folder>
```

Identify the copper layers, the outline, the drill file and the silkscreen. Write a first `board.json` with only `stackup`, `outline`, `holes`, `silk` and `min_track`, then:

```
"$PY" scripts/inspect_board.py board board.json look
```

**Open the pictures it draws.** They show each copper layer on a mm grid with silkscreen and net numbers. `nets.json` gives pad centres and sizes. Check that:

- the board size is right and the bottom layer lines up with the top one (pads sit around the holes);
- a board outline drawn on a copper film is not read as copper. If it is, set `min_track` just above its line width;
- the current direction makes sense for each part. Source to drain is normal for an N-channel ideal diode or a P-channel high-side switch, but an N-channel part used as a switch that way cannot turn off. Tell the user if it looks wrong;
- the nets agree with the schematic. Two nets that should be separate but share a number mean a short in the reading;
- if an earlier run inferred the holes because there was no drill file, and a drill file arrives later, check every hole against it (position and size) before reusing the earlier model, and say in `notes` that the drill file now confirms them.

## 3. Describe the parts and the load path

Read [references/board-json.md](references/board-json.md) for the format. `scripts/make_example.py DIR` writes a complete 4-layer example to copy from.

- Follow the current from the input terminal to the output terminal on the schematic, and back through ground if the return is on this board. Each copper stretch or device in series is one `path` entry.
- Take pad positions from `nets.json`, not by eye. Match references through the silkscreen and schematic, and confirm orientation from pin 1.
- Model every part that is hot, large, or beside the hot part. Small parts far away hardly matter. Leave out parts marked not fitted.
- Put a `mesh.refine` box on the narrowest copper. `inspect_board.py neck board.json LAYER X1,Y1 X2,Y2` gives its width, and its position if there is a distinct neck. If there is none, refine the via groups and the terminals, where current crowds.

```
"$PY" scripts/simulate.py board.json out --check
```

This prints each copper resistance in seconds. Compare a track-like stretch with length ÷ (width × thickness) × 1.724e-8 Ωm by hand. Being out by 2x there means a wrong terminal, layer or copper weight, and everything after it would be wrong too. The formula is too low for a plane fed from a pin or a via group, because current has to spread out from it: nearly twice the hand value is normal there.

## 4. Run

Choose `cases` that answer the question, usually:

- typical device over all loads, and maximum device over all loads (the worst case decides pass or fail). If only a maximum is known, use it as the main case and say so;
- each replacement part, at its maximum RDS(on);
- the uncertain inputs at the rated load: wire gauge and number, board conductivity, copper 10 % thin (`"copper_scale": 0.9`). Run them at the highest load as well if the result there is close to a limit. Set `"fields": false` on these, as they need no pictures;
- the hottest room the product must work in. If nobody has said, use 50 °C and call it an assumption;
- when a rerun changes one input (copper weight, a part, a revision), keep the earlier value as a case, so the page shows what the change bought: going from 1 oz to 2 oz, a `"copper_scale": 0.5` case is the 1 oz board. It should reproduce the earlier run's numbers; if it does not, something else changed.

```
"$PY" scripts/simulate.py board.json out --coarse 1.5     # quick look
"$PY" scripts/simulate.py board.json out                  # final
```

Run both in the background: they outlast a foreground command. Runs go side by side, but they slow each other down. On 16 cores, about 20 runs at 100,000 to 230,000 cells take around 10 minutes. `--check` prints the cell count. Tell the user roughly how long it will take.

Before using any number, check:

- heat in and heat out agree within about 2 % for settled runs;
- one case with `"mesh_scale": 0.75` gives nearly the same temperature;
- results move the right way: more current is hotter, lower RDS(on) is cooler.

## 5. Compare with measurement

Put bench readings in `measured`. If one good output reading exists, `calibrate` works out the resistance outside the board from it. That reading then matches by construction, so it proves nothing; the tool labels it that way, and so should you.

**Do not tune other inputs until the model matches.** A model fitted to one reading looks accurate and predicts badly. Report the gap and its likely causes. Thermal cameras often read low on shiny or small parts, read the case and not the junction, and may have been read before the board settled. [references/method.md](references/method.md) covers the physics, the limits and what accuracy to claim.

## 6. Find a better part (when asked, or when a part fails)

Read [references/parts.md](references/parts.md). In short: the footprint must match by datasheet dimensions and pin order, not package name; keep the voltage rating; compare maximum RDS(on) at the real gate voltage; simulate each one on this board. Call it a part to test, not a fix, until it has been on the bench.

## 7. Deliver

```
"$PY" scripts/make_viewer.py out page.html --shots shots
"$PY" scripts/make_report.py out report.docx --shots shots
"$PY" scripts/make_report.py out new.docx --shots shots --base existing.docx --title "APPENDIX C: SIMULATION"
```

- Write `findings` in `board.json` yourself before building: three to six plain sentences with the decision first. They head both the page and the report. Without them the report only restates numbers and the page has no verdict. Say so when a pass is close to its limit, or fails with thin copper or in a hot room. Rebuilding does not need a new simulation: copy the changed text into place with `scripts/retext.py board.json out`.
- Thermal-camera pictures go in `photos`. They appear in both the page and the report.
- `--base` copies the user's document and adds to the copy. Then run `scripts/word_update.ps1` (Windows with Word) to update the contents lists and make a PDF. Look at every new page: the Read tool opens the PDF.
- Look at every picture in `shots`, and take it again if the tool says it may be torn. To see other views, use `shot(page, file, 'case=1&load=10&by=J&view=top&layer=2')` from `make_viewer.py`: `by` is T, V, J or A (assembly), `view` is iso, top, bot or s0, s1 and so on.
- Then open the page for the user, or give its full path if they are away.
- A page built by an older version of the skill can be rebuilt with the current viewer from its `out` folder: `make_viewer.py <old out> page.html`. No new simulation is needed.
- For a video or an animated demo, load the page with `#shot=1&case=..&load=..&by=T&view=iso`, wait for `window.__ready`, then per frame set `window.__v.V.th` (azimuth), `.ph` (elevation) and `.r` (distance), call `__v.draw()`, wait two animation frames and take a screenshot. `__v.S.t` and `__v.paint()` step through the time frames.
- Board files are often confidential. Keep the page local unless the user asks to publish it. If they do, say what it would reveal, and check who can see it before each update.

## What to say at the end

Lead with the answer: does it pass, up to what load, and what fails first. Give the numbers at the rated load, then the part suggestion. State which inputs were assumed, how the simulation compared with the bench, and that untested parts are simulated only. Do not call the analysis accurate without naming the reading that supports it.
