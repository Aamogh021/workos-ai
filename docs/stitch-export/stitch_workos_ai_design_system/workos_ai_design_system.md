---
name: "WorkOS AI — Enterprise Operating Layer"
description: "Crisp, ultra-clean executive SaaS design system for WorkOS AI, inspired by Linear, Vercel, and Stripe with high-contrast neutral surfaces, indigo accents, and monospace telemetry."
---

## Overview

WorkOS AI is an enterprise AI operating layer for the modern workplace. The interface embodies **executive minimalism**: high-density operational clarity without visual noise, glowing gradients, or consumer chat tropes. Every surface is built for rapid scanning by engineering, finance, HR, and security leaders—pairing crisp zinc neutrals with restrained indigo actions and deterministic semantic status indicators.

## Colors

The palette anchors on a `#FAFAFA` application canvas and `#FFFFFF` elevated cards framed by `1px` `#E4E4E7` hairline borders. Primary brand actions use `#4F46E5` (`primary`) with `#4338CA` (`primary-hover`), while semantic status badges use Emerald (`#10B981`), Amber (`#F59E0B`), Rose (`#EF4444`), and Slate (`#64748B`) paired with high-contrast tonal containers.

```yaml
colors:
  surface-canvas: "#FAFAFA"
  on-surface-canvas: "#09090B"
  surface: "#FFFFFF"
  on-surface: "#09090B"
  surface-subtle: "#F4F4F5"
  on-surface-subtle: "#52525B"
  ink-secondary: "#52525B"
  ink-muted: "#71717A"
  border: "#E4E4E7"
  border-strong: "#D4D4D8"
  primary: "#4F46E5"
  on-primary: "#FFFFFF"
  primary-hover: "#4338CA"
  on-primary-hover: "#FFFFFF"
  primary-container: "#F2EFFF"
  on-primary-container: "#1D00A5"
  emerald: "#10B981"
  emerald-container: "#BEFFDB"
  on-emerald-container: "#003824"
  emerald-border: "#4EDEA3"
  amber: "#F59E0B"
  amber-container: "#FFEEDE"
  on-amber-container: "#472A00"
  amber-border: "#FFB95F"
  rose: "#EF4444"
  rose-container: "#FFEDEB"
  on-rose-container: "#68000A"
  rose-border: "#FFB3AD"
  slate: "#64748B"
  slate-container: "#EAF1FF"
  on-slate-container: "#213145"
  slate-border: "#B7C8E1"
```

## Typography

**Inter** handles all UI navigation, headings, and body copy with tight negative tracking on headings and clean legibility at `13px–14px`. **JetBrains Mono** is reserved for agent routing pills, vector similarity scores, timestamps, document IDs, and system telemetry (`API: Online`, `pgvector: Ready`). All numeric metrics and timestamps use `tabular-nums`.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 30px
    fontWeight: 600
    lineHeight: 36px
    letterSpacing: -0.75px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.25px
  title-sm:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: -0.15px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

The application shell pairs a fixed `240px` left navigation rail (`#FFFFFF`, `1px` right border `#E4E4E7`) with a `56px` sticky top utility header and a fluid `#FAFAFA` workspace canvas (`max-w-5xl` / `1024px` reading measure for primary content, `24px–32px` outer padding). Spacing follows a strict `4px` base grid (`4px`, `8px`, `12px`, `16px`, `24px`, `32px`).

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 24px
  section: 32px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy is achieved through crisp `1px` `#E4E4E7` borders and subtle tonal contrast (`#FAFAFA` canvas vs `#FFFFFF` cards and `#F4F4F5` recessed wells) rather than heavy drop shadows. No glassmorphism, backdrop blurs, or decorative glowing gradients are permitted.

## Shapes

Corners are disciplined and geometric: `6px` (`DEFAULT`) for buttons, inputs, and interactive rows; `8px` (`md`) for cards, citation panels, and alert banners; `9999px` (`full`) for status pills and role switcher badges.

```yaml
rounded:
  sm: 4px
  DEFAULT: 6px
  md: 8px
  lg: 12px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp and understated—`100ms` ease-out for hover states, border highlights, and role pill interactions; `180ms` for panel reveals. Nothing loops or pulses decoratively.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 180ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone**: Direct, auditable, executive. No hype, no buzzwords, no conversational filler.
- **Capitalization**: Title Case for primary navigation (`AI Workspace`, `Company Brain`, `Governance & Audit`) and component section headers; Sentence case for descriptions, alerts, and action labels.
- **Telemetry**: Use `JetBrains Mono` with `tabular-nums` for document IDs (`DOC-2026-084`), vector similarity (`0.94`), timestamps (`2026-12-11T06:38:12Z`), and agent routing (`@router -> finance-agent`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Banner** → `@components/banner.html` — `banner-info`, `banner-with-action`, `banner-dismissible`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`

## Do's and Don'ts

- **Do**: Use `1px` `#E4E4E7` borders on `#FFFFFF` cards over `#FAFAFA` canvas.
- **Do**: Use `JetBrains Mono` for all agent routing pills, similarity scores, document IDs, and timestamps.
- **Don't**: Use glowing AI gradients, dark neon tropes, `backdrop-blur`, or floating chat bubbles.
