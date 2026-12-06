> **Off-season notice — December 2026:** The 2026 FIA Formula 2 season has concluded, so live-session testing of this integration is paused until the 2027 season. This project is still in early development (0.1.0) and has not yet been fully validated in Home Assistant during an active F2 session. Live-feed verification and any required fixes will continue when the 2027 season begins.

# FIA Formula 2 Live Timing for Home Assistant

A custom Home Assistant integration that reads the FIA Formula 2 Live Timing feed and exposes only:

- **Session & Race Control**: session, session status, track status, countdown, race/event metadata and the leader's lap counter.
- **Weather**: air and track temperature, humidity, pressure, wind speed/direction and rainfall.

It deliberately does **not** expose driver names, racing numbers, positions, lap times, sectors, rankings, statistics or commentary.

> **Project status: early development (0.1.0).** The feed structure and selected fields have been derived from the FIA Live Timing JavaScript and WebSocket frames supplied for this project. The integration has not yet been validated against a live FIA session from inside Home Assistant. The endpoint may change or may be region/session dependent.

## Entities

### Session & Race Control

| Entity | Description |
|---|---|
| `sensor.f2_session_name` | Session name from `racedetailsfeed.Session` (with fallback from the data feed) |
| `sensor.f2_session_status` | FIA session status, e.g. `Started`, `Aborted`, `Finished`, `Finalised` |
| `sensor.f2_track_status` | FIA track status message, e.g. `AllClear`, `Yellow`; includes the raw code as an attribute |
| `sensor.f2_remaining_time` | Countdown formatted as `HH:MM:SS` |
| `binary_sensor.f2_clock_running` | Direct mapping of the `timefeed` boolean (`freerun`) |
| `sensor.f2_current_lap` | Completed-lap counter reported for the timing line in P1 (the FIA `laps.Value` field) |
| `sensor.f2_race_name` | Race name |
| `sensor.f2_circuit` | Circuit name |
| `sensor.f2_round` | Round number |
| `sensor.f2_season` | Season |
| `sensor.f2_country` | Country |
| `sensor.f2_date` | Session date from the event metadata |

**Lap-counter semantics:** The supplied FIA JavaScript stores `line.laps.Value` as `NumberOfLaps` and selects the line whose `Number` is `1` as the leader. This integration therefore exposes that leader's FIA completed-lap count as `sensor.f2_current_lap`; it does not guess the lap currently being driven or a race lap total.

### Weather

| Entity | Unit | FIA feed key |
|---|---:|---|
| `sensor.f2_air_temperature` | °C | `airtemp` |
| `sensor.f2_track_temperature` | °C | `tracktemp` |
| `sensor.f2_humidity` | % | `humidity` |
| `sensor.f2_pressure` | hPa | `pressure` |
| `sensor.f2_wind_speed` | m/s | `windspeed` |
| `sensor.f2_wind_direction` | ° | `winddir` |
| `sensor.f2_rainfall` | Not declared | `rainfall` |

The rainfall unit is intentionally omitted because the supplied source material did not establish its unit.

## Intended use with F1-Marshal-Panel

This integration is also intended to be used as a Home Assistant data source for the **[F1-Marshal-Panel](https://github.com/SimovicTV/F1-Marshal-Panel)** project.

F1-Marshal-Panel is an ESPHome-based LED marshal panel that receives the current track status from a Home Assistant sensor and displays the corresponding flag or safety-car effect. The original panel project was built around the Formula 1 Racing Sensor entity:

```yaml
sensor.f1_session_track_status
```

When using the panel with this FIA Formula 2 integration, the Home Assistant entity mapping must be adapted: use the FIA Formula 2 track-status entity:

```yaml
sensor.f2_track_status
```

**Important:** The panel's ESPHome configuration and/or Home Assistant automation must be updated to read `sensor.f2_track_status` instead of `sensor.f1_session_track_status`. Check the exact state strings expected by the panel (for example, clear, yellow, red, Safety Car and Virtual Safety Car) and map the FIA values accordingly. The FIA integration currently exposes the track status message as received from the feed (such as `AllClear`, `Yellow`, `Red`, `SafetyCar` and `VirtualSafetyCar`); these values may need translation in the panel logic or a Home Assistant template sensor.

The two repositories remain separate projects: this repository provides FIA Formula 2 live data, while F1-Marshal-Panel provides the LED panel hardware and display firmware. No automatic entity replacement is made in the panel repository.

## Installation

### Home Assistant 2026.11 and later

Home Assistant's built-in **Marketplace** replaces the old HACS custom integration starting with 2026.11. Once this repository is public:

1. Open **Settings → Marketplace**.
2. Choose **Add from link**.
3. Enter `SimovicTV/ha-fia-formula2`.
4. Install the integration and restart Home Assistant if requested.
5. Go to **Settings → Devices & services → Add integration**.
6. Search for **FIA Formula 2 Live Timing**.
7. Keep the default SignalR hub URL unless the FIA endpoint changes.

### Manual installation

Copy `custom_components/fia_formula2` into `<config>/custom_components/fia_formula2`, restart Home Assistant, then add **FIA Formula 2 Live Timing** from **Settings → Devices & services**.

## Configuration

The integration has one setting: the FIA SignalR hub URL. The current default is:

```text
https://ltss.fiaformula2.com/streaming
```

This is based on the `/streaming/hubs` host observed in the supplied browser network capture. The earlier capture also mentioned `tss.fiaformula2.com`; if the default endpoint does not connect, check the current browser's WebSocket handshake host and enter that host's `/streaming` URL in the config flow.

No FIA username, password, browser cookie, session cookie, authorization header or connection token is required or stored by this integration. The connection token is negotiated dynamically and kept in memory only for that connection.

## Data handling

- Uses the classic ASP.NET SignalR 2.x protocol observed in the FIA Live Timing page, not the newer ASP.NET Core SignalR protocol.
- Requests the `JoinFeeds` and `GetData2` methods for the `F2` series.
- Subscribes to `sessionfeed`, `trackfeed`, `timefeed`, `weatherfeed`, `racedetailsfeed` and `data` only as needed for the selected entities.
- Weather updates are incremental; each received field updates its own value while other last-known weather values are retained.
- The clock is extrapolated locally once per second only when FIA's `timefeed` boolean is `true`, matching the supplied FIA page logic.
- For sparse timing updates, a short-lived in-memory lookup keyed by the FIA racing number retains only position and completed-lap count; names, sectors, timing stats and other driver fields are discarded. The lookup is not published as entity state or attributes.
- Reconnect uses bounded exponential backoff. Last-known values are retained while the feed is disconnected, but entities become unavailable until the feed reconnects.

## Development and tests

The parser tests use the feed shapes from the supplied FIA capture and do not require Home Assistant or network access:

```bash
python -m unittest discover -s tests -v
```

Run Ruff if installed:

```bash
ruff check .
ruff format --check .
```

## Limitations

- FIA can change the endpoint, hub methods, message schema or availability of the live feed without notice.
- The integration has not yet been confirmed against an active 2026 F2 session from a running Home Assistant instance.
- It has not been confirmed whether `rainfall` is mm, a rate, or another representation; no unit is advertised.
- The FIA feed may not publish every field at every moment. An entity remains unavailable until its first value arrives after setup.
- `sensor.f2_current_lap` is specifically the leader's completed-lap count reported by FIA, not a calculated race distance or a guaranteed live lap ordinal.

## License

MIT. See [LICENSE](LICENSE).
