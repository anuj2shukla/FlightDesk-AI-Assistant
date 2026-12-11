"""Tests for the sample dataset and the three tools. Run:  python -m unittest discover -s tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import flight_tools as ft  # noqa: E402


class DatasetTests(unittest.TestCase):
    def test_every_flight_points_at_real_airports_and_airlines(self):
        for f in ft.FLIGHTS:
            self.assertIn(f["origin"], ft.AIRPORT_BY_CODE, f)
            self.assertIn(f["destination"], ft.AIRPORT_BY_CODE, f)
            self.assertIn(f["airline_code"], ft.AIRLINE_BY_CODE, f)
            self.assertNotEqual(f["origin"], f["destination"], f)

    def test_flight_numbers_are_unique_and_match_the_airline(self):
        numbers = [f["flight_number"] for f in ft.FLIGHTS]
        self.assertEqual(len(numbers), len(set(numbers)))
        for f in ft.FLIGHTS:
            self.assertTrue(f["flight_number"].startswith(f["airline_code"] + " "), f)

    def test_arrival_time_matches_departure_plus_duration(self):
        for f in ft.FLIGHTS:
            h, m = map(int, f["departs"].split(":"))
            total = h * 60 + m + f["duration_min"]
            self.assertEqual(f["arrives_next_day"], total >= 1440, f)
            self.assertEqual(f["arrives"], f"{total % 1440 // 60:02d}:{total % 60:02d}", f)

    def test_fares_and_days_are_sensible(self):
        for f in ft.FLIGHTS:
            self.assertGreater(f["fare_inr"], 1000, f)
            self.assertTrue(f["days"] and all(0 <= d <= 6 for d in f["days"]), f)

    def test_every_route_has_a_return_direction(self):
        pairs = {(f["origin"], f["destination"]) for f in ft.FLIGHTS}
        for a, b in pairs:
            self.assertIn((b, a), pairs)

    def test_airline_hubs_are_known_airports(self):
        for airline in ft.AIRLINES:
            for hub in airline["hubs"]:
                self.assertIn(hub, ft.AIRPORT_BY_CODE)


class ResolveTests(unittest.TestCase):
    def test_old_and_new_names_and_codes(self):
        for query, code in [("Bangalore", "BLR"), ("bombay", "BOM"), ("DEL", "DEL"), ("Delhi airport", "DEL"),
                            ("Kempegowda International Airport", "BLR"), ("Cochin", "COK"), ("Calcutta", "CCU")]:
            self.assertEqual([a["code"] for a in ft.resolve_airports(query)], [code], query)

    def test_goa_means_both_airports(self):
        self.assertEqual([a["code"] for a in ft.resolve_airports("Goa")], ["GOI", "GOX"])
        self.assertEqual([a["code"] for a in ft.resolve_airports("Mopa")], ["GOX"])

    def test_unknown_airport_lists_what_is_covered(self):
        with self.assertRaises(ft.ToolError) as ctx:
            ft.resolve_airports("Atlantis")
        self.assertIn("Delhi (DEL)", str(ctx.exception))

    def test_airline_aliases(self):
        self.assertEqual(ft.resolve_airline("vistara")["code"], "AI")
        self.assertEqual(ft.resolve_airline("6E")["code"], "6E")
        self.assertEqual(ft.resolve_airline("Air India Express")["code"], "IX")
        with self.assertRaises(ft.ToolError):
            ft.resolve_airline("Ryanair")


class SearchTests(unittest.TestCase):
    def test_basic_search_is_sorted_and_has_the_cheapest(self):
        r = ft.search_flights("Delhi", "Mumbai")
        self.assertEqual(r["route_label"], "DEL-BOM")
        self.assertGreater(r["count"], 3)
        times = [f["departs"] for f in r["flights"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(r["lowest_fare_inr"], min(f["fare_inr"] for f in r["flights"]))

    def test_airline_filter(self):
        r = ft.search_flights("DEL", "BOM", airline="IndiGo")
        self.assertTrue(r["flights"])
        self.assertTrue(all(f["airline_code"] == "6E" for f in r["flights"]))

    def test_date_filter_hides_flights_that_do_not_run_that_day(self):
        # Delhi to Kochi has an Air India Express flight on Mon, Wed and Fri only.
        monday = ft.search_flights("DEL", "COK", date="2026-12-14")
        tuesday = ft.search_flights("DEL", "COK", date="2026-12-15")
        self.assertEqual(monday["count"], tuesday["count"] + 1)

    def test_goa_search_covers_both_airports(self):
        r = ft.search_flights("Delhi", "Goa")
        self.assertEqual({f["destination"] for f in r["flights"]}, {"GOI", "GOX"})
        self.assertEqual(r["route_label"], "DEL-GOA")

    def test_no_direct_flight_suggests_connections(self):
        r = ft.search_flights("Kochi", "Pune")
        self.assertEqual(r["count"], 0)
        self.assertIn("message", r)
        self.assertTrue(r["connection_options"])

    def test_airline_that_does_not_fly_the_route(self):
        r = ft.search_flights("DEL", "GOX", airline="SpiceJet")
        self.assertEqual(r["count"], 0)
        self.assertIn("does not fly this route", r["message"])

    def test_bad_input_raises_tool_errors(self):
        with self.assertRaises(ft.ToolError):
            ft.search_flights("Delhi", "Delhi")
        with self.assertRaises(ft.ToolError):
            ft.search_flights("Delhi", "Mumbai", date="tomorrow")
        with self.assertRaises(ft.ToolError):
            ft.search_flights("Delhi", "Mumbai", date="2026-02-30")


class InfoTests(unittest.TestCase):
    def test_airline_info(self):
        a = ft.get_airline_info("Akasa")["airline"]
        self.assertEqual(a["code"], "QP")
        self.assertGreater(a["routes_in_sample"], 5)

    def test_airport_info_for_a_city_with_two_airports(self):
        airports = ft.get_airport_info("Goa")["airports"]
        self.assertEqual([a["code"] for a in airports], ["GOI", "GOX"])
        self.assertTrue(all(a["airlines_serving"] for a in airports))


class RunToolTests(unittest.TestCase):
    def test_results_are_json_and_errors_are_flagged(self):
        text, error = ft.run_tool("search_flights", {"origin": "Delhi", "destination": "Mumbai"})
        self.assertFalse(error)
        self.assertIn("flights", json.loads(text))
        text, error = ft.run_tool("search_flights", {"origin": "Nowhere", "destination": "Mumbai"})
        self.assertTrue(error)
        self.assertIn("error", json.loads(text))

    def test_unknown_tool_and_bad_arguments(self):
        self.assertTrue(ft.run_tool("book_ticket", {})[1])
        self.assertTrue(ft.run_tool("search_flights", {"origin": "Delhi"})[1])
        self.assertTrue(ft.run_tool("get_airline_info", {"airline": "IndiGo", "colour": "blue"})[1])

    def test_every_schema_has_a_function(self):
        self.assertEqual(set(ft.TOOL_NAMES), set(ft.TOOL_FUNCTIONS))


if __name__ == "__main__":
    unittest.main()
