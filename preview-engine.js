/* Browser stand-in for the backend, used when a page is opened without app.py.
   It runs the same three tools on the same data (preview-data.js) and writes scripted
   replies in place of the language model. The tool code mirrors flight_tools.py. */
(() => {
'use strict';
const D = window.FLIGHTDESK_DATA;
if (!D) return;

const DAY = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const STOP = new Set(['airport', 'international', 'intl']);
const TOOL_NAMES = ['search_flights', 'get_airline_info', 'get_airport_info'];
const norm = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, ' ').split(' ').filter(w => w && !STOP.has(w)).join(' ');
const inr = n => '₹' + Number(n).toLocaleString('en-IN');
const dur = m => { const h = Math.floor(m / 60), r = m % 60; return h ? (r ? `${h}h ${r}m` : `${h}h`) : `${r}m`; };
const list = (a, word = 'and') => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' ' + word + ' ' + a[a.length - 1];
const fmtDate = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }); };

class ToolError extends Error {}

const airportByCode = new Map(D.airports.map(a => [a.code, a]));
const airlineByCode = new Map(D.airlines.map(a => [a.code, a]));

function aliasTable(records, keysOf) {
  const table = new Map();
  records.forEach(r => keysOf(r).forEach(k => {
    if (!k) return;
    if (!table.has(k)) table.set(k, []);
    if (!table.get(k).includes(r.code)) table.get(k).push(r.code);
  }));
  return table;
}
const airportAliases = aliasTable(D.airports, a => [a.code.toLowerCase(), norm(a.city), norm(a.name), ...(a.aliases || []).map(norm)]);
const airlineAliases = aliasTable(D.airlines, a => [a.code.toLowerCase(), norm(a.name), ...(a.aliases || []).map(norm)]);

function lookup(table, query) {
  const key = norm(query);
  if (table.has(key)) return table.get(key);
  for (const token of (String(query).toLowerCase().match(/[a-z0-9]+/g) || [])) if (table.has(token)) return table.get(token);
  return null;
}
function resolveAirports(query) {
  const codes = lookup(airportAliases, query);
  if (!codes) throw new ToolError(`No airport matching '${query}' in the sample data. Airports covered: ${D.airports.map(a => `${a.city} (${a.code})`).join(', ')}.`);
  return codes.map(c => airportByCode.get(c));
}
function resolveAirline(query) {
  const codes = lookup(airlineAliases, query);
  if (!codes) throw new ToolError(`No airline matching '${query}' in the sample data. Airlines covered: ${D.airlines.map(a => `${a.name} (${a.code})`).join(', ')}.`);
  return airlineByCode.get(codes[0]);
}
const label = list_ => list_.length === 1 ? `${list_[0].city} (${list_[0].code})` : `${list_[0].city} (${list_.map(a => a.code).join(', ')})`;
const routeLabel = (o, d) => { const part = l => l.length === 1 ? l[0].code : l[0].city.slice(0, 3).toUpperCase(); return `${part(o)}-${part(d)}`; };

function parseDate(text) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(text))) throw new ToolError('date must be in YYYY-MM-DD format, for example 2026-12-15.');
  const [y, m, d] = text.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  if (dt.getFullYear() !== y || dt.getMonth() !== m - 1 || dt.getDate() !== d) throw new ToolError(`${text} is not a valid date.`);
  return (dt.getDay() + 6) % 7;
}
const daysText = days => days.length === 7 ? 'Daily' : days.map(d => DAY[d]).join(', ');
const publicFlight = f => ({
  flight_number: f.flight_number, airline_code: f.airline_code, airline: airlineByCode.get(f.airline_code).name,
  origin: f.origin, destination: f.destination, departs: f.departs, arrives: f.arrives,
  arrives_next_day: f.arrives_next_day, duration_min: f.duration_min, aircraft: f.aircraft,
  days: daysText(f.days), fare_inr: f.fare_inr
});

function connections(oc, dc) {
  const totals = [];
  for (const hub of airportByCode.keys()) {
    if (oc.has(hub) || dc.has(hub)) continue;
    const first = D.flights.filter(f => oc.has(f.origin) && f.destination === hub).map(f => f.fare_inr);
    const second = D.flights.filter(f => f.origin === hub && dc.has(f.destination)).map(f => f.fare_inr);
    if (first.length && second.length) totals.push([hub, Math.min(...first) + Math.min(...second)]);
  }
  totals.sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1));
  return totals.slice(0, 3).map(([hub, total]) => ({ via: hub, via_city: airportByCode.get(hub).city, total_lowest_fare_inr: total }));
}

