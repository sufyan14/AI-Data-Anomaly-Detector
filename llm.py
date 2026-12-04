# %% [markdown]
# # One small adapter for many AI providers
# The agent talks to "an LLM" through one function, `chat()`. This file turns that call into
# whatever the chosen provider expects. Nothing is downloaded: every model runs on the
# provider's servers and is reached over the internet with an API key (or with no key for the
# free community endpoint). Ollama is the one exception: it runs models on your own computer.
#
# Two wire formats cover almost everyone:
#   openai    - the OpenAI Chat Completions format. OpenAI, Google Gemini, Groq, OpenRouter,
#               Mistral, DeepSeek, Ollama, Pollinations and most others accept it.
#   anthropic - Anthropic's Messages API, used natively.
#
# Messages are kept in one neutral shape and converted per call:
#   {"role": "user", "content": "..."}
#   {"role": "assistant", "content": "...", "tool_calls": [{"id", "name", "args"}]}
#   {"role": "tool", "tool_call_id": "...", "name": "...", "content": "..."}
# Tools are {"name", "description", "parameters": <JSON schema>}.
#
# To add a provider, add an entry to PROVIDERS. Model lists are only suggestions: the app
# lets you type any model name the provider offers.

# %% Provider catalog
PROVIDERS = {
    "Free (no key)": {
        "kind": "openai", "base_url": "https://text.pollinations.ai/openai", "key_env": None, "needs_key": False,
        "tier": "free", "models": ["openai", "openai-fast"], "lite": True,  # small requests only: one-shot JSON mode
        "note": "Community endpoint by Pollinations.ai. No sign-up, no key. Limited to short requests and about one reply per minute, so the agent runs in a one-shot 'lite' mode.",
        "signup": "https://pollinations.ai",
    },
    "Google Gemini": {
        "kind": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "key_env": "GEMINI_API_KEY",
        "needs_key": True, "tier": "free key", "models": ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
        "note": "Free tier with a Google account (flash models). Pro models need billing.",
        "signup": "https://aistudio.google.com/apikey",
    },
    "Groq": {
        "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "needs_key": True,
        "tier": "free key", "models": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3-32b"],
        "note": "Free tier, very fast open-source models.",
        "signup": "https://console.groq.com/keys",
    },
    "OpenRouter": {
        "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "needs_key": True,
        "tier": "free key", "models": ["openai/gpt-oss-20b:free", "deepseek/deepseek-chat-v3.1:free",
                                       "meta-llama/llama-3.3-70b-instruct:free", "openai/gpt-5", "google/gemini-2.5-pro"],
        "note": "One key for hundreds of models. Names ending in ':free' cost nothing; others are pay-as-you-go.",
        "signup": "https://openrouter.ai/keys",
    },
    "Mistral": {
        "kind": "openai", "base_url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "needs_key": True,
        "tier": "free key", "models": ["mistral-small-latest", "mistral-medium-latest", "mistral-large-latest"],
        "note": "Free experiment tier available.",
        "signup": "https://console.mistral.ai/api-keys",
    },
    "Ollama (local)": {
        "kind": "openai", "base_url": "http://localhost:11434/v1", "key_env": None, "needs_key": False,
        "tier": "free local", "models": ["llama3.1", "qwen2.5", "mistral"],
        "note": "Runs on your own computer: install Ollama, then `ollama pull llama3.1`. Not available on a hosted app.",
        "signup": "https://ollama.com/download",
    },
    "OpenAI": {
        "kind": "openai", "base_url": None, "key_env": "OPENAI_API_KEY", "needs_key": True,
        "tier": "paid", "models": ["gpt-5", "gpt-5-mini", "gpt-4.1"],
        "note": "Paid API key.", "signup": "https://platform.openai.com/api-keys",
    },
    "Anthropic": {
        "kind": "anthropic", "base_url": None, "key_env": "ANTHROPIC_API_KEY", "needs_key": True,
        "tier": "paid", "models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
        "note": "Paid API key.", "signup": "https://console.anthropic.com/settings/keys",
    },
    "DeepSeek": {
        "kind": "openai", "base_url": "https://api.deepseek.com", "key_env": "DEEPSEEK_API_KEY", "needs_key": True,
        "tier": "paid", "models": ["deepseek-chat", "deepseek-reasoner"],
        "note": "Low-cost paid API key.", "signup": "https://platform.deepseek.com/api_keys",
    },
    "Custom (OpenAI-compatible)": {
        "kind": "openai", "base_url": "", "key_env": "CUSTOM_API_KEY", "needs_key": False,
        "tier": "any", "models": [],
        "note": "Any server that speaks the OpenAI format (Together, Fireworks, LM Studio, vLLM, Azure...). Set the base URL.",
        "signup": None,
    },
}

