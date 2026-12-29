# HX Noire design system

The canonical visual contract for HX Bureau products.

- `HX-NOIRE.md` — full visual architecture, themes, typography, geometry, motion, component states and governance.
- `tokens.json` — machine-readable source of truth for platform adapters.
- `tokens.css` — shared CSS variables generated from the JSON tokens.
- `logo-geometry.json` — approved Inter 4.1 logo construction and optical geometry.

## Change procedure

1. Update `tokens.json` and `tokens.css` together for token changes.
2. Update the platform adapters in CONTROL, NOTES and LECTURE in the same change set.
3. Keep the mirrored copies byte-identical to the canonical files in `selfcrucified/control/design-system/`.
4. Run each product's CI and check both HX Noire Dark and HX Noire Light.
5. Update the architecture version and this document when geometry or motion rules change.

Do not use chat history as the source of truth. This directory is the source of truth.
