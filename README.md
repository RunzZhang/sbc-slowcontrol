# SBC Slow Control

The Scintillating Bubble Chamber (SBC) is a dark matter experiment. Its detector only works while temperatures and pressures stay stable. This software monitors and controls more than 120 instruments, stores their history, and alerts the operators when something goes wrong.

This system has run at Fermilab for more than four years. This public version has the passwords removed, fake Modbus addresses and a few bug fixes, and was tested on simulated hardware.

![Hydraulic system panel, with simulated readings](docs/gui_hydraulics.png)

## What it does

- **Reads** temperatures, pressures, liquid levels, valves, heaters and interlocks once per second over Modbus TCP
- **Controls** valves, pumps, heaters and automated procedures from a desktop GUI
- **Stores** readings in MySQL, for display in Grafana or Seeq
- **Raises alarms** in Slack, and through a separate path that still works if Slack is down

## How it works

There are two main programs:

- `SBC_background.py` runs all the time. It reads the instruments, saves the data and sends alarms.
- `SBC_GUI.py` is the operator interface. It gets its data from the background program through a local socket.

They are separate so that a problem in the GUI never stops the data taking.

```mermaid
flowchart LR
    NI[NI FieldPoint] & BO[Beckhoff PLC] & AD[Arduino] <-->|Modbus TCP| PLC

    subgraph SBC_background.py
        PLC[UpdatePLC] <--> Data[(shared data)]
        Data --> DB[UpdateDataBase]
        Data --> Slack[Message_Manager]
        Data --> Dog[LocalWatchdog]
        Data <--> Server[UpdateServer]
    end

    DB --> MySQL[(MySQL)] --> Grafana
    Slack --> Channel[Slack channel]
    Dog -->|SSH tunnel| Remote[(Remote alarm database)]
    Server <-->|local socket| GUI[SBC_GUI.py]
```

Each box in `SBC_background.py` is a thread. They share the data through dictionaries, each protected by a lock. If one thread has an error, such as a lost database connection, it raises an alarm and starts again while the others keep running.

| File | Purpose |
|---|---|
| `SBC_background.py` | Background program: data taking, alarms and database writes |
| `SBC_GUI.py` | Operator interface |
| `SBC_GUI_Widgets.py` | Widgets used by the interface |
| `SBC_env.py` | Addresses, default values and limits of every instrument |
| `SBC_alarm_autoload.py` | Loads the alarm limits from a csv file |
| `SBC_watchdog_database.py` | MySQL and remote alarm database classes |
| `BKG_init.sh` | Restarts the background program after a crash or reboot |

## Getting started

The background program needs Python 3.8 or later. The GUI needs PySide2, which supports Python 3.10 and earlier.

```bash
pip install -e ".[gui,test]"
pytest                             # no hardware needed

cp .env.example .env               # then fill in the values
set -a; source .env; set +a

cd slowcontrol
mkdir -p ~/.config/sbcconfig
python SBC_alarm_autoload.py       # create the default alarm limits (overwrites existing ones)
python SBC_background.py
python SBC_GUI.py                  # in a second terminal
```

The Modbus addresses in this repository are fake. To use real hardware, put the real ones in a private JSON file and set `SBC_ADDRESS_FILE`. The format is described in `SBC_env.py`.

To start the background program after a reboot, add this line to `crontab -e`:

```
@reboot /path/to/slowcontrol/BKG_init.sh
```

## Credits

Designed and developed by Runze Zhang for the SBC Collaboration. Only 12 basic GUI widgets are adapted from earlier SlowDAQ code by Mathieu Laurin. They are listed in `SBC_GUI_Widgets.py`. Released under the [MIT License](LICENSE).
