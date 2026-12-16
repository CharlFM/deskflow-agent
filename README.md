# Deskflow Agent

A fictional customer-support workspace for **Harbour Cycles**, a small bike-rental shop. Paste an enquiry or select an example. The workflow classifies the request, checks a small built-in policy guide, flags risky content, drafts a reply and asks a person to approve or reject it. It does not connect to a real mailbox or send messages.

## Run

Requires Python 3.10+ and no packages:

```bash
python3 app.py
```

Open http://127.0.0.1:8002. Try the cancellation, unsafe bike or booking examples. The fictional policy guide is visible in the sidebar and defined in `workflow.py`; replies still need human review.

## Ollama (optional)

Install and open [Ollama](https://ollama.com/download), then run `ollama pull qwen2.5:3b` once in Terminal. Click **Refresh models** in the app, select a model and enable Ollama. If no models appear, check `ollama list` and ensure Ollama is running. The model summarizes the request; it does not decide policies, approve replies or send messages. Model downloads need internet and several GB of disk space. First inference may take a while.

## Design and limitations

This is a fixed sequence of Python functions, **not** an autonomous multi-agent system or LangGraph. Category and priority matching are simple keywords and can misclassify requests. The policy guide is fictional. Approvals/rejections are recorded locally as a request hash, category and decision in a SQLite file in your system temp directory; no full message is saved to that log. The running process holds requests in memory until restarted. Use fictional messages only; hashes are not anonymization. Binds to localhost and has no authentication.

```bash
python3 -m unittest discover -s tests -v
```
