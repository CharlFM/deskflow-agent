"""A tiny, explicit workflow graph for support-request triage."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


@dataclass
class WorkflowState:
    request: str
    category: str = "general"
    priority: str = "normal"
    flags: list[str] = field(default_factory=list)
    summary: str = ""
    draft: str = ""
    steps: list[dict[str, str]] = field(default_factory=list)


def _record(state: WorkflowState, name: str, result: str) -> None:
    state.steps.append({"step": name, "result": result})


def classify(state: WorkflowState) -> WorkflowState:
    text = state.request.lower()
    categories = {
        "billing": ("invoice", "charged", "payment", "refund", "billing"),
        "account": ("login", "log in", "password", "account", "sign in"),
        "technical": ("error", "broken", "crash", "bug", "not working"),
    }
    state.category = next((name for name, words in categories.items() if any(word in text for word in words)), "general")
    _record(state, "classify", state.category)
    return state


def apply_rules(state: WorkflowState) -> WorkflowState:
    text = state.request.lower()
    urgent = ("urgent", "outage", "down", "cannot access", "can't access")
    sensitive = ("password is", "credit card", "social security", "ssn", "api key")
    state.priority = "high" if any(word in text for word in urgent) else "normal"
    if any(word in text for word in sensitive):
        state.flags.append("possible_sensitive_information")
    if "legal" in text or "lawyer" in text:
        state.flags.append("human_review_required")
    _record(state, "deterministic_rules", f"priority={state.priority}; flags={','.join(state.flags) or 'none'}")
    return state


def summarize(state: WorkflowState, use_ollama: bool = False, model: str = "qwen2.5:3b") -> WorkflowState:
    if use_ollama:
        payload = json.dumps({
            "model": model,
            "stream": False,
            "prompt": "Summarize this customer request in one neutral sentence. Do not invent details:\n" + state.request[:4000],
        }).encode()
        request = Request("http://127.0.0.1:11434/api/generate", data=payload, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=60) as response:
            state.summary = json.loads(response.read())["response"].strip()[:500]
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
        next_step = "We have received your request and will follow up with the appropriate team."
    state.draft = (
        f"Hello,\n\nThank you for contacting us about your {state.category} request. "
        f"{next_step}\n\nKind regards,\nSupport"
    )
    _record(state, "draft_reply", "draft prepared; awaiting human approval")
    return state


def run_workflow(text: str, use_ollama: bool = False, model: str = "qwen2.5:3b") -> WorkflowState:
    if not text.strip():
        raise ValueError("Request text must not be empty.")
    state = WorkflowState(request=text[:4000])
    classify(state)
    apply_rules(state)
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
