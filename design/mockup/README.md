# Sidequest mockup (exported from Claude Design)

Visual source of truth for the app UI. Live version: https://claude.ai/artifact/U3oC34Cob7me4gAEQLeuaG

- One `.dc.html` file per screen. `canvas.json` lists every screen with its title (e.g. "S11 Quest detail").
- `Ticket.dc.html`, `TabBar.dc.html` and `Carousel.dc.html` are shared components. Screens embed them with `<dc-import name="Ticket" q="{{...}}">`.
- Inline `style="…"` values are exact sizes and colors. The `renderVals()` block at the bottom of each file holds the mock data and the interaction state (what each tap does).
- `href="X.dc.html"` shows where each tap navigates. File names match the app screens (Feed, Detail, Why, Post, …).
- Photos in the mockup are CSS-gradient placeholders (`SCENES` in Ticket/Carousel). The real app uses uploaded photos.
- Legacy file names: `DistrictPick` = location permission screen, `Reviews` = Quest logs.
- These files need the Claude Design runtime (`support.js`) to render, so they won't open as-is in a browser. Read them as specs, or open the live link above.
