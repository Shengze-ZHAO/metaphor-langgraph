# -*- coding: utf-8 -*-
"""llm.py — LLM factory: prefers an OpenAI-compatible endpoint; falls back to DeepSeek
natively when LLM_MODEL is unset.

Uses langchain-openai's ChatOpenAI:
  - compatible with any OpenAI-style service (Qwen DashScope-compat mode, on-prem vLLM, ...)
  - LangSmith tracing plugs in automatically (set LANGSMITH_TRACING=true to report every call)
"""
import os

from langchain_openai import ChatOpenAI

from . import config  # noqa: F401  # importing loads .env so every entry point sees the variables


def build_llm() -> ChatOpenAI:
    """Build an LLM instance from .env (a fresh instance per call, so judges never
    share any conversation state)."""
    model = os.getenv("LLM_MODEL", "").strip()
    temperature = float(os.getenv("LLM_TEMPERATURE", "0.2"))
    # Streaming keeps SSE bytes flowing, which avoids NAT/proxy idle timeouts
    # during long generations.
    streaming = os.getenv("LLM_STREAMING", "").strip().lower() in {"1", "true", "yes"}
    if model:
        # A) OpenAI-compatible endpoint (Qwen compat mode / on-prem vLLM / ...)
        kwargs = {}
        # Reasoning models deployed on vLLM (e.g. Qwen3/Qwen4): disable thinking so the
        # model emits the JSON content directly (the pipeline needs deterministic JSON,
        # not chain-of-thought — saves time and tokens).
        if os.getenv("LLM_DISABLE_THINKING", "").strip().lower() in {"1", "true", "yes"}:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        return ChatOpenAI(
            model=model,
            base_url=os.getenv("LLM_BASE_URL", "").strip() or None,
            api_key=os.getenv("LLM_API_KEY", "EMPTY") or "EMPTY",
            temperature=temperature,
            streaming=streaming,
            **kwargs,
        )
    # B) DeepSeek native fallback (base_url without /v1 — the SDK appends the path)
    return ChatOpenAI(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        temperature=temperature,
        streaming=streaming,
    )
