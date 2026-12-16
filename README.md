# Deskflow Agent

A local workflow assistant for triaging incoming support requests. It runs a visible sequence of small specialist steps: classify the request, apply deterministic priority and safety rules, prepare a response draft, and wait for a human to approve or reject it. Every decision is written to a local SQLite audit log. Nothing is sent to a customer.

## Run

```bash
python app.py
```

Open http://127.0.0.1:8002 and choose a sample or paste a fictional request. The workflow runs without an LLM or network access.

To optionally use a self-hosted model for the summary, install [Ollama](https://ollama.com), run `ollama pull qwen2.5:3b`, start Ollama, then enable **Local model**. The rule checks and approval gate remain deterministic.

## Design and controls

- The workflow graph is ordinary Python functions passing a typed state object.
- Priority, privacy, and escalation checks are deterministic and independently testable.
- The model is optional and used only to summarize; its output cannot approve or send a response.
- Local SQLite records request hash, outcome, and human action; the full request text is not stored.
- Binds to `127.0.0.1`; use fictional examples only.

## Checks

```bash
python -m unittest discover -s tests -v
```

This is a fictional portfolio exercise, not a production support or incident-management system.
