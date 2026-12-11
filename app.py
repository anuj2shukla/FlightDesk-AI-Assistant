"""Flightdesk backend.

Serves the web pages and exposes the OpenAI tool-calling loop as JSON, including a
trace of every model call and tool call so the developer view can display them.
The flight, airline and airport tools live in flight_tools.py.

Run:  python app.py   then open http://localhost:5000
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from openai import OpenAI

import flight_tools

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
# PROVIDER=openai (default) uses the OpenAI API. PROVIDER=ollama uses a local Ollama server
# through its OpenAI-compatible endpoint, so no API key is needed.
PROVIDER = os.getenv("PROVIDER", "openai").strip().lower()
if PROVIDER not in ("openai", "ollama"):
    raise SystemExit(f"PROVIDER must be 'openai' or 'ollama', not '{PROVIDER}'.")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
MODEL = os.getenv("MODEL") or ("llama3.1:latest" if PROVIDER == "ollama" else "gpt-4o-mini")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "180" if PROVIDER == "ollama" else "60"))
MAX_ROUNDS = 5          # stop runaway tool loops
MAX_HISTORY = 20        # past messages sent to the model
MAX_MESSAGE_CHARS = 1000
IST = timezone(timedelta(hours=5, minutes=30))

SYSTEM_MESSAGE = """You are the fare and travel assistant for Flightdesk, a demo service covering domestic flights between major Indian airports.

Today is {today} ({iso}) in India. Use it to turn words like "tomorrow" or "next Friday" into YYYY-MM-DD dates for the tools.

How to answer:
- Use the tools for every fact about flights, fares, airlines and airports. Never state schedules, fares, baggage rules or airport details from memory.
- Fares are one-way economy fares in Indian rupees. Write them like ₹4,899.
- The customer sees cards with the full details of every flight, airline or airport you look up, so do not list them all again. Summarise instead: how many flights there are, the cheapest or quickest option, and anything the customer asked about specifically. Keep answers to three sentences or fewer unless the customer asks for more.
- If a tool returns an error or no results, say so plainly and suggest what you can search instead, such as another date, another airline or a connection through a hub.
- All data comes from a sample dataset, not live airline systems, and the page already says so. Do not repeat that in every answer. You cannot book tickets or check live availability or flight status; say so if asked.
- Stay on topic. If asked about something else, say you can help with flights, airlines and airports in India."""

app = Flask(__name__)
_client = None


def get_client() -> OpenAI:
    """Create the client on first use so /api/health works without a key."""
    global _client
    if _client is None:
        if PROVIDER == "ollama":
            _client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama", timeout=REQUEST_TIMEOUT)
        else:
            _client = OpenAI(timeout=REQUEST_TIMEOUT)
    return _client


THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean_reply(text):
    """Drop reasoning blocks that some local models (e.g. Qwen3) put in the reply."""
    text = THINK_RE.sub("", text or "")
    if "</think>" in text:  # an unmatched closing tag
        text = text.split("</think>", 1)[1]
    return text.strip()


def system_message() -> str:
    now = datetime.now(IST)
    return SYSTEM_MESSAGE.format(today=now.strftime("%A, %d %B %Y"), iso=now.strftime("%Y-%m-%d"))


def run_tool_calls(message, trace):
    """Run every tool the model asked for and return the tool messages."""
    results = []
    for call in message.tool_calls:
        started = time.perf_counter()
        arguments = {}
        try:
            arguments = json.loads(call.function.arguments or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("the arguments must be a JSON object")
            result, error = flight_tools.run_tool(call.function.name, arguments)
        except Exception as exc:  # bad JSON arguments, or the tool itself failed
            result = json.dumps({"error": f"Could not run the tool: {exc}"})
            error = True

        trace.append({
            "type": "tool_call",
            "id": call.id,
            "name": call.function.name,
            "arguments": arguments if isinstance(arguments, dict) else {},
            "result": result,
            "error": error,
            "ms": round((time.perf_counter() - started) * 1000, 2),
        })
        # Every tool call needs a matching result, even when it failed.
        results.append({"role": "tool", "content": result, "tool_call_id": call.id})
    return results


def run_chat(user_message, history):
    """The tool-calling loop. Returns (reply_text, trace)."""
    clean = [
        {"role": h["role"], "content": h["content"]}
        for h in history
        if isinstance(h, dict)
        and h.get("role") in ("user", "assistant")
        and isinstance(h.get("content"), str)
    ][-MAX_HISTORY:]

    messages = (
        [{"role": "system", "content": system_message()}]
        + clean
        + [{"role": "user", "content": user_message}]
    )
    trace = []

    for round_number in range(1, MAX_ROUNDS + 1):
        started = time.perf_counter()
        response = get_client().chat.completions.create(
            model=MODEL, messages=messages, tools=flight_tools.TOOLS
        )
        choice = response.choices[0]
        trace.append({
            "type": "model_call",
            "round": round_number,
            "messages": len(messages),
            "finish_reason": choice.finish_reason,
            "tools": flight_tools.TOOL_NAMES,
            "ms": round((time.perf_counter() - started) * 1000),
        })

        # Some local models answer with finish_reason "stop" even when they asked for tools,
        # so look at the message itself.
        if not choice.message.tool_calls:
            return clean_reply(choice.message.content), trace

        messages.append(choice.message.model_dump(exclude_none=True))
        messages.extend(run_tool_calls(choice.message, trace))

    return "Sorry, I couldn't finish that request. Please try again.", trace


@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/developer")
def developer_view():
    """The tool-call trace view, for showing how the assistant works."""
    return send_from_directory(BASE_DIR, "developer.html")


@app.get("/preview-data.js")
def preview_data():
    return send_from_directory(BASE_DIR, "preview-data.js")


@app.get("/preview-engine.js")
def preview_engine():
    return send_from_directory(BASE_DIR, "preview-engine.js")


@app.get("/api/health")
def health():
    return jsonify(
        status="ok",
        model=MODEL,
        popular_routes=flight_tools.popular_routes(),
        counts=flight_tools.counts(),
        provider=PROVIDER,
        api_key_set=bool(os.getenv("OPENAI_API_KEY")) or PROVIDER == "ollama",
    )


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    history = data.get("history")
    if not isinstance(history, list):
        history = []

    if not message:
        return jsonify(error="The message is empty."), 400
    if len(message) > MAX_MESSAGE_CHARS:
        return jsonify(error=f"The message is longer than {MAX_MESSAGE_CHARS} characters."), 400
    if PROVIDER == "openai" and not os.getenv("OPENAI_API_KEY"):
        return jsonify(error="OPENAI_API_KEY is not set. Add it to .env and restart app.py."), 500

    try:
        reply, trace = run_chat(message, history)
    except Exception as exc:
        app.logger.exception("Model request failed")
        if PROVIDER == "ollama" and type(exc).__name__ in ("APIConnectionError", "APITimeoutError"):
            return jsonify(error="Could not reach Ollama. Check that it is running (ollama serve) and the model is pulled."), 502
        return jsonify(error=f"The model request failed ({type(exc).__name__})."), 502

    return jsonify(reply=reply, trace=trace)


if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", "5000")))
