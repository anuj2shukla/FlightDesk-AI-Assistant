"""Generate the sample schedule and the browser preview data.

Writes:
  data/flights.json   one record per flight, both directions of every route
  preview-data.js     airports, airlines and flights for preview mode in the browser

Run from anywhere:  python scripts/build_data.py

Flight numbers, times and fares are invented sample data. airports.json and
airlines.json are edited by hand; re-run this script after changing any of them.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Fare multiplier per airline, aircraft used, and first flight number plus step.
AIRLINE_FARE = {"6E": 1.00, "AI": 1.22, "IX": 0.96, "QP": 0.97, "SG": 0.95, "9I": 1.05}
AIRCRAFT = {
    "6E": ["Airbus A320neo", "Airbus A321neo"],
    "AI": ["Airbus A320neo", "Airbus A321"],
    "IX": ["Boeing 737-800"],
    "QP": ["Boeing 737 MAX 8"],
    "SG": ["Boeing 737-800"],
    "9I": ["ATR 72-600"],
}
NUMBERING = {"6E": (200, 13), "AI": (402, 11), "IX": (1011, 17), "QP": (1101, 9), "SG": (121, 23), "9I": (601, 5)}

# (airport A, airport B, typical minutes, base one-way fare in INR, flights)
# Each flight: (airline, departs A, departs B[, days]). Days: 1 = Monday ... 7 = Sunday; omitted means daily.
ROUTES = [
    ("DEL", "BOM", 130, 5400, [("6E", "06:10", "07:20"), ("AI", "07:45", "09:05"), ("QP", "10:30", "12:15"), ("6E", "15:40", "17:00"), ("AI", "19:30", "21:10"), ("IX", "21:05", "22:30")]),
    ("DEL", "BLR", 170, 6500, [("6E", "05:45", "06:40"), ("AI", "09:10", "10:15"), ("QP", "13:20", "15:00"), ("6E", "17:55", "20:30"), ("SG", "21:15", "22:40")]),
    ("DEL", "MAA", 175, 6900, [("6E", "06:30", "07:25"), ("AI", "10:00", "11:20"), ("6E", "14:40", "16:35"), ("SG", "19:10", "21:30")]),
    ("DEL", "CCU", 140, 5800, [("6E", "06:00", "07:40"), ("AI", "08:20", "10:30"), ("IX", "13:05", "15:25"), ("6E", "18:40", "20:10")]),
    ("DEL", "HYD", 145, 5600, [("6E", "05:55", "07:10"), ("AI", "11:15", "13:00"), ("QP", "15:30", "17:20"), ("SG", "20:00", "21:45")]),
    ("DEL", "AMD", 100, 4200, [("6E", "07:20", "08:25"), ("AI", "12:30", "14:00"), ("QP", "17:45", "19:30"), ("6E", "21:30", "22:15")]),
    ("DEL", "COK", 215, 8200, [("6E", "06:40", "09:55"), ("AI", "09:30", "12:50"), ("IX", "14:20", "18:00", "135")]),
    ("DEL", "GOI", 170, 7100, [("6E", "07:00", "09:55"), ("AI", "10:45", "13:30"), ("SG", "16:00", "19:00", "246")]),
    ("DEL", "GOX", 170, 7300, [("6E", "08:30", "11:50"), ("QP", "13:55", "17:15")]),
    ("DEL", "PNQ", 135, 5000, [("6E", "06:25", "08:30"), ("AI", "10:55", "13:10"), ("QP", "16:10", "18:25")]),
    ("DEL", "JAI", 65, 3600, [("6E", "07:30", "10:05"), ("9I", "12:45", "14:10"), ("AI", "18:20", "20:10")]),
    ("BOM", "BLR", 105, 4300, [("6E", "06:20", "08:40"), ("AI", "09:50", "11:30"), ("QP", "12:45", "14:20"), ("IX", "16:10", "18:00"), ("6E", "19:30", "21:15")]),
    ("BOM", "MAA", 115, 4700, [("6E", "07:10", "09:15"), ("AI", "11:40", "13:35"), ("SG", "15:20", "17:50"), ("QP", "18:55", "21:00")]),
    ("BOM", "CCU", 165, 6600, [("6E", "06:50", "08:55"), ("AI", "12:10", "14:30"), ("IX", "17:30", "19:45")]),
    ("BOM", "HYD", 90, 3900, [("6E", "06:05", "07:15"), ("QP", "09:40", "11:20"), ("AI", "13:15", "15:00"), ("SG", "18:45", "20:10"), ("6E", "21:00", "22:35")]),
    ("BOM", "COK", 120, 4900, [("6E", "06:45", "08:30"), ("AI", "10:20", "12:50"), ("IX", "14:10", "16:30"), ("QP", "19:00", "21:20", "1246")]),
    ("BOM", "GOI", 70, 3300, [("6E", "07:35", "09:45"), ("AI", "11:05", "13:40"), ("QP", "14:30", "16:45"), ("SG", "18:20", "20:10"), ("6E", "20:55", "22:30")]),
    ("BOM", "AMD", 75, 3500, [("6E", "06:55", "08:30"), ("AI", "12:25", "14:05"), ("QP", "17:15", "19:00"), ("6E", "20:30", "22:10")]),
    ("BOM", "JAI", 120, 5100, [("6E", "08:15", "10:00"), ("AI", "15:35", "17:45"), ("SG", "19:40", "21:30", "357")]),
    ("BLR", "MAA", 65, 2900, [("6E", "06:10", "07:30"), ("AI", "08:45", "10:10"), ("IX", "11:20", "13:05"), ("QP", "14:55", "16:35"), ("6E", "18:15", "20:00"), ("SG", "20:40", "22:15")]),
    ("BLR", "HYD", 80, 3300, [("6E", "06:30", "08:05"), ("AI", "09:35", "11:30"), ("QP", "13:10", "15:00"), ("SG", "16:50", "18:20"), ("6E", "20:20", "22:00")]),
    ("BLR", "COK", 70, 3100, [("6E", "07:05", "09:00"), ("IX", "10:40", "12:35"), ("AI", "15:10", "17:25"), ("QP", "19:25", "21:40")]),
    ("BLR", "GOI", 75, 3600, [("6E", "06:45", "08:20"), ("AI", "11:30", "13:00"), ("QP", "15:50", "17:55"), ("IX", "19:05", "20:40", "2467")]),
    ("BLR", "GOX", 80, 3800, [("6E", "08:40", "10:50"), ("QP", "14:45", "16:50")]),
    ("BLR", "CCU", 150, 5900, [("6E", "05:50", "07:35"), ("AI", "10:30", "12:20"), ("IX", "15:25", "17:30"), ("6E", "19:15", "21:20")]),
    ("BLR", "PNQ", 95, 3900, [("6E", "07:50", "09:35"), ("AI", "12:00", "14:05"), ("QP", "16:35", "18:20")]),
    ("BLR", "JAI", 160, 6300, [("6E", "06:00", "08:15"), ("AI", "14:15", "16:30", "1357")]),
    ("MAA", "HYD", 85, 3400, [("6E", "06:40", "08:20"), ("AI", "11:10", "13:05"), ("SG", "15:45", "17:25"), ("QP", "19:50", "21:30")]),
    ("MAA", "COK", 80, 3300, [("6E", "07:15", "09:00"), ("IX", "12:20", "14:00"), ("AI", "16:55", "18:50"), ("6E", "20:35", "22:20")]),
    ("MAA", "CCU", 140, 5400, [("6E", "06:25", "08:45"), ("AI", "11:50", "13:55"), ("IX", "17:10", "19:25")]),
    ("HYD", "GOI", 85, 3700, [("6E", "07:25", "08:45"), ("QP", "12:35", "14:10"), ("SG", "17:30", "19:25", "1357")]),
    ("HYD", "PNQ", 80, 3500, [("6E", "06:15", "08:00"), ("AI", "10:10", "12:25"), ("QP", "18:05", "20:20")]),
    ("CCU", "HYD", 130, 5200, [("6E", "06:35", "08:15"), ("AI", "09:55", "12:30"), ("IX", "15:15", "17:40"), ("SG", "19:40", "21:50")]),
]


def to_minutes(hhmm):
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def to_hhmm(total):
    total %= 1440
    return f"{total // 60:02d}:{total % 60:02d}"


def fare(base, airline, departs):
    """Indicative fare: cheaper at off-peak hours, dearer at peak, rounded to a x99 price."""
    hour = int(departs[:2])
    if hour < 6 or hour >= 22:
        time_factor = 0.92
    elif 7 <= hour < 10 or 17 <= hour < 21:
        time_factor = 1.10
    else:
        time_factor = 1.0
    return int(round(base * AIRLINE_FARE[airline] * time_factor / 100.0)) * 100 - 1


def build_flights():
    counters = {code: 0 for code in NUMBERING}
    flights = []
    for a, b, duration, base, entries in ROUTES:
        for direction, (origin, destination) in enumerate(((a, b), (b, a))):
            for index, entry in enumerate(entries):
                airline, dep_a, dep_b = entry[:3]
                days = entry[3] if len(entry) > 3 else "1234567"
                departs = dep_a if direction == 0 else dep_b
                minutes = duration + (-5, 0, 5)[(index + direction) % 3]
                start, step = NUMBERING[airline]
                number = start + step * counters[airline]
                counters[airline] += 1
                arrival = to_minutes(departs) + minutes
                options = AIRCRAFT[airline]
                flights.append({
                    "flight_number": f"{airline} {number}",
                    "airline_code": airline,
                    "origin": origin,
                    "destination": destination,
                    "departs": departs,
                    "arrives": to_hhmm(arrival),
                    "arrives_next_day": arrival >= 1440,
                    "duration_min": minutes,
                    "aircraft": options[(index + direction) % len(options)],
                    "days": [int(c) - 1 for c in days],
                    "fare_inr": fare(base, airline, departs),
                })
    flights.sort(key=lambda f: (f["origin"], f["destination"], f["departs"]))
    return flights


def main():
    flights = build_flights()
    lines = ",\n".join(json.dumps(f, separators=(",", ":")) for f in flights)
    (DATA / "flights.json").write_text("[\n" + lines + "\n]\n", encoding="utf-8")

    sys.path.insert(0, str(ROOT))
    import flight_tools  # imported only now, because it reads the files written above

    payload = {
        "airports": flight_tools.AIRPORTS,
        "airlines": flight_tools.AIRLINES,
        "flights": flight_tools.FLIGHTS,
        "popular_routes": flight_tools.popular_routes(),
    }
    text = "// Generated by scripts/build_data.py. Do not edit.\nwindow.FLIGHTDESK_DATA = "
    text += json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (ROOT / "preview-data.js").write_text(text, encoding="utf-8")
    print(f"{len(flights)} flights on {len(ROUTES)} routes, "
          f"{len(flight_tools.AIRPORTS)} airports, {len(flight_tools.AIRLINES)} airlines")


if __name__ == "__main__":
    main()
