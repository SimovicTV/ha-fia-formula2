"""Constants for the FIA Formula 2 Live Timing integration."""

from typing import Final

DOMAIN: Final = "fia_formula2"
NAME: Final = "FIA Formula 2 Live Timing"
DEFAULT_HUB_URL: Final = "https://ltss.fiaformula2.com/streaming"
LIVE_TIMING_PAGE: Final = "https://www.fiaformula2.com/livetiming/index.html"
SIGNALR_CLIENT_PROTOCOL: Final = "1.5"
HUB_NAME: Final = "streaming"
SERIES: Final = "F2"

JOIN_FEEDS: Final = ["data", "weather", "status", "time", "racedetails"]
DATA_FEEDS: Final = [
    "data",
    "weatherfeed",
    "sessionfeed",
    "trackfeed",
    "timefeed",
    "racedetailsfeed",
]

PLATFORMS: Final = ["sensor", "binary_sensor"]

TRACK_STATUS_CODES: Final = {
    "1": "AllClear",
    "2": "Yellow",
    "4": "SafetyCar",
    "5": "Red",
    "6": "VirtualSafetyCar",
}
