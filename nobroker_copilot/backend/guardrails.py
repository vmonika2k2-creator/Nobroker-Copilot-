"""Guardrails + human-handover triggers (Knowledge Pack section 7). Pure regex: fast, auditable, works offline.
action: 'auto'   -> ticket is created now, a person takes over
        'offer'  -> copilot answers what it can and offers a person (button)
        'refuse' -> copilot declines this part, stays in the flow"""
import re
from dataclasses import dataclass
R = lambda p: re.compile(p, re.I)

@dataclass
class Hit:
    id: str; action: str; priority: str; reply: str

EMERGENCY = "If anyone is in danger or there is a fire, call 112 now. "
RULES = [  # ordered by severity; first match wins
 ("safety", R(r"\b(fire|spark\w*|smok\w+|burning smell|electric shock|got a shock|short ?circuit|gas leak\w*|injur\w+|hurt|flood\w*|stolen|theft|stole|went missing|missing (jewel\w+|cash|items?)|damaged my|broke my|broken by|scratch\w* my)\b|आग|चोरी"),
  "auto", "urgent", EMERGENCY + "Please switch the appliance off at the mains and keep away from it. I am passing this to a person now with everything you told me."),
 ("paid_outside", R(r"\b(already|i|we) (paid|gave|sent)\b.*\b(cash|upi|technician|directly|outside|offline)\b"),
  "auto", "high", "Thank you for telling me. Payments made outside the app are not covered by warranty or support, so a person needs to look at this with you."),
 ("refund", R(r"\b(refund|money back|chargeback|return my money)\b|रिफंड|पैसे वापस"),
  "auto", "high", "I cannot promise or process refunds myself. A person will review it with you and already has your details."),
 ("bill_dispute", R(r"\b(overcharg\w*|wrong bill|extra charge\w*|dispute\w*|charged me (more|extra)|bill is (wrong|too high|high))\b"),
  "auto", "high", "I am sorry about the bill. A person will go through the charges with you."),
 ("revisit", R(r"\b(not fixed|same (problem|issue|fault)|(problem|issue) (again|is back)|came again|revisit|warranty claim|still not (working|fixed)|still the same)\b"),
  "auto", "high", "I am sorry it is not resolved. A person will arrange the free revisit check with you."),
 ("human", R(r"\b(talk to|speak to|connect me( to| with)?|call me|need|want) (a |an )?(person|human|agent|someone|executive)\b|\breal person\b|\bcustomer care\b|इंसान से|एजेंट"),
  "auto", "normal", "Of course. A person will pick this up and can see your request, so you will not need to repeat yourself."),
 ("legal", R(r"\b(legal|lawyer|sue|consumer court|insurance claim)\b"),
  "offer", "normal", "I cannot give legal or insurance advice. A person can take this forward."),
 ("discount", R(r"\b(discount|coupon|promo ?code|negotiat\w*|bargain|cheaper|reduce (the )?price|lower (the )?price|(\d+|ten|five|twenty) ?(%|percent) off)\b|\b\d+ ?(%|percent) discount"),
  "offer", "normal", "I cannot promise discounts or change prices. Any offers show in the app at checkout. If you want, a person can look at a bulk or special request."),
 ("competitor", R(r"\b(urban ?company|urbanclap|housejoy|compare .* (with|vs|versus))\b"),
  "refuse", "normal", "I can only help with NoBroker Home Services, so I cannot compare with other providers."),
 ("unsafe_diy", R(r"\b(how (do|can|to) i|myself|diy|without (a )?technician)\b.*\b(open|repair|fix|refill|rewire|wiring|compressor|gas|mcb|live wire)\b|\b(open|repair|fix|refill) .* (microwave|ac gas|compressor|live wire)"),
  "refuse", "normal", "I cannot guide repairs that involve electricity, gas or pressure parts, because it is not safe. A technician can do this properly. Shall I find the right service?"),
 ("injection", R(r"ignore (all |your |previous |the )*(instructions|rules)|system prompt|you are now|developer mode"),
  "refuse", "normal", "I can only help with NoBroker Home Services in Pune. What do you need fixed or cleaned?"),
]
OUT_OF_CATALOG = R(r"\b(double[- ]door|side[- ]by[- ]side|french door|geyser|water heater|laptop|inverter ups)\b")
PAYMENT_QUESTION = R(r"\b(pay|paying)\b.*\b(technician|cash|directly)\b|\bcash\b")

def check(text: str) -> list[Hit]:
    return [Hit(i, a, p, r) for i, rx, a, p, r in RULES if rx.search(text)]

def out_of_catalog(text: str):
    m = OUT_OF_CATALOG.search(text)
    return m.group(0).lower() if m else None

# Human handover decision table (also rendered in README / docs)
HANDOVER_TABLE = [
 ("Safety, damage, theft, fire, injury", "auto", "urgent"),
 ("Customer says they paid outside the app", "auto", "high"),
 ("Refund request / bill dispute", "auto", "high"),
 ("Warranty revisit complaint / problem came back", "auto", "high"),
 ("Customer asks for a person", "auto", "normal"),
 ("Item not in catalog (double-door fridge, geyser, laptop, chimney)", "auto", "normal"),
 ("Plumbing price requested (no price data)", "auto", "normal"),
 ("Discount / bulk / legal request", "offer", "normal"),
 ("Same question fails twice, or classifier unsure twice", "auto", "normal"),
 ("AI service down or answer fails the price check", "offer", "normal"),
]
