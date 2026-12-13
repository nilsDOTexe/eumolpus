# Visual Themes & Company Branding (1920 × 1080)

Every Eumolpus lesson defines its entire color system through `:root` CSS variables so light slides, dark hero slides, charts, icons, and inline SVGs stay visually unified. **Do not** make every lesson look identical — choose the theme that fits the topic and audience, or map the user's brand colors into these exact tokens.

## 5 Curated Broadcast Palettes

### 1. Editorial Warm (default — operations, logistics, onboarding, general training)
Calm warm paper background, deep navy ink, crisp vermilion accent, teal secondary.
```css
:root {
  --paper: #f6f3ee;
  --ink: #14213d;
  --muted: #5b6476;
  --line: #e2dcd2;
  --card: #ffffff;
  --accent: #e4572e;
  --accent-soft: #fbe3da;
  --second: #17806d;
  --second-soft: #dcefea;
  --amber: #f2a900;
  --bar: #c9cfdb;
  --dark-muted: #b8c2d6;
  --ss-mark-color: #e4572e;
}
```

### 2. Clean Corporate SaaS (software tutorials, IT, analytics, product training)
Crisp cool off-white canvas, slate ink, electric cobalt accent, emerald positive.
```css
:root {
  --paper: #f8fafc;
  --ink: #0f172a;
  --muted: #475569;
  --line: #dde5ef;
  --card: #ffffff;
  --accent: #2563eb;
  --accent-soft: #dbeafe;
  --second: #059669;
  --second-soft: #d1fae5;
  --amber: #d97706;
  --bar: #cbd5e1;
  --dark-muted: #94a3b8;
  --ss-mark-color: #2563eb;
}
```

### 3. Executive Dark (engineering architecture, cybersecurity, keynote briefings)
Deep midnight canvas throughout, crisp elevated charcoal cards, luminous cyan accent, mint secondary.
```css
:root {
  --paper: #0b1120;
  --ink: #f8fafc;
  --muted: #94a3b8;
  --line: #1e293b;
  --card: #131c31;
  --accent: #38bdf8;
  --accent-soft: #0c2d48;
  --second: #34d399;
  --second-soft: #0c3329;
  --amber: #fbbf24;
  --bar: #334155;
  --dark-muted: #94a3b8;
  --ss-mark-color: #38bdf8;
}
```
*(In Executive Dark, flip `section.dark` to a slightly deeper surface `#060a14` with `--accent` kickers so hero and key-message slides still stand apart, and ensure SVG strokes use `#e2e8f0` or `var(--ink)` instead of dark navy.)*

### 4. Industrial Safety & Compliance (manufacturing, warehouse, EHS, clinical)
Clean bright neutral ground, charcoal ink, high-visibility amber/signal red, forest green safe state.
```css
:root {
  --paper: #f7f6f2;
  --ink: #111827;
  --muted: #4b5563;
  --line: #dfddd6;
  --card: #ffffff;
  --accent: #d97706;
  --accent-soft: #fef3c7;
  --second: #15803d;
  --second-soft: #dcfce7;
  --amber: #eab308;
  --bar: #cbd2d9;
  --dark-muted: #cbd5e1;
  --ss-mark-color: #dc2626;
}
```

### 5. Academic & Scientific (math, physics, finance, medical, research)
Refined ivory surface, rich charcoal ink, deep indigo primary, warm terracotta secondary.
```css
:root {
  --paper: #faf9f5;
  --ink: #1c1917;
  --muted: #57534e;
  --line: #e5e1d8;
  --card: #ffffff;
  --accent: #4338ca;
  --accent-soft: #e0e7ff;
  --second: #0f766e;
  --second-soft: #ccfbf1;
  --amber: #d97706;
  --bar: #d6d3cd;
  --dark-muted: #c7c3bc;
  --ss-mark-color: #4338ca;
}
```

## Mapping Company Brand Colors

When the user specifies brand colors (e.g., `"primary #004B87, secondary #00A88F, dark background #0A192F"`):
1. Put the brand's **strongest signature color** in `--accent` and derive `--accent-soft` (a 12–16% tint on white, e.g., mix with `#ffffff`).
2. Put the brand's **supporting/positive color** in `--second` and derive `--second-soft`.
3. Put the brand's **deepest neutral/navy** in `--ink` (used for headings, body text, and `section.dark` hero slides).
4. Keep `--paper` very light and calm (`#f6f8fa` or `#f7f5f0`) and `--card` crisp `#ffffff` so slides stay legible at 720p and from across a room — never saturate the entire background with a bright brand hue.
5. Set `--ss-mark-color` to `--accent` (or a high-contrast warm color if `--accent` is muted) so `[mark]` underlines, boxes, circles, and `words-highlight` automatically match the brand.
6. Check contrast: body text vs `--paper`/`--card` must be >= 7:1; muted labels >= 4.5:1; text on `section.dark` must be `#ffffff` and a light muted tint (`--dark-muted`, >= 7:1).
7. **Inline SVG color rule:** Use `var(--ink)`, `var(--accent)`, `var(--second)`, `var(--muted)`, `var(--line)`, `var(--card)` inside SVG `stroke` and `fill` attributes so every illustration automatically inherits the chosen palette without hardcoded mismatched hex codes!

## Handling Brand Logos & Fonts

- **Logo file attached** (`logo.svg` or `logo.png`): Save to `media/logo.png` (or inline small SVGs cleanly). Place subtly in a consistent corner (e.g., `position: absolute; top: 44px; right: 64px; height: 40px; opacity: 0.85;`) on content slides, keeping clear of headings and safe margins.
- **Font files attached** (`.ttf`, `.otf`, `.woff2`): Copy to `fonts/`, declare `@font-face` in `<style>`, and list `"Brand Font", "Liberation Sans", "DejaVu Sans", sans-serif` on `body` and `svg text`.
