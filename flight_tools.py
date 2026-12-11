"""Indian flight data and the tools the language model can call.

Everything runs on the sample dataset in data/, with no network access:
  airports.json   hand-written airport facts
  airlines.json   hand-written airline facts
  flights.json    generated sample schedule (python scripts/build_data.py)

Each tool returns a plain dict. run_tool() turns it into the JSON string that
goes back to the model as the tool result.
"""
import json
import re
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_STOP_WORDS = {"airport", "international", "intl"}


class ToolError(Exception):
    """A problem the model can explain to the customer, such as an unknown city or a bad date."""


def _load(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


AIRPORTS = _load("airports.json")
AIRLINES = _load("airlines.json")
FLIGHTS = _load("flights.json")
AIRPORT_BY_CODE = {a["code"]: a for a in AIRPORTS}
AIRLINE_BY_CODE = {a["code"]: a for a in AIRLINES}


def _norm(text):
    words = re.sub(r"[^a-z0-9]+", " ", str(text).lower()).split()
    return " ".join(w for w in words if w not in _STOP_WORDS)


def _alias_table(records, keys_of):
    table = {}
    for record in records:
        for key in keys_of(record):
            if key and record["code"] not in table.setdefault(key, []):
                table[key].append(record["code"])
    return table


_AIRPORT_ALIASES = _alias_table(
    AIRPORTS,
    lambda a: [a["code"].lower(), _norm(a["city"]), _norm(a["name"])] + [_norm(x) for x in a.get("aliases", [])],
)
_AIRLINE_ALIASES = _alias_table(
    AIRLINES,
    lambda a: [a["code"].lower(), _norm(a["name"])] + [_norm(x) for x in a.get("aliases", [])],
)


def _lookup(table, query):
    key = _norm(query)
    if key in table:
        return table[key]
    for token in re.findall(r"[a-z0-9]+", str(query).lower()):
        if token in table:
            return table[token]
    return None


def resolve_airports(query):
    """Airports matching a city name, airport name or IATA code. A city can have more than one (Goa)."""
    codes = _lookup(_AIRPORT_ALIASES, query)
    if not codes:
        covered = ", ".join(f"{a['city']} ({a['code']})" for a in AIRPORTS)
        raise ToolError(f"No airport matching '{query}' in the sample data. Airports covered: {covered}.")
    return [AIRPORT_BY_CODE[c] for c in codes]


def resolve_airline(query):
    codes = _lookup(_AIRLINE_ALIASES, query)
    if not codes:
        covered = ", ".join(f"{a['name']} ({a['code']})" for a in AIRLINES)
        raise ToolError(f"No airline matching '{query}' in the sample data. Airlines covered: {covered}.")
    return AIRLINE_BY_CODE[codes[0]]


def _label(airports):
    if len(airports) == 1:
        return f"{airports[0]['city']} ({airports[0]['code']})"
    return f"{airports[0]['city']} ({', '.join(a['code'] for a in airports)})"


def _route_label(origins, destinations):
    def part(airports):
        return airports[0]["code"] if len(airports) == 1 else airports[0]["city"][:3].upper()
    return f"{part(origins)}-{part(destinations)}"


def _parse_date(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(text)):
        raise ToolError("date must be in YYYY-MM-DD format, for example 2026-12-15.")
    year, month, day = (int(p) for p in text.split("-"))
    try:
        return datetime(year, month, day).weekday()
    except ValueError:
        raise ToolError(f"{text} is not a valid date.")


def _days_text(days):
    return "Daily" if len(days) == 7 else ", ".join(DAY_NAMES[d] for d in days)


def _public_flight(f):
    return {
        "flight_number": f["flight_number"],
        "airline_code": f["airline_code"],
        "airline": AIRLINE_BY_CODE[f["airline_code"]]["name"],
        "origin": f["origin"],
        "destination": f["destination"],
        "departs": f["departs"],
        "arrives": f["arrives"],
        "arrives_next_day": f["arrives_next_day"],
        "duration_min": f["duration_min"],
        "aircraft": f["aircraft"],
        "days": _days_text(f["days"]),
        "fare_inr": f["fare_inr"],
    }


def _connections(origin_codes, destination_codes):
    totals = {}
    for hub in AIRPORT_BY_CODE:
        if hub in origin_codes or hub in destination_codes:
            continue
        first = [f["fare_inr"] for f in FLIGHTS if f["origin"] in origin_codes and f["destination"] == hub]
        second = [f["fare_inr"] for f in FLIGHTS if f["origin"] == hub and f["destination"] in destination_codes]
        if first and second:
            totals[hub] = min(first) + min(second)
    ranked = sorted(totals.items(), key=lambda item: (item[1], item[0]))[:3]
    return [
        {"via": hub, "via_city": AIRPORT_BY_CODE[hub]["city"], "total_lowest_fare_inr": total}
        for hub, total in ranked
    ]


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
def search_flights(origin, destination, date=None, airline=None):
    origins = resolve_airports(origin)
    destinations = resolve_airports(destination)
    origin_codes = {a["code"] for a in origins}
    destination_codes = {a["code"] for a in destinations}
    if origin_codes & destination_codes:
        raise ToolError("The origin and destination are the same airport.")
    weekday = _parse_date(date) if date else None
    airline_code = resolve_airline(airline)["code"] if airline else None

    route = [f for f in FLIGHTS if f["origin"] in origin_codes and f["destination"] in destination_codes]
    flights = [
        f for f in route
        if (airline_code is None or f["airline_code"] == airline_code)
        and (weekday is None or weekday in f["days"])
    ]
    flights.sort(key=lambda f: (f["departs"], f["fare_inr"]))

    result = {
        "origin_label": _label(origins),
        "destination_label": _label(destinations),
        "route_label": _route_label(origins, destinations),
        "date": date or None,
        "count": len(flights),
        "flights": [_public_flight(f) for f in flights],
    }
    if flights:
        cheapest = min(flights, key=lambda f: (f["fare_inr"], f["departs"]))
        result["lowest_fare_inr"] = cheapest["fare_inr"]
        result["cheapest_flight"] = cheapest["flight_number"]
    elif not route:
        result["message"] = "No direct flights between these airports in the sample schedule."
        connections = _connections(origin_codes, destination_codes)
        if connections:
            result["connection_options"] = connections
    elif airline_code and not any(f["airline_code"] == airline_code for f in route):
        result["message"] = f"{AIRLINE_BY_CODE[airline_code]['name']} does not fly this route in the sample schedule."
    else:
        result["message"] = "No flights match those filters on that date. Try another date or remove a filter."
    return result


def get_airline_info(airline):
    record = resolve_airline(airline)
    pairs = {(f["origin"], f["destination"]) for f in FLIGHTS if f["airline_code"] == record["code"]}
    return {
        "airline": {
            "code": record["code"],
            "name": record["name"],
            "type": record["type"],
            "hubs": [f"{AIRPORT_BY_CODE[c]['city']} ({c})" for c in record["hubs"]],
            "fleet": record["fleet"],
            "cabin_baggage_kg": record["cabin_baggage_kg"],
            "checked_baggage_kg": record["checked_baggage_kg"],
            "baggage_note": record["baggage_note"],
            "meals": record["meals"],
            "web_checkin": record["web_checkin"],
            "note": record["note"],
            "routes_in_sample": len(pairs),
        }
    }


def get_airport_info(airport):
    entries = []
    for a in resolve_airports(airport):
        touching = [f for f in FLIGHTS if f["origin"] == a["code"] or f["destination"] == a["code"]]
        served = {f["airline_code"] for f in touching}
        others = {f["destination"] for f in touching if f["origin"] == a["code"]}
        entries.append({
            "code": a["code"],
            "name": a["name"],
            "city": a["city"],
            "state": a["state"],
            "location": a["location"],
            "terminals": a["terminals"],
            "getting_there": a["getting_there"],
            "tip": a["tip"],
            "airlines_serving": [x["name"] for x in AIRLINES if x["code"] in served],
            "destinations_in_sample": len(others),
        })
    return {"airports": entries}


TOOL_FUNCTIONS = {
    "search_flights": search_flights,
    "get_airline_info": get_airline_info,
    "get_airport_info": get_airport_info,
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_flights",
            "description": (
                "Search the sample schedule for direct flights between two Indian airports or cities. "
                "Returns each flight's number, airline, departure and arrival times, duration, days of "
                "operation and one-way economy fare in Indian rupees (INR). Use it whenever the customer "
                "asks about flights, fares, prices, timings, or the cheapest or quickest option between two places."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "origin": {"type": "string", "description": "Departure city, airport name or 3-letter code, for example Delhi, Bengaluru or BOM."},
                    "destination": {"type": "string", "description": "Arrival city, airport name or 3-letter code."},
                    "date": {"type": "string", "description": "Travel date as YYYY-MM-DD. Leave out to see every day of the week."},
                    "airline": {"type": "string", "description": "Only show this airline, for example IndiGo or Air India. Leave out for all airlines."},
                },
                "required": ["origin", "destination"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_airline_info",
            "description": (
                "Get facts about one Indian airline: type, main bases, fleet, baggage allowance, meals, "
                "web check-in timing and how many routes it flies in the sample data. Use it for questions "
                "about an airline's policies or what it is like to fly with it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "airline": {"type": "string", "description": "Airline name or 2-character code, for example IndiGo, Air India or QP."},
                },
                "required": ["airline"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_airport_info",
            "description": (
                "Get facts about an Indian airport: where it is, its terminals, how to get there and which "
                "airlines serve it. A city with two airports, such as Goa, returns both. Use it for questions "
                "about airports, terminals or transfers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "airport": {"type": "string", "description": "City, airport name or 3-letter code, for example Mumbai, Kempegowda or DEL."},
                },
                "required": ["airport"],
                "additionalProperties": False,
            },
        },
    },
]
TOOL_NAMES = [t["function"]["name"] for t in TOOLS]


def run_tool(name, arguments):
    """Run one tool. Returns (json_text, is_error)."""
    function = TOOL_FUNCTIONS.get(name)
    if function is None:
        return json.dumps({"error": f"Unknown tool '{name}'."}), True
    try:
        return json.dumps(function(**arguments), ensure_ascii=False), False
    except ToolError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False), True
    except TypeError as exc:
        return json.dumps({"error": f"Invalid arguments for {name}: {exc}"}), True


# ---------------------------------------------------------------------------
# Helpers for the web layer
# ---------------------------------------------------------------------------
_POPULAR = [("DEL", "BOM"), ("BLR", "HYD"), ("DEL", "BLR"), ("BOM", "GOI"), ("MAA", "COK"), ("DEL", "CCU")]


def popular_routes():
    return [
        {
            "from": AIRPORT_BY_CODE[a]["city"],
            "to": AIRPORT_BY_CODE[b]["city"],
            "from_code": a,
            "to_code": b,
        }
        for a, b in _POPULAR
    ]


def counts():
    return {"airports": len(AIRPORTS), "airlines": len(AIRLINES), "flights": len(FLIGHTS)}
