# Known issues

## To resolve before running on the detector

1. **`PT1361` has no data.** It is drawn on the Fluid System tab but is not in the instrument tables, so it always shows 0. `PT2343` is the opposite: it is read and stored, but its alarm limits cannot be set in the GUI. One may have replaced the other.
2. **Interlock "Busy" and "COND" share a bit** (bit 2) in `plc.INTERLOCK_BITS`. This looks like a copy error. Check it against the PLC program.
3. **Pressure cycle parameters cannot be written.** The original code looked up addresses that do not exist, so this command always failed. See the TODO in `plc.py`.
4. **Some instruments share a real address:** `PT1101` with `SERVO3321_IN_REAL`, and six digital inputs with each other (`PS8302`, `UPS_LOW_BATT`, `LS2126` to `LS2129`). Check the private address file against the PLC program.
5. **A reading of NaN does not raise an alarm**, because every comparison with NaN is false.
6. **Disconnected devices read as 0**, which is stored in the database and can trigger low-limit alarms.

## Fixed during the cleanup

- **The GUI failed on every update** because it looked up names that the daemon does not send (`PT1361`, `UPS_ON`, `UPS_LOW`). On Linux this closed the GUI. On Windows it only printed an error.
- **The GUI did not wait for the daemon.** It now retries until the daemon is available. Commands clicked while disconnected are dropped.
- **Some setpoints were never written.** About 0.6% of values with decimals (1.2 and 3.4, for example) raised an error during conversion, and the command was dropped.
- **Pump mode history was wrong.** Changes of `PUMP3305_MODE0` to `MODE3` never reached the database.
- **Threads could die during a long outage.** Each failure restarted `run()` from inside itself, which hits Python's recursion limit after about 1000 failures.
- **The SSH password was printed** to the terminal at startup.

## Planned

- Split `gui.py`. `MainWindow` is still about 11,000 lines, mostly repeated code for each instrument.
- Replace the pickled GUI messages with JSON.
