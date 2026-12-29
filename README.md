# SBC Slow Control

The Scintillating Bubble Chamber (SBC) is a dark matter experiment. Its detector only works while temperatures and pressures stay stable. This software keeps it that way: it monitors and controls more than 120 instruments, stores their history, and alerts the operators when something goes wrong.

The original version of this system has run at Fermilab for more than four years. This repository is a cleaned-up version of that code (see [Status](#status)).

![Hydraulic system panel, with simulated readings](docs/gui_hydraulics.png)

## What it does

- **Reads** temperatures, pressures, liquid levels, valves, heaters and interlocks once per second over Modbus TCP
- **Controls** valves, pumps, heaters and automated procedures from a desktop GUI
- **Stores** readings in MySQL, for display in Grafana or Seeq
- **Raises alarms** in Slack, and through a separate path that still works if Slack is down

## How it works

```mermaid
flowchart LR
    NI[NI FieldPoint] & BO[Beckhoff PLC] & AD[Arduino] <-->|Modbus TCP| PLC

    subgraph Daemon
        PLC[PLCWorker] <--> State[(SharedState)]
        State --> DB[DatabaseWorker]
        State --> Slack[SlackWorker]
        State --> Dog[WatchdogWorker]
        State <--> Server[GUIServer]
    end

    DB --> MySQL[(MySQL)] --> Grafana
    Slack --> Channel[Slack channel]
    Dog -->|SSH tunnel| Remote[(Remote alarm database)]
    Server <-->|local socket| GUI
```

The daemon runs five threads that share one state object. The main design decisions are:

- **The GUI is a separate process.** If it crashes, data taking continues. If the daemon restarts, the GUI reconnects by itself.
- **Each thread recovers on its own.** A lost database or PLC connection raises an alarm and is retried, without stopping the other threads.
- **Alarms have two independent routes.** The remote alarm database expects regular updates, so it also notices if the whole machine goes down.
- **Valve and mode changes are stored immediately.** Steady values are stored less often, which keeps the database small.

| Module | Purpose |
|---|---|
| `daemon.py` | Entry point, starts the threads |
| `plc.py` | Modbus reads and writes |
| `plc_worker.py` | Polling loop and alarm checks |
| `database_worker.py`, `database.py` | What to store and when, and MySQL access |
| `alarm_workers.py` | Slack messages and the watchdog |
| `gui_server.py`, `messages.py` | Data exchange with the GUI |
| `gui.py`, `gui_widgets.py` | Operator interface (PySide2) |
| `instruments.py` | Addresses, defaults and limits of every instrument |

## Getting started

The daemon needs Python 3.8 or later. The GUI needs PySide2, which supports Python 3.10 and earlier.

```bash
pip install -e ".[gui,test]"
pytest                                  # no hardware needed

cp .env.example .env                    # then fill in the values, see below
set -a; source .env; set +a
python -m slowcontrol.alarm_config      # create the default alarm limits (overwrites existing ones)
python -m slowcontrol.daemon
python -m slowcontrol.gui               # in a second terminal
```

The Modbus addresses in this repository are fake. To use real hardware, put the real ones in a private JSON file and set `SBC_ADDRESS_FILE`. The format is described in `slowcontrol/instruments.py`. The daemon does not start without this file, and it rejects commands from a GUI that uses different addresses.

To start the daemon at boot and restart it after a crash, add this line to `crontab -e`:

```
@reboot /path/to/scripts/run_daemon.sh
```

## Status

The daemon was restructured and tested against simulated Modbus devices. It has **not** been run on the real detector since the cleanup. See [docs/known_issues.md](docs/known_issues.md) before deploying it.

## Credits

Designed and developed by Runze Zhang for the SBC Collaboration. Only 12 basic GUI widgets are adapted from earlier SlowDAQ code by Mathieu Laurin. They are listed in `slowcontrol/gui_widgets.py`. Released under the [MIT License](LICENSE).
