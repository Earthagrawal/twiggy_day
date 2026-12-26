# Workspace Skills (`.agents/skills/`)

All 50 skills are flattened directly under `.agents/skills/<name>/SKILL.md` so Antigravity and other agents auto-discover them via progressive disclosure (only `name` + `description` are loaded by default; full `SKILL.md` files are read on demand).

## Engineering (20 — from `mattpocock/skills`)

- `ask-matt` — Router over the engineering/productivity skills.
- `code-review` — Two-axis diff review (Standards + Spec).
- `codebase-design` — Deep module design, clean seams, testable interfaces.
- `diagnosing-bugs` — Disciplined bug/regression diagnosis loop.
- `domain-modeling` — Sharpen domain terminology (`GLOSSARY.md` + ADRs).
- `grill-with-docs` — Stateful interview updating `GLOSSARY.md` and ADRs.
- `implement` — Build a spec/tickets with TDD and code review.
- `implement-spec` — Implement a full spec on an integration branch.
- `improve-codebase-architecture` — Visual HTML report of deepening opportunities.
- `pr` — Structured pull request description and merge-danger call.
- `prototype` — Throwaway prototype for logic/state or UI questions.
- `research` — Primary-source investigation captured as cited Markdown.
- `retro` — Post-session improvements to agent environment and tooling.
- `setup-matt-pocock-skills` — Configure repo tracker, labels, and doc layout.
- `tdd` — Red-green-refactor test-driven development loop.
- `to-spec` — Turn conversation into a spec.
- `to-tickets` — Break a plan/spec into tracer-bullet tickets.
- `triage` — Issue triage state machine.
- `wayfinder` — Map large multi-session work as decision tickets.
- `wizard` — Interactive bash wizard for manual human steps.

## Productivity (7 — from `mattpocock/skills`)

- `grill-me` — Stateless interview to resolve every design branch.
- `grilling` — Interview primitive for plans, decisions, and ideas.
- `handoff` — Compact conversation into a handoff doc for another agent.
- `teach` — Stateful multi-session teaching workspace.
- `to-questionnaire` — Turn an open decision into a Markdown questionnaire.
- `wait-what` — Re-pitch a confusing message in plain English.
- `writing-for-agents` — Writing `SKILL.md`, `AGENTS.md`, and agent docs.

## UI, Motion & Design Engineering (23 — from `emilkowalski/skills`)

- `animate` — Build animations with the right curve, duration, and properties.
- `animate-expo` — Motion, gestures, sheets, and haptics for React Native/Expo.
- `animation-performance` — Fix dropped frames and subtle animation perf issues.
- `animation-vocabulary` — Name effects precisely for better AI output.
- `apple-design` — Apple fluid motion and interface principles for the web.
- `ask-emil` — Router over the UI/animation skills.
- `ask-sonner` — Setup, styling, and fixes for Sonner toasts.
- `break-ui` — Stress-test UI with worst-case data.
- `choreograph` — Coordinate multi-element animations.
- `emil-design-eng` — Core design engineering and animation rules.
- `find-animation-opportunities` — Find where motion genuinely helps (and doesn't).
- `fix-layout-shift` — Diagnose and fix CLS/layout shifts.
- `gestures` — 1:1 drag, swipe, and sheet interactions with momentum.
- `improve-animations` — Audit animations with prioritized fix plans.
- `interrupt-ui` — Make animations cleanly interruptible mid-flight.
- `learn-taste` — Capture design corrections into `DESIGN.md`.
- `mobile-native` — Make web apps feel native on mobile.
- `pick-ui-library` — Choose trusted UI libraries instead of hand-rolling.
- `prototype-ui` — Build multiple UI variants behind a live picker (renamed from `prototype` to avoid colliding with the engineering `prototype` skill).
- `remove-animations` — Strip unnecessary animations.
- `review-animations` — Strict review of animations against craft standards.
- `ui-research` — Research how best products solve a UI problem.
- `write-swift` — Write idiomatic Swift / SwiftUI.

## Standalone References (`.agents/references/`)

- `ui-cheatsheet.md` — Quick UI craft reference.
- `performance-cheatsheet.md` — Quick animation/UI performance reference.
