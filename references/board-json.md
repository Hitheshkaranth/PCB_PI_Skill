# board.json

Units are mm, A, V, W, °C and ohm unless the name says otherwise. Positions use the Gerber coordinates, seen from the top, for both sides of the board. File paths are relative to `board.json`.

Contents: [General](#general) · [Copper and holes](#copper-and-holes) · [Wires](#wires) · [Components](#components) · [Devices and parts](#devices-and-parts) · [Terminals and path](#terminals-and-path) · [Cases](#cases) · [Outside resistance and measurements](#outside-resistance-and-measurements) · [Mesh and cooling](#mesh-and-cooling) · [Words and pictures](#words-and-pictures) · [Errors](#errors)

## General

| Key | Meaning |
|---|---|
| `title`, `subtitle` | Shown on the page and report |
| `source_v` | Source voltage, held fixed |
| `ambient` | Room temperature |
| `loads`, `rated_load` | Load currents to run; the one the summary is about (include it in `loads`) |
| `times` | Seconds after load-on to save 3D pictures at, default `[10, 40, 120]`. The end state is always saved |
| `limits.regulation_pct` | List of limits in percent, for example `[2.4, 3]` |
| `watch` | Part the tables and pictures follow. Default: the first MOSFET in the path. Every other device with a `tj_max` gets a temperature column too |
| `t_max` | Longest simulated time in seconds (1500). A run stops sooner when it settles |

## Copper and holes

```json
"stackup": {"thickness": 1.6, "k_xy": 0.8, "k_z": 0.35,
  "layers": [{"name": "TOP", "file": "top.gbr", "t": 0.035}, {"name": "IN1", "file": "in1.gbr", "t": 0.0175, "depth": 0.2}, {"name": "BOT", "file": "bot.gbr", "t": 0.035}]},
"outline": {"file": "edge.gbr"},
"holes": {"files": ["drill.drl", {"file": "npth.drl", "plated": false}], "list": [{"at": [1, 2], "d": 0.3}], "plating": 0.025},
"silk": {"top": "silk_top.gbr", "bottom": "silk_bot.gbr"},
"min_track": 0.2
```

- Layers go from top to bottom. 1 oz is 0.035 mm, 2 oz is 0.070 mm, 0.5 oz is 0.0175 mm. `depth` is from the top of the board to the middle of an inner layer; without it, inner layers are spaced evenly. Outer layers gain plating in manufacture: use the finished thickness if it is known.
- Negative (inverted) plane layers are not supported. If a plane layer looks like a set of dots, it is negative: ask for positive Gerbers.
- `outline` can also be `{"box": [x0, y0, x1, y1]}` or `{"polygon": [[x, y], ...]}`. A box smaller than the board crops it: useful for a large board with a small hot area, but leave 20 mm or more around it.
- `min_track` drops drawn lines thinner than this from the copper layers, for films that have the board outline on them. It can also be set on one layer.
- A hole's `fill` is `none`, `solder`, `cu` or `epoxy`. Holes with a wire or a pin in them are taken as soldered.

## Wires

```json
"wires": [{"name": "TP1", "at": [12.5, 21.5], "d": 1.024, "od": 2.1, "length": 40, "count": 1, "joint_r": 2.0, "side": "top"}]
```

A wire is a terminal of the same name. `d` is the overall conductor diameter: 18 AWG 1.02 (solid) to 1.2 (stranded), 16 AWG 1.29, 20 AWG 0.81. `count` is the number of parallel wires. `length` is the length to where it reaches room temperature. `through: false` is for a wire soldered flat on a pad. `side` is the side it leaves from. `end: "free"` stops heat leaving at the far end. `strand_fill` (0.8) is the share of `d` that is copper: use 1 for solid wire.

`joint_r` is the radius of the solder joint and `joint_h` (0.46) its height. The default radius is 1.6 × `d`. The solder also carries current, so set `joint_r` to no more than half the pad.

A connector is modelled as one wire for each current-carrying pin, with the cable's gauge.

## Components

Every component has `ref`, `kind`, and optionally `side` (`top` or `bottom`), `part` (shown on the page), `standoff` (0.06) and `height` (1.0). A rectangle is `[x0, y0, x1, y1]`.

| kind | Needs | For |
|---|---|---|
| `chip` | `pads: [[x, y], [x, y]]` centres, `w` width, `pad_l` pad length | Resistors, capacitors, small inductors, shunts |
| `ic` | `body` rectangle, `pads` rectangles, optional `epad`, `die` | SOIC, SOT, QFN |
| `power` | `body`, `paddle`, `leads`; optional `solder`, `die`, `clip`, `posts`, `paddle_t`, `die_t`, `die_frac` | MOSFETs and diodes with an exposed pad: PowerPAK, DPAK, D2PAK, LFPAK |
| `tht` | `body`, `z: [from, to]` above the board, `pins: [[x, y], ...]`, `pin_d`, `joint_r` | Bridges, TO-220, electrolytics, connectors |
| `solids` | `solids` list | Anything else: heatsinks, potting, busbars |

Any component can also have `solids: [{"rect": [...], "z": [0, 2], "mat": "al"}]` (or `"circle": [x, y, d]`). `z` is measured outward from the board surface on the component's side. Materials: `cu al solder mold si alumina ceramic ferrite plastic epoxy fr4`. Add others with `"materials": {"gap_pad": [3, 3, 2.5e6]}` (conductivity in plane, through, W/mK; heat capacity J/m³K).

For `power`: `body`, `paddle` and `die` are rectangles; `leads` and `posts` are lists of rectangles. `clip` (a rectangle or a list, `clip_t` 0.2 thick) is the copper that joins the die top to the leads, and `posts` are where it comes down on them. Make it overlap the posts. They carry heat to the source copper, which matters on a small board. Without a clip only mould joins the die to the leads. If the datasheet does not show the inside, assume a clip for PowerPAK and LFPAK and none for DPAK and D2PAK, and say so. If the die size is unknown, leave `die` out.

Optional on a `chip`: `mat` (default `alumina`; use `cu` or `al` for an all-metal shunt) and `overhang` (0.35), how far the body reaches over each pad. On an `ic`: `lead_t` (0.2).

`heat_w` gives a component a fixed loss that does not depend on the load, for example a regulator or a divider.

## Devices and parts

Electrical behaviour, by component reference:

```json
"devices": {
  "M1": {"type": "mosfet", "rds_on": 0.030, "curve": [[-50, 0.67], [25, 1.0], [100, 1.5], [175, 2.13]], "rjc": 3.3, "tj_max": 175, "body_diode": {"v1mA": 0.55, "rs": 0.009}},
  "R1": {"type": "resistor", "r": 0.005, "tcr": 75, "tj_max": 155},
  "D1": {"type": "diode", "vf": [[0.1, 0.35], [1, 0.45], [5, 0.60]], "tc": -0.0015, "rjc": 2, "tj_max": 150}
},
"parts": {"SQJ180EP": {"type": "mosfet", "rds_on": 0.003, "curve": [[25, 1], [125, 1.97], [175, 2.5]], "rjc": 0.3, "tj_max": 175}}
```

- `curve` is RDS(on) relative to 25 °C, from the datasheet's "normalized on-resistance" graph at the gate voltage in use. Without a graph, use the table's values at 125 and 175 °C.
- `body_diode`: include it only where the body diode points the same way as the load current: an N-channel part with current from source to drain (ideal diode, reverse protection), or a P-channel part with current from drain to source. It caps the drop at about a diode drop once the channel is hot.
- A run stops when a part reaches `tj_max`, and the time is reported.
- `parts` holds alternatives that a case can fit. Same format as `devices`.

## Terminals and path

```json
"terminals": {"M1.S": {"layer": "TOP", "rects": [[5.4, 17.0, 5.8, 17.9]]}, "J1.1": {"hole": [4, 22]}},
"path": [{"from": "TP1", "to": "M1.S", "name": "Input copper"}, {"device": "M1"}, {"from": "M1.D", "to": "TP2", "name": "Output copper"}, {"from": "TP4", "to": "TP3", "name": "Ground return"}]
```

A terminal is where current enters or leaves copper: the pad area under the lead, not the whole pour. Name one for each side of every device. `circles: [[x, y, d]]` also works.

`path` is the series circuit in order. `"share": 0.5` on an entry means it carries half the load, for a path that splits equally or a tap that carries part of it. Two copper stretches on the same net with different loads are solved separately, which slightly misjudges the heat where they overlap.

## Cases

```json
"cases": [
  {"name": "typ", "label": "SQJ476EP, typical"},
  {"name": "max", "label": "SQJ476EP, maximum", "set": {"devices.M1.rds_on": 0.038}},
  {"name": "sqj180", "label": "SQJ180EP, maximum", "part": {"M1": "SQJ180EP"}},
  {"name": "hot", "label": "Typical, 55 °C room", "set": {"ambient": 55}, "loads": [7.3], "fields": false},
  {"name": "thin", "label": "Copper 10 % thin", "copper_scale": 0.9, "loads": [7.3], "fields": false},
  {"name": "fine", "label": "Finer mesh", "mesh_scale": 0.75, "loads": [5], "fields": false}
]
```

The first case is the main one: the board as built. `set` changes any value by its dotted path; a list such as `wires` or `stackup.layers` has to be given whole. `copper_scale` makes every copper layer thinner or thicker. Keep labels under about 25 characters, as they head table columns. `fields: false` skips the 3D pictures. `fields` must stay off for a case that changes component shapes or copper, because the page shows one geometry.

## Outside resistance and measurements

Load regulation at the load includes the source, cables and connectors. Give one of:

- `"rest_mohm": 9.3` if it is known;
- `"calibrate": {"case": "typ", "load": 7.3, "vout": 5.28}`, with `"t": 40` if it was not settled: works it out from one reading. That reading is then no longer a check;
- neither: the output is then at the board, and the page says so.

`"measured": [{"case": "typ", "load": 7.3, "t": [30, 40], "vout": 4.9, "temp": 110, "ref": "M1"}]`. `t` is a time, a range, or left out for settled.

## Mesh and cooling

`"mesh": {"h": 0.25, "part": 0.2, "refine": [[8, 17.8, 11, 18.8]], "fine": 0.08}`. `h` is the general cell size (default: board size / 90, between 0.25 and 1), `part` the size at dies, clips and wires, `fine` the size in the `refine` boxes. Put 5 or more cells across the narrowest copper. A refine box adds lines across the whole board, so keep it tight. `gap` (default 0.05) merges grid lines closer than this.

`"cooling": {"h": 25}` sets a film coefficient for moving air: about 25 W/m²K for a light fan and 50 for a strong one. `length_mm` (20) is the height of the warm face and `emissivity` is 0.9. For a closed case, use the air temperature inside as `ambient`.

## Words and pictures

`findings` (shown first on the page and in the report), `notes` (added to the assumptions), `accuracy_notes`, `photos: [{"file": "ir.jpg", "caption": "..."}]`, `labels: [{"text": "0.49 mm neck", "at": [9.4, 18.3], "side": "top", "zoom_mm": 8}]` (adds a label and a close-up view), `chart_cases: ["typ", "max"]` (up to three).

## Errors

| Message | Cause |
|---|---|
| not joined by copper | The path is wrong, a via is missing (check the drill file), or the terminal is on the wrong layer |
| no copper within 0.6 mm | Coordinates from another origin, or a bottom-side part entered mirrored |
| the mesh breaks this copper | Refine the neck |
| its heat source has no cells | Smaller `mesh.part` |
| drill units could not be worked out | Enter the holes under `holes.list` |
