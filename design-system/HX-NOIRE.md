# HX Noire — Unified Visual Architecture
Version: 1.0.0  
Owner: HX Bureau  
Canonical source: `selfcrucified/control/design-system/`

This document is the authoritative visual contract for CONTROL (DESK, FLOW, SYSTEM), NOTES and LECTURE. Product-specific layouts may differ, but palette, typography, geometry, states, motion principles and accessibility rules must remain consistent.

## 1. Identity and principles
- Product identity: HX Bureau. Visual system name: HX Noire.
- Two supported first-class themes: **HX Noire Dark** (default) and **HX Noire Light**.
- Dark and Light are equal implementations, not a dark theme plus an improvised inversion.
- Minimal, restrained, high-contrast, graphite surfaces and signature muted red. Red is an accent, not a background decoration.
- Preserve each product's information architecture, workflows, data and distinctive functional components. Redesign presentation, not business logic.
- No third-party font/network dependency at runtime. Fonts and icons are packaged locally.
- One canonical token set; platform adapters translate tokens to CSS, Tkinter, WinForms and native/PWA controls.

## 2. Logo and icon geometry
- Canonical logo geometry is stored in `logo-geometry.json` and uses Inter Variable 4.1 at `wght=900`, `opsz=32`.
- Square icon canvas: 1024×1024 logical units; background `#050505`; glyph `#F5F5F5`; signature dot `#DC646E`.
- Glyph cap height: 620; signature dot diameter: 164; glyph-to-dot gap: 48; dot aligned to glyph bottom; combined glyph-plus-dot bounds optically centered.
- Product marks use their approved initials and the same optical construction. Do not redraw them with arbitrary text rendering or independently scale the dot.
- Raster exports must be generated from the approved vector source at exact target dimensions. Keep transparent/black background behavior consistent with the approved asset.

## 3. Color tokens

### Signature (theme-independent)
| Token | Value |
|---|---|
| signature red | `#DC646E` |
| signature red hover | `#E47E86` |
| deep red | `#9D404A` |
| deep red hover | `#AC4953` |
| black | `#000000` |

### HX Noire Dark
| Token | Value |
|---|---|
| background | `#050505` |
| surface | `#111111` |
| header | `#161616` |
| raised | `#202020` |
| hover | `#252525` |
| pressed / selected | `#393939` |
| border | `#343434` |
| text | `#F5F5F5` |
| muted | `#C4C4C4` |
| disabled | `#777777` |
| success | `#80D5A2` |
| danger | `#FF929B` |
| warning | `#D6B66C` |
| info | `#9BBCF5` |
| orange | `#E0A075` |
| purple | `#B79CE5` |
| primary fill | `#9D404A` |
| primary text | `#FFFFFF` |

### HX Noire Light
| Token | Value |
|---|---|
| background | `#F2F2F2` |
| surface | `#FFFFFF` |
| header | `#FFFFFF` |
| raised | `#E4E4E4` |
| hover | `#DCDCDC` |
| pressed / selected | `#D0D0D0` |
| border | `#D0D0D0` |
| text | `#171717` |
| muted | `#606060` |
| disabled | `#929292` |
| success | `#347653` |
| danger | `#9D404A` |
| warning | `#80601F` |
| info | `#315F98` |
| orange | `#92542E` |
| purple | `#674497` |
| primary fill | `#9D404A` |
| primary text | `#FFFFFF` |

Semantic status colors must remain legible on both themes. Do not replace signature red with arbitrary blue/green accents for selected controls. Category-specific data visualization may use the semantic palette.

## 4. Typography
- Typeface: **Inter Variable 4.1**, local asset, version metadata `4.001;git-9221beed3`.
- Canonical variable axes for display/logo source: `wght=900`, `opsz=32`. UI uses the variable font with explicit weight; do not silently substitute Segoe UI or system fonts except as an emergency fallback.
- UI weights: 400 regular, 500 medium, 600 semibold, 700 bold. 800/900 reserved for wordmarks or rare display use.
- Scale (logical px): 11, 12, 13, 14, 15, 16, 18, 20, 24, 28, 32, 38.
- Body default: 14–15 px desktop, 14–16 px mobile. Technical values use tabular numerals.
- Line heights: 1.35 compact labels, 1.45 standard, 1.6 long-form/editor content.
- Avoid ultra-thin 100-weight body text. Ensure Russian/Cyrillic glyph coverage in packaged assets.

## 5. Geometry and layout
- Base spacing unit: 4 px. Use multiples of 4 wherever practical.
- Common spacing: 4, 8, 12, 16, 20, 24, 32.
- Control height: 38 px desktop baseline; 40–44 px touch target on mobile. Never shrink touch targets below 36 px.
- Input height follows button height. Icon-only controls are square.
- Radius: 6 px compact chips; 9 px small controls; 11 px buttons/inputs; 13 px cards; 14 px metric cards; 18 px large sheets/dialogs.
- Border: 1 px standard; 2 px only for focus/active emphasis. Use tokenized borders, never arbitrary near-black borders.
- Card padding: 12–16 px. Dialog padding: 20–24 px. Page gutters: 18–24 px desktop, 16–20 px mobile.
- Desktop windows use DPI-aware logical units and scale exactly once. Mobile layouts respect safe areas, dynamic viewport and keyboard geometry.
- Layout density can vary by product; token geometry cannot drift without updating this contract.

