# 0023. UI rules: no horizontal scroll, lists become cards

Status: accepted

## Decision

- Never horizontal scrolling on a phone. Below 768 px tables turn into cards
  showing two columns; tapping one opens a centered card with every field.
  This is done once, in a component in the app shell, without touching each
  page.
- Pop-ups never scroll and freeze the page behind them; dropdowns open as a
  bottom sheet on phones.
- Fields are 16 px on phones so iOS does not zoom, and double-tap zoom is
  disabled where it made buttons jump.
- Colors are never the only signal: changes always carry an arrow and a
  sign. Charts are green, the rest of the UI is black and white.
- No component library: Tailwind and a few shared classes.