TIER_LABELS = {"free": "Free, no key", "free key": "Free key", "free local": "Free, runs locally", "paid": "Paid key", "any": "Any"}


# %% Key lookup: what the user typed > the host's environment / Streamlit secrets
def host_key(provider):
    """Key configured by whoever runs the app (env var or .streamlit/secrets.toml)."""
    import os

    env = PROVIDERS[provider]["key_env"]
    if not env:
        return None
    if os.environ.get(env):
        return os.environ[env]
    try:
        import streamlit as st

        return st.secrets.get(env)
    except Exception:
        return None


def resolve_key(provider, typed_key=None):
    return (typed_key or "").strip() or host_key(provider)


def is_ready(provider, typed_key=None, base_url=None):
    """(ok, reason) - can this provider be called right now?"""
    cfg = PROVIDERS[provider]
    if cfg["kind"] == "openai" and cfg["base_url"] == "" and not (base_url or "").strip():
        return False, "Set a base URL for the custom provider."
    if cfg["needs_key"] and not resolve_key(provider, typed_key):
        return False, f"{provider} needs an API key ({cfg['key_env']}). Get one at {cfg['signup']}"
    return True, ""


# %% Format conversion
def to_openai_messages(system, messages):
    import json

    out = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            msg = {"role": "assistant", "content": m.get("content") or None}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                      "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                                     for c in m["tool_calls"]]
            out.append(msg)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


def to_anthropic_messages(messages):
    out = []
    for m in messages:
        if m["role"] == "assistant":
            blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m.get("tool_calls", [])]
            out.append({"role": "assistant", "content": blocks})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)  # all results of one turn go in one user message
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


# %% The one call the agent uses
def chat(provider, model, system, messages, tools, api_key=None, base_url=None, max_tokens=8000):
    """Send one turn. Returns {"text", "tool_calls": [{"id","name","args"}], "stop", "usage": {"input","output"}}."""
    import json

    cfg = PROVIDERS[provider]
    key = resolve_key(provider, api_key)

    if cfg["kind"] == "anthropic":
        import anthropic

        client = anthropic.Anthropic(api_key=key, base_url=(base_url or None))
        extra = {"tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]} if tools else {}
        resp = client.messages.create(model=model, max_tokens=max_tokens, system=system, messages=to_anthropic_messages(messages), **extra)
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [{"id": b.id, "name": b.name, "args": dict(b.input)} for b in resp.content if b.type == "tool_use"]
        return {"text": text, "tool_calls": calls, "stop": resp.stop_reason,
                "usage": {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens}}

    import openai

    client = openai.OpenAI(api_key=key or "not-needed", base_url=(base_url or cfg["base_url"] or None), timeout=180, max_retries=0)
    extra = {"tools": [{"type": "function", "function": t} for t in tools], "tool_choice": "auto"} if tools else {}
    resp = client.chat.completions.create(model=model, messages=to_openai_messages(system, messages), max_tokens=max_tokens, **extra)
    choice = resp.choices[0]
    calls = []
    for c in choice.message.tool_calls or []:
        try:
            args = json.loads(c.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {"_unparsed": c.function.arguments}
        calls.append({"id": c.id, "name": c.function.name, "args": args if isinstance(args, dict) else {}})
    usage = getattr(resp, "usage", None)
    return {"text": choice.message.content or "", "tool_calls": calls, "stop": choice.finish_reason,
            "usage": {"input": getattr(usage, "prompt_tokens", 0) or 0, "output": getattr(usage, "completion_tokens", 0) or 0}}


def friendly_error(provider, exc):
    """Turn SDK exceptions into one readable line."""
    name, text = type(exc).__name__, str(exc)
    if "Authentication" in name or "401" in text:
        return f"{provider} rejected the API key. Check it and try again."
    if "RateLimit" in name or "429" in text:
        return f"{provider} rate limit reached. Wait a minute, pick another model, or add your own key."
    if "NotFound" in name or "404" in text:
        return f"{provider} doesn't know that model name (or the base URL is wrong)."
    if "Connection" in name or "Timeout" in name:
        return f"Could not reach {provider}. Check your internet connection (or that Ollama is running)."
    return f"{provider} error ({name}): {text[:300]}"
