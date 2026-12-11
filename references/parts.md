# Finding a replacement part for the same footprint

1. **Work out what the circuit needs.** Voltage rating with margin for transients, gate voltage really available, current, qualification (for example AEC-Q101), and any limit on gate charge. An ideal-diode controller drives the gate with microamps, so a part with five times the gate charge switches on five times slower. Check hold-up and change-over.
2. **Search by package and RDS(on)**, then open the manufacturer's datasheet for each candidate. Distributor tables mix typical and maximum values, and different gate voltages.
3. **Compare footprints by dimensions.** The same package name can cover several outlines. Check the pin order, lead pitch, lead span, and that each metal pad on the new part falls inside the board's solder mask openings. Look at the bottom view, not the top view. Note any pad that would be left without solder, or would touch copper of another net.
4. **Enter each one under `parts`** with maximum RDS(on) at the real gate voltage, its temperature curve and RthJC. Run it over all loads and at the hottest room temperature.
5. **Report a table**: part, voltage rating, maximum RDS(on), temperature at rated load in a normal and a hot room, output voltage, regulation. Include the part fitted now, at its maximum too, so the comparison is fair.
6. **Suggest one, with its trade-off.** The coolest part is often the one with the lowest voltage rating. Prefer the one that keeps the rating and passes with margin.

Say when a lower RDS(on) stops helping: once the copper neck or the wires are hotter than the part, improving the copper matters more.

Stock and price change daily. Give the date, or say that they were not checked live. Do not put project names or the user's details in searches.

The result is a part to test. Before it goes into a released design it needs a bench test for temperature, drop, gate voltage and switch-over.
