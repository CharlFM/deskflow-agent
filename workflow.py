"""A tiny, explicit workflow graph for support-request triage."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

POLICIES = {
    "booking": ("Bookings", "A booking can be changed up to 24 hours before pickup, subject to availability. Staff must confirm changes."),
    "billing": ("Payments and cancellations", "Cancellations at least 24 hours before pickup are eligible for a refund. Staff verify payment and timing before confirming."),
    "repair": ("Faulty bikes", "Stop riding a bike that feels unsafe. Contact the shop so staff can arrange an inspection or replacement, subject to availability."),
    "account": ("Account access", "Never share a password or verification code. Staff can guide customers through the account recovery process."),
    "general": ("General enquiries", "A team member should review enquiries that do not match a published policy."),
}


@dataclass
class WorkflowState:
    request: str
    category: str = "general"
    priority: str = "normal"
    flags: list[str] = field(default_factory=list)
    policy_title: str = ""
    policy: str = ""
    summary: str = ""
    draft: str = ""
    steps: list[dict[str, str]] = field(default_factory=list)


def _record(state: WorkflowState, name: str, result: str) -> None:
    state.steps.append({"step": name, "result": result})


def classify(state: WorkflowState) -> WorkflowState:
    text = state.request.lower()
    categories = {
        "billing": ("invoice", "charged", "payment", "refund", "billing", "cancel"),
        "repair": ("brake", "puncture", "broken", "repair", "unsafe", "flat tyre"),
        "booking": ("booking", "booked", "reservation", "pickup", "reschedule"),
        "account": ("login", "log in", "password", "account", "sign in"),
    }
    state.category = next((name for name, words in categories.items() if any(word in text for word in words)), "general")
    _record(state, "classify", state.category)
    return state


def apply_rules(state: WorkflowState) -> WorkflowState:
    text = state.request.lower()
    urgent = ("urgent", "unsafe", "brake", "accident", "outage", "cannot access", "can't access")
    sensitive = ("password is", "credit card", "social security", "ssn", "api key")
    state.priority = "high" if any(word in text for word in urgent) or re.search(r"\bdown\b", text) else "normal"
    if any(word in text for word in sensitive):
        state.flags.append("possible_sensitive_information")
    if "legal" in text or "lawyer" in text:
        state.flags.append("human_review_required")
    _record(state, "deterministic_rules", f"priority={state.priority}; flags={','.join(state.flags) or 'none'}")
    return state


def find_policy(state: WorkflowState) -> WorkflowState:
    state.policy_title, state.policy = POLICIES[state.category]
    _record(state, "policy_lookup", f"{state.policy_title}: {state.policy}")
    return state


def available_models() -> list[str]:
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
            data = json.loads(response.read())
        return [model["name"] for model in data.get("models", []) if model.get("name")]
    except (URLError, TimeoutError, ValueError, KeyError) as exc:
        raise RuntimeError("Cannot reach Ollama. Open the Ollama app (or run 'ollama serve'), then refresh models.") from exc


def summarize(state: WorkflowState, use_ollama: bool = False, model: str = "qwen2.5:3b") -> WorkflowState:
    if use_ollama:
        payload = json.dumps({
            "model": model,
            "stream": False,
            "prompt": "Summarize this customer request in one neutral sentence. Do not invent details:\n" + state.request[:4000],
        }).encode()
        request = Request("http://127.0.0.1:11434/api/generate", data=payload, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=300) as response:
                state.summary = json.loads(response.read())["response"].strip()[:500]
            if not state.summary:
                raise RuntimeError("Ollama returned an empty summary. Try another installed model.")
        except HTTPError as exc:
            try:
                message = json.loads(exc.read()).get("error", str(exc))
            except (ValueError, UnicodeDecodeError):
                message = str(exc)
            raise RuntimeError(f"Ollama: {message}. Check the selected model with 'ollama list'.") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError("Ollama could not respond. Open Ollama and check the selected model.") from exc
    else:
        state.summary = re.sub(r"\s+", " ", state.request).strip()[:240]
    _record(state, "summarize", state.summary)
    return state


def draft_reply(state: WorkflowState) -> WorkflowState:
    if "possible_sensitive_information" in state.flags:
        next_step = "Please remove passwords or payment details from your message. Our support team will review it securely."
    elif "human_review_required" in state.flags:
        next_step = "A specialist will review your request and follow up with you."
    else:
        next_step = state.policy
    state.draft = (
        f"Hello,\n\nThank you for contacting us about your {state.category} request. "
        f"{next_step}\n\nKind regards,\nHarbour Cycles team"
    )
    _record(state, "draft_reply", "draft prepared; awaiting human approval")
    return state


def run_workflow(text: str, use_ollama: bool = False, model: str = "qwen2.5:3b") -> WorkflowState:
    if not text.strip():
        raise ValueError("Request text must not be empty.")
    state = WorkflowState(request=text[:4000])
    classify(state)
    apply_rules(state)
    find_policy(state)
    summarize(state, use_ollama, model)
    draft_reply(state)
    return state


def record_decision(database: Path, state: WorkflowState, decision: str) -> None:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected.")
    database.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(state.request.encode()).hexdigest()
    with sqlite3.connect(database) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, request_hash TEXT NOT NULL,
                category TEXT NOT NULL, priority TEXT NOT NULL, decision TEXT NOT NULL
            )"""
        )
        connection.execute(
            "INSERT INTO decisions(created_at, request_hash, category, priority, decision) VALUES (?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), digest, state.category, state.priority, decision),
        )


def state_as_dict(state: WorkflowState) -> dict:
    return asdict(state)
