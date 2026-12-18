# DocIntel web app

Next.js 16 (App Router) front end for the document intelligence API. See the [project README](../README.md) for the full setup.

```bash
cp .env.example .env.local   # point BACKEND_URL / BACKEND_API_KEY at the API
npm install
npm run dev                  # http://localhost:3000
```

All browser requests go to `/api/proxy/*`, a server route that attaches the API key and forwards only allow-listed paths to the backend. The key never reaches the browser.

## Design system

- **Light, dark and system modes.** Every colour is a CSS variable in `src/app/globals.css`, so the Tailwind tokens (`bg-surface`, `text-ink`, `bg-ok-soft` and the others) switch with the mode. The choice is kept in `localStorage` and applied by a small inline script before first paint, so there is no flash. The switch is at the bottom of the navigation rail; on phones it is in the top bar.
- **Soft tactile surfaces.** Warm paper and ceramic tones on a stone backdrop, with four elevation utilities in `globals.css`: `.surface-sheet` (the rounded canvas a page sits on), `.surface-raised` (cards: light rim top-left, warm shadow bottom-right), `.surface-inset` (recessed wells for inputs, tracks and segmented controls) and `.surface-dark-pill` (matte obsidian navigation and primary buttons). Dark mode uses the same utilities with an anodised-aluminium palette.
- **Navigation.** An obsidian rail on desktop and an obsidian dock on phones. The active item is a raised ivory pill that springs between items (Framer Motion).
- **Components.** Obsidian primary buttons that press in, raised secondary pills, a segmented control whose chosen option pops out of a groove (`Segmented`), recessed progress bars, a count-up figure (`CountUp`), a progress ring (`Ring`) and a donut chart (`Donut`), all in `src/components/ui.tsx`. Motion is short and eased, and switched off under `prefers-reduced-motion`.
- **Knobs.** `--accent` (terracotta) for active and status colour, `--shadow-strength` for how soft or deep every shadow is, and `--frame-pad` for the space around the sheet on desktop.
- **Type.** IBM Plex Sans throughout, with tabular figures so columns of money line up.
