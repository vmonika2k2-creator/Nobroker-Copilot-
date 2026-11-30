"""Claude wrapper. Claude only (a) phrases grounded answers and (b) parses messy text into whitelisted slots.
It never decides prices: every rupee figure it writes must exist in the facts it was given, else the answer is discarded."""
import json, os, re
MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
try:
    from anthropic import AsyncAnthropic
    _client = AsyncAnthropic(timeout=float(os.getenv("LLM_TIMEOUT", "15")), max_retries=1) if os.getenv("ANTHROPIC_API_KEY") else None
except Exception:
    _client = None
try:
    from anthropic import Anthropic
    _sync = Anthropic(timeout=float(os.getenv("LLM_TIMEOUT", "15")), max_retries=1) if os.getenv("ANTHROPIC_API_KEY") else None
except Exception:
    _sync = None
def available() -> bool: return _client is not None

SYSTEM = """You are the NoBroker Home Services assistant for Pune. Short, friendly, plain language. Reply in the customer's language (English, Hindi or Marathi).
Use ONLY the FACTS provided. Never invent or compute prices, discounts, times or warranty terms. Never promise a technician arrival time, discount or refund.
Pattern: recommend one service, then price, what is included, what is not, warranty. Say spare parts are extra and priced from the rate card after inspection; actual price may vary by brand; pay inside the app or warranty is void.
If the FACTS do not answer the question, say it will be confirmed after inspection or offer a person. Never advise unsafe work (electricity, gas, microwave internals). Max 90 words."""

def nums(text: str) -> set[int]:
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text) if n.replace(",", "").isdigit() and int(n.replace(",", "")) >= 10}
def grounded(answer: str, facts: dict, question: str) -> bool:
    return nums(answer) <= nums(json.dumps(facts, ensure_ascii=False)) | nums(question)

async def stream_answer(facts: dict, question: str):
    async with _client.messages.stream(model=MODEL, max_tokens=400, system=SYSTEM,
        messages=[{"role": "user", "content": f"FACTS:\n{json.dumps(facts, ensure_ascii=False)}\n\nCUSTOMER: {question}"}]) as s:
        async for t in s.text_stream: yield t

async def parse_slots(text: str, categories: list[str]):
    """Fallback understanding for messy/Hinglish text. Output is whitelisted by the caller."""
    try:
        r = await _client.messages.create(model=MODEL, max_tokens=120, system="Return ONLY JSON: {\"category\": one of %s or null, \"confidence\": 0-1}" % categories,
            messages=[{"role": "user", "content": text[:400]}])
        d = json.loads(re.search(r"\{.*\}", r.content[0].text, re.S).group(0))
        return d if d.get("category") in categories else None
    except Exception:
        return None

# ---- synchronous variants (Flask adapter)
def stream_answer_sync(facts: dict, question: str):
    with _sync.messages.stream(model=MODEL, max_tokens=400, system=SYSTEM,
        messages=[{"role": "user", "content": f"FACTS:\n{json.dumps(facts, ensure_ascii=False)}\n\nCUSTOMER: {question}"}]) as s:
        for t in s.text_stream: yield t

def parse_slots_sync(text: str, categories: list[str]):
    try:
        r = _sync.messages.create(model=MODEL, max_tokens=120, system="Return ONLY JSON: {\"category\": one of %s or null, \"confidence\": 0-1}" % categories,
            messages=[{"role": "user", "content": text[:400]}])
        d = json.loads(re.search(r"\{.*\}", r.content[0].text, re.S).group(0))
        return d if d.get("category") in categories else None
    except Exception:
        return None