function searchFlights({ origin, destination, date, airline }) {
  if (origin === undefined || destination === undefined) throw new TypeError('search_flights() missing required arguments');
  const origins = resolveAirports(origin), destinations = resolveAirports(destination);
  const oc = new Set(origins.map(a => a.code)), dc = new Set(destinations.map(a => a.code));
  if ([...oc].some(c => dc.has(c))) throw new ToolError('The origin and destination are the same airport.');
  const weekday = date ? parseDate(date) : null;
  const airlineCode = airline ? resolveAirline(airline).code : null;
  const route = D.flights.filter(f => oc.has(f.origin) && dc.has(f.destination));
  const flights = route.filter(f => (airlineCode === null || f.airline_code === airlineCode) && (weekday === null || f.days.includes(weekday)));
  flights.sort((a, b) => a.departs < b.departs ? -1 : a.departs > b.departs ? 1 : a.fare_inr - b.fare_inr);
  const result = {
    origin_label: label(origins), destination_label: label(destinations), route_label: routeLabel(origins, destinations),
    date: date || null, count: flights.length, flights: flights.map(publicFlight)
  };
  if (flights.length) {
    const cheapest = flights.reduce((a, b) => (b.fare_inr < a.fare_inr || (b.fare_inr === a.fare_inr && b.departs < a.departs)) ? b : a);
    result.lowest_fare_inr = cheapest.fare_inr;
    result.cheapest_flight = cheapest.flight_number;
  } else if (!route.length) {
    result.message = 'No direct flights between these airports in the sample schedule.';
    const c = connections(oc, dc);
    if (c.length) result.connection_options = c;
  } else if (airlineCode && !route.some(f => f.airline_code === airlineCode)) {
    result.message = `${airlineByCode.get(airlineCode).name} does not fly this route in the sample schedule.`;
  } else {
    result.message = 'No flights match those filters on that date. Try another date or remove a filter.';
  }
  return result;
}

function getAirlineInfo({ airline }) {
  if (airline === undefined) throw new TypeError('get_airline_info() missing required arguments');
  const a = resolveAirline(airline);
  const pairs = new Set(D.flights.filter(f => f.airline_code === a.code).map(f => f.origin + '>' + f.destination));
  return { airline: {
    code: a.code, name: a.name, type: a.type, hubs: a.hubs.map(c => `${airportByCode.get(c).city} (${c})`), fleet: a.fleet,
    cabin_baggage_kg: a.cabin_baggage_kg, checked_baggage_kg: a.checked_baggage_kg, baggage_note: a.baggage_note,
    meals: a.meals, web_checkin: a.web_checkin, note: a.note, routes_in_sample: pairs.size
  } };
}

function getAirportInfo({ airport }) {
  if (airport === undefined) throw new TypeError('get_airport_info() missing required arguments');
  return { airports: resolveAirports(airport).map(a => {
    const touching = D.flights.filter(f => f.origin === a.code || f.destination === a.code);
    const served = new Set(touching.map(f => f.airline_code));
    const others = new Set(touching.filter(f => f.origin === a.code).map(f => f.destination));
    return {
      code: a.code, name: a.name, city: a.city, state: a.state, location: a.location, terminals: a.terminals,
      getting_there: a.getting_there, tip: a.tip,
      airlines_serving: D.airlines.filter(x => served.has(x.code)).map(x => x.name), destinations_in_sample: others.size
    };
  }) };
}

const TOOLS = { search_flights: searchFlights, get_airline_info: getAirlineInfo, get_airport_info: getAirportInfo };

function runTool(name, args) {
  const fn = TOOLS[name];
  if (!fn) return { text: JSON.stringify({ error: `Unknown tool '${name}'.` }), error: true };
  try {
    return { text: JSON.stringify(fn(args)), error: false };
  } catch (e) {
    if (e instanceof ToolError) return { text: JSON.stringify({ error: e.message }), error: true };
    if (e instanceof TypeError) return { text: JSON.stringify({ error: `Invalid arguments for ${name}: ${e.message}` }), error: true };
    throw e;
  }
}

