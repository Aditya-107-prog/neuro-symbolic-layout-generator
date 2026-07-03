"""
Bedrock Converse(Stream) wrapper — lifted from the v8 notebook.

Auth: single Bedrock bearer key in env AWS_BEARER_TOKEN_BEDROCK (never hardcoded).
Returns plain text + a usage shim. Streaming callback lets the server forward
live tokens to the browser.
"""
import os
import time
import boto3
from types import SimpleNamespace
from botocore.config import Config

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
MODEL = os.environ.get("LAYOUT_MODEL", "us.anthropic.claude-sonnet-4-6")   # generator (Agent 1); swappable
REQUEST_TIMEOUT = int(os.environ.get("LAYOUT_TIMEOUT", "600"))             # read timeout, seconds
MAX_429_RETRIES = 6                                                        # throttling retry budget

_client = None   # lazily-built boto3 client (cached)


# Build (once) and return the Bedrock client. Fails fast if the bearer key is missing.
def client():
    global _client
    if _client is None:
        if not os.environ.get("AWS_BEARER_TOKEN_BEDROCK"):
            raise RuntimeError(
                "AWS_BEARER_TOKEN_BEDROCK not set. Export your Bedrock API key before starting the server."
            )
        _client = boto3.client(
            "bedrock-runtime", region_name=AWS_REGION,
            config=Config(read_timeout=REQUEST_TIMEOUT, connect_timeout=30,
                          retries={"max_attempts": 2}),
        )
    return _client


# Split our flat [{role,content}] list into Bedrock's shape: a separate system blob +
# the user/assistant conversation turns.
def _split(messages):
    sys_txt = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    conv = [{"role": m["role"], "content": [{"text": m["content"]}]}
            for m in messages if m["role"] in ("user", "assistant")]
    system = [{"text": sys_txt}] if sys_txt else []
    return system, conv


# Call converse_stream with exponential backoff on throttling (429). temperature=1 (no topP).
def _converse(system, conv):
    delay = 5
    c = client()
    for attempt in range(1, MAX_429_RETRIES + 1):
        try:
            return c.converse_stream(
                modelId=MODEL, system=system, messages=conv,
                inferenceConfig={"maxTokens": 16384, "temperature": 1})
        except c.exceptions.ThrottlingException:
            if attempt == MAX_429_RETRIES:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 90)          # back off, cap at 90s


def ask(messages, on_token=None):
    """Streamed call. on_token(kind, text) gets ('reasoning'|'answer', chunk) live.
    Returns (answer_text, usage_shim_or_None, elapsed_seconds)."""
    t0 = time.time()
    system, conv = _split(messages)
    resp = _converse(system, conv)
    parts, usage = [], None                      # parts = answer chunks; usage = token counts
    for ev in resp["stream"]:                     # consume the streamed event chunks
        if "contentBlockDelta" in ev:
            d = ev["contentBlockDelta"]["delta"]
            # reasoning tokens (model's thinking) -> forwarded but NOT kept in the answer
            rc = d.get("reasoningContent", {}).get("text") if "reasoningContent" in d else None
            if rc and on_token:
                on_token("reasoning", rc)
            if "text" in d:                      # answer tokens -> keep + forward
                parts.append(d["text"])
                if on_token:
                    on_token("answer", d["text"])
        elif "metadata" in ev:                   # final frame: token usage
            u = ev["metadata"].get("usage")
            if u:
                usage = SimpleNamespace(
                    prompt_tokens=u.get("inputTokens", 0),
                    completion_tokens=u.get("outputTokens", 0),
                    total_tokens=u.get("totalTokens", 0))
    return "".join(parts), usage, time.time() - t0
