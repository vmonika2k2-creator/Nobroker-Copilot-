# System zoom: how information flows

## Zoom 0 · Context (what a homeowner sees)
```mermaid
flowchart LR
  H[Homeowner] -- "problem, photo, answers" --> C[Copilot]
  C -- "price, warranty, what to keep ready" --> H
  C -- "ticket + everything said so far" --> A[Human agent]
  A -- "resolution + corrected category" --> C
  C -- "request saved, pay in app" --> N[NoBroker app]
```
Rule at this level: the homeowner never repeats themselves, and never pays outside the app.

## Zoom 1 · Containers
```mermaid
flowchart TB
  UI["Frontend (HTML/CSS/vanilla JS)<br/>stepper, one question at a time"] -- "POST /api/turn (SSE)" --> API[FastAPI]
  API --> G[Guardrails<br/>safety, refund, dispute, discount, injection]
  G -- "auto handover" --> T[(Tickets, SQLite)]
  G --> R[Router: keywords, then ML fallback, then Claude parse]
  R --> E[Engine: state machine + slot filling]
  E --> KB[(Knowledge base JSON<br/>services, rate cards, small jobs, FAQ)]
  E -- "facts only" --> L[Claude: phrasing]
  L -- "numbers checked against facts" --> API
  E -- "unsure twice / out of catalog" --> T
  T --> AG[Agent console /agent.html]
  AG -- "resolve + correct category" --> LB[(labels.jsonl)]
  API -- "queries.jsonl" --> ML["Offline ML: embed, UMAP, HDBSCAN,<br/>BERTopic, LabelSpreading, Claude audit"]
  LB --> ML
  ML -- "routing_model.joblib" --> R
```

## Zoom 2 · One turn
1. `text` arrives. Empty or over 600 chars is clipped, not rejected.
2. Guardrails run first. `auto` hit (safety, refund, dispute, paid outside, revisit, asks for a person) creates a ticket and stops.
3. Out-of-catalog item (double-door fridge, geyser, laptop) or plumbing price: no quote, ticket.
4. Question vs. need: price/warranty questions are answered; symptom statements start the flow.
5. Router picks the category (nouns) and extracts slots (symptoms). Low confidence: ML model (≥0.8), then Claude (≥0.6, whitelisted categories), else clarify. Second miss: handover.
6. Engine asks the next unanswered question, or resolves to a service and builds the Result screen from the KB.
7. Claude may rephrase a Q&A answer; any number not in the facts discards its text and the verified template is shown.
8. Session is saved; the client redraws.

## Human handover: when
| Trigger | Action | Priority |
|---|---|---|
| Safety, damage, theft, fire, injury | ticket now | urgent |
| Paid outside the app | ticket now | high |
| Refund, bill dispute | ticket now | high |
| Same problem again / warranty revisit | ticket now | high |
| Customer asks for a person | ticket now | normal |
| Item not in catalog, plumbing price | ticket now | normal |
| Same question fails twice | ticket now | normal |
| Discount, bulk, legal | offer (button) | normal |
| AI down, or answer failed the price check | verified answer + offer | normal |

## Exceptions planned
Empty/oversized input, invalid option values, unknown actions, expired session (starts fresh with a notice), rate limit (429 with a friendly message), AI timeout (rules-only answer), failed price check, dropped stream (client shows a retry plus "Talk to a person"), invalid phone/date/locality, non-Pune address, empty cart, oversized/non-image uploads, server error (no stack trace shown).