## 6. Motion system
Motion communicates hierarchy and state. It must feel deliberate, quick and restrained. All durations are milliseconds.

| Motion token | Duration | Use |
|---|---:|---|
| instant | 0 | reduced-motion / non-animated state |
| micro | 120 | hover tint, tiny affordance |
| press | 150 | button press/release |
| control | 180 | input, border, selection state |
| menu | 180 | dropdown/context menu |
| screen | 220 | tab/page transition |
| icon | 260 | icon state morph / status |
| panel | 260 | drawer/side panel |
| dialog | 280 | modal open/close |
| window | 320 | app-owned window/surface entrance |
| startup | 1800 | wordmark/caret intro only |

Canonical easing:
- standard: `cubic-bezier(.2,.8,.2,1)`
- enter: `cubic-bezier(.16,1,.3,1)`
- exit: `cubic-bezier(.4,0,1,1)`

### Required motion behaviors
- **Application startup:** wordmark/caret sequence, then content appears. Do not delay usability or data loading for branding.
- **Window entrance:** opacity 0→1 with subtle 8–12 px vertical travel and scale 0.985→1; 280–320 ms. No large bounce.
- **Window close:** opacity 1→0 with 4–8 px travel; 160–200 ms. Destruction follows animation completion; prevent double-close.
- **Modal/dialog:** backdrop fades in; dialog rises 8 px and fades/scales in. Close reverses the sequence.
- **Drawer/panel:** translate from its edge with opacity; 220–260 ms.
- **Page/tab:** short fade plus 4–6 px travel; 180–220 ms. Avoid full-screen zoom.
- **Buttons:** hover color 120–180 ms; press scale 0.97–0.985 over 120–150 ms; return smoothly. No perpetual pulse.
- **Cards/list rows:** restrained hover/border change; list insertion/removal may use 140–200 ms opacity/height where layout stability allows.
- **Progress:** animate value changes, not indeterminate states with distracting motion.
- **Shunt (NOTES):** preserve approved character design, silhouette, route/position, interaction behavior and 60 FPS target. Theme adaptation may affect supporting UI, not character artwork unless separately requested.
- Avoid animating every element on every render. Animate meaningful state transitions only.

### Accessibility and performance
- Respect `prefers-reduced-motion` on web and Windows animation/accessibility settings on desktop.
- Reduced motion removes travel/scale and shortens or disables transitions; never hides state changes.
- Avoid expensive blur/backdrop filters on low-powered devices; provide opaque fallback.
- Animate compositor-friendly opacity/transform on web. No layout-thrashing animation loops.
- Do not animate native OS dialogs or controls that cannot be safely themed.

## 7. Components and states
Every platform adapter must define equivalent states for buttons, text fields, selects, checkboxes, tabs, navigation, cards, menus, tooltips, dialogs, progress, tables and empty/error states:
- default, hover, pressed, focused, selected, disabled, loading, success, warning, danger.
- Keyboard focus must be visible. Never remove outlines without a replacement.
- Primary actions use deep red fill and white text. Destructive actions use semantic danger but must remain visually distinct from ordinary primary actions.
- Use icons from a consistent line-icon family, 1.6–1.8 px visual stroke, optical alignment, and shared 20/24 px base sizes.

## 8. Themes and persistence
- Theme IDs: `dark`, `light`; labels: `HX Noire Dark`, `HX Noire Light`.
- Default for fresh installs: `dark`.
- User choice persists across restarts in each product. Web products use product-local storage; Windows products use their existing user settings/config mechanism.
- Theme changes apply live without restarting or resetting user data.
- Respect OS theme only when user selects **System** in a product that explicitly supports a third option; do not silently override an explicit saved choice. The required baseline remains Dark + Light.
- Legacy custom themes may remain only as hidden/experimental options if they do not contaminate the two official themes or default experience. Do not silently delete user preferences.

## 9. Platform adapters
- Web/PWA: CSS custom properties generated from canonical tokens; theme via `data-theme=dark|light`; local Inter; safe-area and keyboard-aware layouts; reduced-motion support.
- Windows/Tkinter: token module maps exact colors; use local Inter static instances derived from Inter 4.1 where variable-font selection is unsupported; ttk styles and custom-painted controls must share geometry and state colors.
- Windows/WinForms: ThemeControls consumes the same tokens; DPI scaling once; app-owned forms animate only where lifecycle and accessibility permit.
- Native system surfaces (file pickers, OS menus, title bars where unavailable) may retain OS styling. All app-owned surfaces must comply.

## 10. Product-specific preservation
- CONTROL: preserve permissions, remote-control safety, agent protocol and module boundaries.
- NOTES: preserve local-first storage, backups, editor, calendar, trips/maps, chat bridge, and Shunt behavior.
- LECTURE: preserve local processing, queue, OCR, Whisper, glossary, cancellation, recovery and exports.
- UI changes require regression tests for existing workflows. No redesign commit may silently change data formats or processing semantics.

## 11. Governance and release gate
- This document and `tokens.json` are canonical. Platform token files are generated or mechanically checked against them.
- Every visual change updates this contract first or in the same commit.
- CI must check token parity, theme completeness, reduced-motion rules, theme persistence and core UI smoke tests.
- A release is not visually complete until Dark and Light are checked at desktop 100/125/150% DPI and mobile narrow/wide viewport sizes.
- Physical device verification is recorded separately from automated/browser tests.
- Version this contract semantically. Breaking token/geometry changes require a major version and migration note.
