"""One small interface, several language models. The rest of the code only calls `generate()`.

Providers:
  - ollama: a local open-weights model on this machine (default: no data leaves the server)
  - claude: Claude via the Anthropic API (needs ANTHROPIC_API_KEY and API credit)
  - groq: open-weights models hosted by Groq (free tier, needs GROQ_API_KEY): answers in seconds.
    Used for the live demo; the documents are fictional, so sending them to a cloud model is acceptable.

Switch with `llm.provider` in config.yaml, or for one run with the LLM_PROVIDER environment variable. This is the "self-hosted path": the same pipeline
runs with a cloud model or a model on the company's own servers.
"""

import os
import time
from dataclasses import dataclass


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None


def describe(config: dict) -> str:
    """Which models answer and check, e.g. 'groq: qwen/qwen3.8-27b, checker openai/gpt-oss-120b'."""
    llm = config["llm"]
    provider = os.getenv("LLM_PROVIDER") or llm["provider"]
    if provider == "claude":
        return f"claude: {llm['claude_model']}"
    main, checker = llm[f"{provider}_model"], llm.get(f"{provider}_checker_model")
    return f"{provider}: {main}" + (f", checker {checker}" if checker else "")


def generate(system: str, user: str, config: dict, max_tokens: int = 700, role: str = "main",
             json_mode: bool = False) -> LLMResult:
    """role="checker" uses the larger local model set in llm.ollama_checker_model (Stage 8).
    json_mode=True forces valid JSON output (Ollama); the Claude provider follows the prompt instead."""
    provider = os.getenv("LLM_PROVIDER") or config["llm"]["provider"]
    if provider == "groq":
        model = config["llm"]["groq_checker_model" if role == "checker" else "groq_model"]
        return _groq(system, user, model, max_tokens, json_mode)
    if provider == "ollama":
        model = config["llm"]["ollama_model"]
        if role == "checker":
            model = config["llm"].get("ollama_checker_model", model)
        return _ollama(system, user, model, max_tokens, json_mode)
    if provider == "claude":
        return _claude(system, user, config["llm"]["claude_model"], max_tokens)
    raise ValueError(f"Unknown LLM provider: {provider}")


def _ollama(system: str, user: str, model: str, max_tokens: int, json_mode: bool = False) -> LLMResult:
    import ollama

    client = ollama.Client(host=os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    t0 = time.perf_counter()
    r = client.chat(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        options={"temperature": 0, "num_predict": max_tokens, "num_ctx": 8192},
        format="json" if json_mode else None,
        keep_alive="1h",  # keep the model in memory between questions (Ollama's default unloads it after 5 min)
    )
    return LLMResult(r.message.content.strip(), "ollama", model, int((time.perf_counter() - t0) * 1000),
                     r.prompt_eval_count, r.eval_count)


def _groq(system: str, user: str, model: str, max_tokens: int, json_mode: bool = False) -> LLMResult:
    """Groq's OpenAI-compatible API. The free tier allows about 8,000 tokens per minute per model, so a
    "too many requests" reply is retried after the wait Groq asks for."""
    import httpx

    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set (create a free key at console.groq.com)")
    body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if model.startswith("openai/gpt-oss"):  # reasoning model: think briefly, keep the reasoning out of the text
        body.update(reasoning_effort="low", include_reasoning=False, max_tokens=max_tokens + 600)
    t0 = time.perf_counter()
    for attempt in range(6):
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", json=body, timeout=120,
                       headers={"Authorization": f"Bearer {key}"})
        if r.status_code != 429:
            break
        time.sleep(min(float(r.headers.get("retry-after", 5)), 60))
    r.raise_for_status()
    d = r.json()
    return LLMResult(d["choices"][0]["message"]["content"].strip(), "groq", model,
                     int((time.perf_counter() - t0) * 1000), d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"])


def _claude(system: str, user: str, model: str, max_tokens: int) -> LLMResult:
    import anthropic

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    t0 = time.perf_counter()
    r = client.beta.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low"},  # short, grounded answers: little reasoning needed
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # if the model declines, the API retries on a suitable fallback model
    )
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    return LLMResult(text, "claude", r.model, int((time.perf_counter() - t0) * 1000),
                     r.usage.input_tokens, r.usage.output_tokens)