/* ---------- Scripted assistant ---------- */
const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const byLength = table => [...table.entries()].sort((a, b) => b[0].length - a[0].length);
const AIRPORT_KEYS = byLength(airportAliases).filter(([k]) => k.length >= 3);
const AIRLINE_KEYS = byLength(airlineAliases).filter(([k]) => k.length > 3);

function findMentions(text, keys) {
  const found = [];
  let work = text;
  keys.forEach(([key, codes]) => {
    const re = new RegExp(`(?<= )${escapeRe(key)}(?= )`, 'g');
    let m;
    while ((m = re.exec(work)) !== null) {
      found.push({ pos: m.index, key, codes });
      work = work.slice(0, m.index) + ' '.repeat(key.length) + work.slice(m.index + key.length);
    }
  });
  return found.sort((a, b) => a.pos - b.pos);
}

function airportArg(m) {
  if (m.codes.length > 1) return airportByCode.get(m.codes[0]).city;
  const a = airportByCode.get(m.codes[0]);
  return airportAliases.get(norm(a.city)).length === 1 ? a.city : a.code;
}

function pickDate(lower) {
  const iso = lower.match(/\b(\d{4}-\d{2}-\d{2})\b/);
  if (iso) return iso[1];
  const today = new Date(); today.setHours(12, 0, 0, 0);
  const fmt = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const plus = n => { const d = new Date(today); d.setDate(d.getDate() + n); return fmt(d); };
  if (/day after tomorrow/.test(lower)) return plus(2);
  if (/\btomorrow\b/.test(lower)) return plus(1);
  if (/\b(today|tonight)\b/.test(lower)) return plus(0);
  const names = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
  for (let i = 0; i < 7; i++) {
    if (new RegExp(`\\b${names[i]}\\b`).test(lower)) return plus((i - ((today.getDay() + 6) % 7) + 7) % 7);
  }
  return null;
}

function replySearch(r) {
  const when = r.date ? ` on ${fmtDate(r.date)}` : '';
  if (!r.flights.length) {
    if (r.connection_options) {
      const via = r.connection_options.map(c => c.via_city);
      return `I couldn't find a direct flight from ${r.origin_label} to ${r.destination_label}. You could connect via ${list(via, 'or')}, from about ${inr(r.connection_options[0].total_lowest_fare_inr)} in total.`;
    }
    return r.message;
  }
  const f = r.flights;
  const cheap = f.find(x => x.flight_number === r.cheapest_flight);
  const quick = f.reduce((a, b) => b.duration_min < a.duration_min ? b : a);
  let t = `There ${f.length === 1 ? 'is 1 direct flight' : `are ${f.length} direct flights`} from ${r.origin_label} to ${r.destination_label}${when}. `;
  t += `The cheapest is ${cheap.airline} ${cheap.flight_number} at ${inr(cheap.fare_inr)}, leaving at ${cheap.departs}.`;
  if (f.length > 1 && quick.flight_number !== cheap.flight_number) t += ` The quickest is ${quick.airline} ${quick.flight_number}, at ${dur(quick.duration_min)}.`;
  return t;
}
function replyAirlines(results) {
  if (results.length === 1) {
    const a = results[0].airline;
    return `${a.name} is a ${a.type.toLowerCase()}. Domestic economy fares usually include ${a.cabin_baggage_kg} kg of cabin baggage and ${a.checked_baggage_kg} kg checked. ${a.meals}`;
  }
  return results.map(r => `${r.airline.name}: ${r.airline.cabin_baggage_kg} kg cabin, ${r.airline.checked_baggage_kg} kg checked.`).join(' ') + ' These are typical domestic economy allowances, so confirm with the airline.';
}
function replyAirports(r) {
  if (r.airports.length === 1) {
    const a = r.airports[0];
    return `${a.name} (${a.code}) is in ${a.location} ${a.getting_there}`;
  }
  return `${r.airports[0].city} has two airports. ` + r.airports.map(a => `${a.name} (${a.code}) is in ${a.location}`).join(' ');
}

const HELP = 'I can help with flights between Indian cities, airline details such as baggage and meals, and airport guides. Try “Flights from Delhi to Mumbai tomorrow”.';
const rand = () => Math.random().toString(36).slice(2, 12);
const between = (a, b) => Math.round(a + Math.random() * (b - a));

