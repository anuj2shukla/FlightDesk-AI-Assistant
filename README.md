# Flightdesk

A flight assistant for Indian domestic travel, built on LLM **tool calling**. Customers ask about flights, airlines or airports, and the assistant looks the answer up with function calls and shows clear flight, airline and airport cards. Past chats are saved so customers can come back to them.

![Flightdesk screenshot](screenshot.png)

> **Sample data.** Flight numbers, times and fares are invented for demonstration. Airline and airport details (baggage allowances, check-in timing, hubs, distances, terminals, transport links) were written from general knowledge and are not verified. Check them against official sources before presenting them as real.

## What it does

- Chat page with a sidebar: new chat, search, recent chats, and a **History** tab
- **History**: every chat is saved in the browser, grouped by Today / Yesterday / Previous 7 days / Older. Search, reopen, delete (with confirm) or clear everything
- **Flight cards** with airline, times (+1 for next day), duration, aircraft, operating days and the fare in ₹
- **Airline cards** (baggage, meals, web check-in, hubs, fleet) and **airport cards** (city, terminals, how to get there, tip)
- 12 airports, 6 airlines, 250 sample flights on 33 routes, searchable by date and airline
- City names and nicknames work ("Bangalore", "Bombay", "Vistara"). "Goa" matches both Dabolim (GOI) and Mopa (GOX)
- No direct flight? The assistant suggests connections through the main hubs
- Export a chat as a text file; mobile friendly (sidebar becomes a drawer)
- **Developer view** at `/developer`: live trace of each model and tool call, plus a split-flap board of the lowest fare per route
- Preview mode: opened without the backend, the pages run a scripted assistant over the same data and say so

## Tools the model can call

| Tool | Arguments | Returns |
|---|---|---|
| `search_flights` | `origin`, `destination`, optional `date`, `airline` | Matching flights, lowest fare, or connection options |
| `get_airline_info` | `airline` | Baggage, meals, check-in, hubs, fleet |
| `get_airport_info` | `airport` | Location, terminals, getting there, tip |

All three live in `flight_tools.py` behind a registry (`TOOL_FUNCTIONS`) and return JSON strings. Errors the model can explain (unknown airport, bad date) come back as a result, not an exception.

## How it works

```
Browser (index.html)  --POST /api/chat-->  Flask (app.py)  -->  OpenAI chat completions
        ^                                       |                      |
        |                                       |   finish_reason = "tool_calls"
        |                                       v                      |
        +---- { reply, trace } <----  flight_tools.run_tool  <---------+
                                      send tool result back, ask again
```

`app.py` runs the loop: call the model, and while it asks for tools, run each one, append the results (matched by `tool_call_id`) and call again. Capped at 5 rounds; unknown tools return an error result. The system prompt includes today's date (IST) so "tomorrow" and weekdays resolve correctly. The customer page builds its cards from the **tool results**, not from the model's wording.

History lives in the browser's `localStorage` (up to 100 chats). The browser sends only the last 20 messages of the open chat to the server.

## Project layout

```
app.py                 Flask server and tool-calling loop
flight_tools.py        data loading, name matching, the three tools
data/airports.json     airport details (edit me)
data/airlines.json     airline details (edit me)
data/flights.json      generated flights
scripts/build_data.py  route table; regenerates flights.json and preview-data.js
preview-data.js        data bundle for preview mode (generated)
preview-engine.js      JS port of the tools + scripted assistant for preview mode
index.html             customer page
developer.html         developer view
tests/                 unit tests
```

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env        # then add your OPENAI_API_KEY
python app.py               # customer page: http://localhost:5000
                            # developer view: http://localhost:5000/developer
```

### Using a local model with Ollama (no API key)

```bash
ollama pull llama3.1          # or: ollama pull qwen3:4b
ollama serve                  # skip if Ollama is already running
```

In `.env`, set:

```
PROVIDER=ollama
MODEL=llama3.1:latest
```

Then run `python app.py` as usual. Use a model that supports tool calling (Llama 3.1, Qwen3). Small local models make more tool-call mistakes than GPT models, and the first reply can be slow while the model loads. Other settings: `OLLAMA_BASE_URL` (default `http://localhost:11434/v1`) and `REQUEST_TIMEOUT` (seconds).

To try the interface without a key, serve the folder (`python -m http.server`) and open `index.html`. Opening the file directly also works.

## Changing the data

Edit `data/airports.json` or `data/airlines.json`, or add routes in the `ROUTES` table in `scripts/build_data.py`, then run:

```bash
python scripts/build_data.py
```

This regenerates `data/flights.json` and `preview-data.js`.

## Tests

```bash
python -m unittest discover -s tests
```

Covers dataset integrity, alias matching, search filters, error results and `run_tool`.

## API

| Route | Purpose |
|---|---|
| `GET /api/health` | Status, model, `popular_routes`, data `counts`, whether an API key is set |
| `POST /api/chat` | Body: `{ "message": "...", "history": [{ "role", "content" }] }`. Returns `{ "reply": "...", "trace": [...] }` |

Trace events are `model_call` (`round`, `messages`, `finish_reason`, `ms`) or `tool_call` (`id`, `name`, `arguments`, `result`, `error`, `ms`).

## Stack

OpenAI function calling, Flask, vanilla HTML/CSS/JS (no build step).

## Ideas for next steps

- Replace the generated sample flights with a real schedule feed
- Add a booking tool with a confirmation step
- Stream replies (server-sent events)
- Sync history across devices with accounts and a database
