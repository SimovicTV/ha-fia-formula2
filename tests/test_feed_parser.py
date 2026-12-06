"""Unit tests for FIA feed parsing."""

import importlib.util
import pathlib
import unittest

PARSER_PATH = pathlib.Path(__file__).parents[1] / "custom_components" / "fia_formula2" / "feed_parser.py"
SPEC = importlib.util.spec_from_file_location("fia_formula2_feed_parser", PARSER_PATH)
feed_parser = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(feed_parser)
apply_hub_message = feed_parser.apply_hub_message
apply_weather_delta = feed_parser.apply_weather_delta
fresh_state = feed_parser.fresh_state
parse_clock = feed_parser.parse_clock


class FeedParserTests(unittest.TestCase):
    def setUp(self):
        self.state = fresh_state()

    def test_weather_delta_preserves_other_fields(self):
        self.assertTrue(apply_weather_delta(self.state, "2026-12-06T09:58:08.226", "humidity", "63.3"))
        self.assertTrue(apply_weather_delta(self.state, "2026-12-06T09:58:08.226", "pressure", "1014.6"))
        self.assertEqual(self.state["weather"]["humidity"], 63.3)
        self.assertEqual(self.state["weather"]["pressure"], 1014.6)
        self.assertIsNone(self.state["weather"]["track_temperature"])

    def test_older_weather_delta_is_ignored(self):
        apply_weather_delta(self.state, "2026-12-06T09:59:08.224", "windspeed", "2.5")
        self.assertFalse(apply_weather_delta(self.state, "2026-12-06T09:58:08.226", "windspeed", "3.8"))
        self.assertEqual(self.state["weather"]["wind_speed"], 2.5)

    def test_timefeed_boolean_and_remaining_time(self):
        apply_hub_message(
            self.state,
            {"M": [{"M": "timefeed", "A": ["2026-12-06T09:57:54.002", True, "00:30:06"]}]},
            100.0,
        )
        self.assertIs(self.state["clock_running"], True)
        self.assertEqual(self.state["remaining_seconds"], 1806)
        self.assertEqual(parse_clock("00:30:06"), 1806)
        self.assertEqual(parse_clock("30:06"), 1806)

    def test_trackfeed_keeps_message_and_code(self):
        apply_hub_message(
            self.state,
            {"M": [{"M": "trackfeed", "A": ["2026-12-06T09:59:34.385", {"Value": "1", "Message": "AllClear"}]}]},
            10.0,
        )
        self.assertEqual(self.state["track_status"], "AllClear")
        self.assertEqual(self.state["track_status_code"], "1")

    def test_only_leader_lap_count_is_retained(self):
        apply_hub_message(
            self.state,
            {"M": [{"M": "datafeed", "A": [
                "2026-12-06T10:00:00.000", 0,
                {"lines": [
                    {"Number": 2, "driver": {"RacingNumber": "22", "FullName": "Not stored"}, "laps": {"Value": "9"}},
                    {"Number": 1, "driver": {"RacingNumber": "15", "FullName": "Also not stored"}, "laps": {"Value": "10"}},
                ]},
            ]}]},
            10.0,
        )
        self.assertEqual(self.state["current_lap"], 10)
        self.assertNotIn("driver", self.state)
        self.assertEqual(set(self.state["_lap_lines"]["15"]), {"position", "laps"})

    def test_sparse_leader_updates_use_minimal_numeric_cache(self):
        apply_hub_message(
            self.state,
            {"M": [{"M": "datafeed", "A": ["2026-12-06T10:00:00.000", 0, {
                "lines": {
                    "15": {"Number": "1", "driver": {"RacingNumber": "15", "FullName": "Hidden"}, "laps": {"Value": "7"}},
                    "22": {"Number": "2", "driver": {"RacingNumber": "22", "FullName": "Hidden"}, "laps": {"Value": "7"}},
                }
            }]}]},
            10.0,
        )
        apply_hub_message(
            self.state,
            {"M": [{"M": "datafeed", "A": ["2026-12-06T10:00:01.000", 0, {
                "lines": {"22": {"Number": "1", "driver": {"RacingNumber": "22"}}}
            }]}]},
            11.0,
        )
        self.assertEqual(self.state["current_lap"], 7)
        apply_hub_message(
            self.state,
            {"M": [{"M": "datafeed", "A": ["2026-12-06T10:00:02.000", 0, {
                "lines": {"22": {"driver": {"RacingNumber": "22"}, "laps": {"Value": "8"}}}
            }]}]},
            12.0,
        )
        self.assertEqual(self.state["current_lap"], 8)
        self.assertEqual(set(self.state["_lap_lines"]["22"]), {"position", "laps"})


    def test_real_initial_snapshot_shape_uses_race_details_session_name(self):
        apply_hub_message(
            self.state,
            {"R": {
                "data": ["2026-12-06T09:35:19.242", {"Series": "F2", "Session": "Race"}, {
                    "1": {"Number": "1", "driver": {"RacingNumber": "1", "FullName": "Not stored"}, "laps": {"Value": "7"}},
                    "22": {"Number": "2", "driver": {"RacingNumber": "22", "FullName": "Not stored"}, "laps": {"Value": "7"}},
                }],
                "racedetailsfeed": ["2026-12-06T09:10:15.275", {
                    "Season": "Formula 2 2026", "Round": "Round 14", "Race": "Yas Marina",
                    "Circuit": "Yas Marina Circuit", "Country": "United Arab Emirates",
                    "Session": "Feature Race",
                }],
                "sessionfeed": ["2026-12-06T09:34:08.267", {"Value": "Aborted"}],
                "trackfeed": ["2026-12-06T09:36:09.21", {"Value": "2", "Message": "Yellow"}],
                "timefeed": ["2026-12-06T09:40:40.01", False, "00:44:14"],
            }},
            123.0,
        )
        self.assertEqual(self.state["session_name"], "Feature Race")
        self.assertEqual(self.state["current_lap"], 7)
        self.assertEqual(self.state["track_status"], "Yellow")
        self.assertEqual(self.state["remaining_seconds"], 2654)
        self.assertNotIn("FullName", str(self.state.get("_lap_lines")))


    def test_initial_race_details_notifies_coordinator(self):
        changed = apply_hub_message(
            self.state,
            {"R": {"racedetailsfeed": ["2026-12-06T09:10:15.275", {
                "Season": "Formula 2 2026",
                "Round": "Round 14",
                "Race": "Yas Marina",
                "Circuit": "Yas Marina Circuit",
                "Country": "United Arab Emirates",
                "Session": "Feature Race",
            }]}},
            123.0,
        )
        self.assertTrue(changed)
        self.assertEqual(self.state["circuit"], "Yas Marina Circuit")
        self.assertEqual(self.state["session_name"], "Feature Race")

    def test_snapshot_weather_and_race_details(self):
        apply_hub_message(
            self.state,
            {"R": {
                "racedetailsfeed": ["2026-12-06T09:40:00.000", {
                    "Season": "2026", "Round": "1", "Race": "Feature Race",
                    "Circuit": "Example Circuit", "Country": "Example", "Session": "Race",
                }],
                "weatherfeed": ["2026-12-06T09:40:08.179", {"airtemp": "27.4", "rainfall": "0"}],
                "sessionfeed": ["2026-12-06T09:34:08.267", {"Value": "Aborted"}],
            }},
            50.0,
        )
        self.assertEqual(self.state["season"], "2026")
        self.assertEqual(self.state["session_name"], "Race")
        self.assertEqual(self.state["session_status"], "Aborted")
        self.assertEqual(self.state["weather"]["air_temperature"], 27.4)
        self.assertEqual(self.state["weather"]["rainfall"], 0)


if __name__ == "__main__":
    unittest.main()