function chat(message, contextLen = 0) {
  const lower = message.toLowerCase();
  const text = ' ' + lower.replace(/[^a-z0-9]+/g, ' ') + ' ';
  const airports = findMentions(text, AIRPORT_KEYS);
  const airlines = findMentions(text, AIRLINE_KEYS);
  const roleOf = m => {
    const before = text.slice(0, m.pos).trim();
    if (/(^| )from$/.test(before)) return 'from';
    if (/(^| )(to|into)$/.test(before)) return 'to';
    return null;
  };
  const wantsAirline = /baggage|luggage|cabin|check in|checkin|meal|food|hub|about|polic|allowance|compare|tell me/.test(text);
  const wantsAirport = /terminal|transfer|get to|getting to|reach|metro|train|bus|taxi| cab |how far|transport|parking|facilit|airport guide|about/.test(text);
  const wantsFlights = /flight|fly|flying|fare|ticket|price|cost|cheap|fast|quick|book|schedule|timing| from /.test(text);

  const calls = [];
  let reply = null;
  const addCall = (name, args) => calls.push({ name, args });

  if (airlines.length && (wantsAirline || !airports.length) && !(airports.length >= 2 && wantsFlights)) {
    const seen = new Set();
    airlines.forEach(m => { if (!seen.has(m.codes[0]) && seen.size < 3) { seen.add(m.codes[0]); addCall('get_airline_info', { airline: airlineByCode.get(m.codes[0]).name }); } });
  } else if (airports.length >= 2) {
    const origin = airports.find(m => roleOf(m) === 'from') || airports[0];
    const dest = airports.find(m => roleOf(m) === 'to' && m !== origin) || airports.find(m => m !== origin);
    const args = { origin: airportArg(origin), destination: airportArg(dest) };
    const date = pickDate(lower);
    if (date) args.date = date;
    if (airlines.length === 1) args.airline = airlineByCode.get(airlines[0].codes[0]).name;
    addCall('search_flights', args);
  } else if (airports.length === 1 && wantsAirport) {
    addCall('get_airport_info', { airport: airportArg(airports[0]) });
  } else if (airports.length === 1 && wantsFlights) {
    const known = airports[0];
    const knownIsOrigin = roleOf(known) === 'from';
    // A place the customer named that is not in the data ("Delhi to Atlantis"): let the tool report it.
    const named = text.match(new RegExp(` (?:${knownIsOrigin ? 'to|into' : 'from'}) ([a-z]+) `));
    const SKIP = new Set(['fly', 'the', 'a', 'an', 'my', 'go', 'book', 'get', 'see', 'know', 'check', 'find', 'travel', 'visit', 'reach', 'me', 'us', 'it', 'there', 'here']);
    if (named && !SKIP.has(named[1]) && !lookup(airportAliases, named[1])) {
      addCall('search_flights', knownIsOrigin
        ? { origin: airportArg(known), destination: named[1] }
        : { origin: named[1], destination: airportArg(known) });
    } else {
      reply = knownIsOrigin
        ? `Where would you like to fly to from ${airportByCode.get(known.codes[0]).city}?`
        : 'Which city would you like to fly from?';
    }
  } else {
    reply = HELP;
  }

  const base = contextLen + 2;
  const trace = [{ type: 'model_call', round: 1, messages: base, finish_reason: calls.length ? 'tool_calls' : 'stop', ms: between(420, 820), tools: TOOL_NAMES }];
  if (calls.length) {
    const results = calls.map(c => {
      const out = runTool(c.name, c.args);
      trace.push({ type: 'tool_call', id: 'call_' + rand(), name: c.name, arguments: c.args, result: out.text, error: out.error, ms: +(0.2 + Math.random() * 1.2).toFixed(1) });
      return { call: c, out, data: JSON.parse(out.text) };
    });
    trace.push({ type: 'model_call', round: 2, messages: base + 1 + calls.length, finish_reason: 'stop', ms: between(380, 760), tools: TOOL_NAMES });
    const failed = results.find(r => r.out.error);
    if (failed) reply = `${failed.data.error} Try another city or airline.`;
    else if (results[0].call.name === 'search_flights') reply = replySearch(results[0].data);
    else if (results[0].call.name === 'get_airline_info') reply = replyAirlines(results.map(r => r.data));
    else reply = replyAirports(results[0].data);
  }
  return { reply, trace, simulated: true };
}

window.FlightdeskPreview = { chat, runTool, routes: () => D.popular_routes.slice(), toolNames: TOOL_NAMES };
})();
