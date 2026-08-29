# DualFlow Design System

## Product direction

- Native Windows operations console, not a landing page.
- Qt Quick/QML with a compact left navigation rail and five pages: Overview, Traffic, Rules, Alerts, Settings.
- Density 8/10, motion 2/10, variance 3/10. Prefer information locality over decorative whitespace.
- Follow the Windows light/dark preference; default to dark when the preference is unavailable.

## Semantic tokens

| Role | Dark | Light |
|---|---|---|
| Background | `#0B1020` | `#F6F8FC` |
| Surface | `#121A2B` | `#FFFFFF` |
| Surface elevated | `#182237` | `#F0F4FA` |
| Border | `#28364D` | `#D8E0EC` |
| Foreground | `#F4F7FB` | `#172033` |
| Muted foreground | `#9DABC0` | `#617089` |
| Primary | `#4F8CFF` | `#2563EB` |
| Campus route | `#22C55E` | `#15803D` |
| Hotspot route | `#60A5FA` | `#2563EB` |
| Temporary fallback | `#F59E0B` | `#B45309` |
| Destructive | `#EF4444` | `#B91C1C` |
| Focus ring | `#93C5FD` | `#1D4ED8` |

Do not communicate state by color alone. Every status needs an icon and a short text label.

## Typography and geometry

- Font family: `Inter`, then `Microsoft YaHei UI`, then system sans-serif.
- Page title 26 px / semibold; section title 16 px / semibold; body 14 px; metadata 12 px.
- Base spacing 4 px; standard gaps 8/12/16/24 px.
- Control height 36 px; primary action 40 px; minimum pointer target 40 px.
- Cards use 12 px radius, one-pixel border, and no heavy shadows.
- Main window target 1240 x 800, minimum 1100 x 720; layouts must survive 100%, 125%, and 150% DPI.

## Interaction

- 120-180 ms opacity/color transitions only; no scroll reveals or decorative motion.
- Preserve visible keyboard focus and logical tab order.
- Long operations show inline progress and keep the cancel/close behavior explicit.
- Destructive actions require a named confirmation and show exactly what will be removed.
- Notifications lead to one compact review dialog, never directly mutate a rule.
- Runtime rule detection is an explicit user action; background traffic collection must not repeatedly read the full rule table.
- Dynamic lists expand their containing card. Long pages have one outer vertical scroll owner and never nest a list scroll inside it.

## Page contracts

- Overview: fixed one-screen layout at the minimum window size; two route cards, today's totals, TOP 4 applications/domains, active lease, unresolved alerts; no page scrollbar.
- Traffic: one outer scrollbar, real route/time filters, ranked table and CSV export. The application/domain column consumes remaining width (minimum 360 px), while status stays compact.
- Traffic charts use raw timestamped values, never normalized percentages. Provide `平均吞吐`, `区间用量`, and `累计用量`; use IEC units, a zero-based 1/2/5 Y scale, actual-time X positions, clickable campus/hotspot/fallback legends, visible-series-only scaling, and a keyboard/mouse tooltip with total/download/upload values.
- Rules: one outer scrollbar, detected presets, expanding custom directory/program/domain lists, dirty/pending-reload banner, and an explicit “检测运行态” action; no nested ListView scrolling.
- Alerts: pending/history tabs, high-usage candidates, one-click review, retained accepted/ignored history, and restore actions for ignored candidates.
- Settings: campus interface, Biuuu paths, thresholds, autostart, storage size and cleanup.

## Anti-patterns

- No oversized marketing headline, glassmorphism, emoji icons, rainbow charts, or pure red/green state dots.
- No raw YAML editor in the main workflow.
- No hidden automatic Biuuu restart, TUN toggle, proxy-mode change, hotspot connection, or Windows route mutation.
