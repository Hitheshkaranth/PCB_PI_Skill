# Method, limits and accuracy

## What is solved

1. **Copper.** For each copper stretch in the path, the 3D potential in all layers, plated hole walls and solder joints, with each terminal at one voltage. Resistivity is 1.724 µΩcm at 20 °C, rising 0.393 % per °C, at the local temperature. This gives the resistance, voltage drop, current density and heat in every cell.
2. **Devices.** Voltage at the present current and junction temperature. A MOSFET's loss rises with its own temperature, so it can run away: there is then no settled temperature, only a time to the limit.
3. **Heat.** Transient conduction in board, copper, parts and wires from room temperature at load-on. Surfaces lose heat by natural convection (Churchill-Chu) and radiation. Wires are 1-D fins with their own I²R loss.
4. Steps 1 to 3 repeat as the board warms. Copper is solved again every 3 °C.

Output voltage = source − load × outside resistance − every drop in the path. Load regulation here is (source − output) / source. Check that the user's specification defines it that way: some use no-load output, some the change between two loads.

## What is not modelled

- Transients, inductance, ripple, switching loss. Add switching loss as `heat_w` or say that it is left out.
- Airflow patterns, nearby hot boards, enclosures (apart from the air temperature inside).
- Contact resistance of connectors, unless it is in the outside resistance.
- Solder voids, lifted pads, over-etched copper.
- Real internal package detail. Parts are blocks with the datasheet RthJC.

## Accuracy to claim

Voltage drop in copper: within a few percent if the copper thickness is right. Real foil can be 10 % under nominal, which is usually the larger error.

Temperature rise: typically within 10 to 25 % for the settled state, dominated by wires, board conductivity (0.8 W/mK in plane, real boards 0.3 to 1.1) and cooling. Near thermal runaway small input changes make large time differences, so quote a range from the sensitivity cases and not one number.

Peak current density at a corner grows as the mesh gets finer, because the ideal answer there is infinite. Quote the neck average instead: load ÷ (width × thickness).

State accuracy by what was checked:
- which bench readings agree, and by how much, leaving out the calibration reading;
- heat balance and mesh comparison;
- what the sensitivity cases changed.

## When simulation and bench disagree

Work through these in order, and do not adjust inputs only to close the gap:

1. Was the board settled? Compare at the same time after load-on.
2. What did the instrument read? A camera reads the surface, at an assumed emissivity. Bare metal and solder can read tens of degrees low. A small part is blurred by its surroundings.
3. Where was the voltage measured? On the board, or at the end of the cable?
4. The assumed inputs: copper weight, wires, room temperature, gate voltage.
5. A MOSFET's drop gives its temperature: measured drop ÷ current ÷ RDS(on) at 25 °C, looked up on the curve. This is often more reliable than the camera.
6. If it is still unexplained, say so, and suggest the test that would settle it. Usually that is the device drop and temperature together every 5 s from load-on.

## Checks made by selftest.py

Strip resistance and current density, via barrel resistance, I²R heat, plate temperature rise against h × area, heat balance, reported part temperature and device curves. Run it after any change to `model.py`.
