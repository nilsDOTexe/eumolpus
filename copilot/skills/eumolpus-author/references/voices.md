# Kokoro Voices, Pacing & Speech Craft

Eumolpus voices narration offline with **Kokoro-82M** (28 built-in English voices: American and British, male and female). Set the lesson default on `<html data-voice="af_heart" data-speed="1.0">`, override a whole slide on `<section data-slide data-voice="…">`, or switch for a passage with `[voice am_michael] … [/voice]`.

## Built-in voices (best-rated first)

### American Female
- `af_heart` — warm, clear, expressive (**best all-round default** for training & onboarding)
- `af_bella` — articulate, friendly, crisp pacing (great for product walkthroughs & customer education)
- `af_nicole` — soft, calm, measured (good for reflective or compliance modules)
- `af_aoede`, `af_kore`, `af_sarah`, `af_nova`, `af_sky`, `af_alloy`, `af_jessica`, `af_river`

### American Male
- `am_michael` — clear, grounded, conversational (**best male default** & strong contrast voice with `af_heart`)
- `am_fenrir` — confident, slightly deeper (good for safety rules, leadership quotes, executive briefings)
- `am_puck` — upbeat, energetic (good for dynamic product demos)
- `am_echo`, `am_eric`, `am_liam`, `am_onyx`, `am_adam`, `am_santa`

### British Female
- `bf_emma` — crisp, authoritative, poised (**best British female default**)
- `bf_isabella` — warm, smooth (editorial & academic topics)
- `bf_alice`, `bf_lily`

### British Male
- `bm_george` — classic documentary authority (**best British male default**, pairs well with `bf_emma`)
- `bm_fable` — expressive storyteller
- `bm_lewis`, `bm_daniel`

## Recommended voice pairings

Use a second voice **only** when a real person speaks (a colleague testimonial, customer quote, operator tip, or Q&A dialogue) — never just for random variety:

| Context | Narrator (`<html>`) | Second speaker (`[voice …]`) |
|---|---|---|
| Standard US training / onboarding | `af_heart` | `am_michael` or `am_fenrir` |
| Product / SaaS walkthrough | `af_bella` | `am_puck` or `am_michael` |
| UK / international corporate | `bf_emma` | `bm_george` |
| Executive / technical briefing | `am_michael` | `af_bella` or `bf_emma` |

Always open and close `[voice …]` and `[speed …]` at **sentence boundaries** (after `.`, `!`, `?`, or `[pause]`), never mid-sentence — otherwise Kokoro restarts intonation abruptly.

## Pacing & prosody

- At `data-speed="1.0"`, Kokoro speaks roughly **2.8 words/second (~165 words/minute)**.
- Recommended speeds:
  - `1.0` — standard onboarding, explainers, product tutorials
  - `0.95` — technical, mathematical, or safety-critical instruction
  - `0.9` inside `[speed 0.9] … [/speed]` — the one golden rule or formula takeaway
  - `1.05`–`1.1` inside `[speed 1.08] … [/speed]` — quick recaps or light asides
- **Pauses:**
  - `[pause 0.3]`–`[pause 0.5]` — natural breath after a reveal or before a shift in thought
  - `[pause 0.7]`–`[pause 1.0]` — dramatic beat after a key number, warning, or golden rule
  - Blank line between paragraphs — soft natural paragraph break
  - Avoid pauses longer than `1.2 s` unless matching a deliberate visual animation.

## Writing numbers, math, dates & acronyms for speech

Eumolpus normalizes math and numbers automatically for speech while keeping subtitles written naturally:

| What you write | How Kokoro speaks it | Subtitle shows |
|---|---|---|
| `38,000`, `99.8 percent`, `$1,250` | natural English | as written |
| `1/3`, `x²`, `10^6`, `f(x)`, `P(A\|B)` | "one third", "x squared", "ten to the sixth", "f of x", "P of A given B" | as written |
| `∑`, `∫`, `√`, `≤`, `≥`, `×`, `÷` | spoken by mathematical name | as written |
| `1989–2008` (en-dash), `#1` | "1989 to 2008", "number one" | as written |

### Watch-outs
- **Decimals:** Always write `1.5` (dot), never `1,5` — unless `<html data-decimal=",">` is explicitly set for European formatting.
- **Ranges:** Write `3 to 5` or `3–5` (en-dash), never `3-5` (hyphen can be ambiguous).
- **Dates:** Write dates in words (`March seventh`, `June 2026`), never `03/07/2026` or `07.03.2026`.
- **Acronyms & company names:** Leave them written normally (`SAP`, `KPI`, `OEE`, `LOTO`, `PostgreSQL`). Users configure company-wide pronunciation once in Studio's **Words** tab. Only add inline Kokoro IPA `[word](/phonemes/)` if the user explicitly asks for a custom pronunciation.
- **No square brackets in prose:** Never write `[note]` or `[optional]` in `<aside data-narration>` — use parentheses `(optional)` or plain words instead.
- **Read-along quotes:** Place `[read id]` right before the exact words of `#id` so each word lights up in sync with speech:
  `[voice am_michael] [read q1] When the label is flat, the scanner never misses. [/voice]`
