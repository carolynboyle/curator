# Roadmap: size the layout to the screen

Status: idea only (Carolyn, 2026-11-28). Far down the road. Nothing to change today.

## What prompted it

Curator was moved to a portable monitor several inches wider than the MacBook's
screen. After maximizing the browser, the page stayed the same width and left a
lot of empty space on either side of the form. The detail panel (and the tabs
inside it, such as the Records grid) did not grow to use the room.

## What is hard-coded today (as of this note)

- The page container is capped at `max-width: 1200px` (`static/css/layout.css`).
- The detail panel has a fixed `height: 420px` (`static/css/components/detail-panel.css`).
- Grid column widths come from fixed pixel values in `curator.yaml`
  (`link_grid_tabs` columns; the Type column is 70, which truncates its heading).
  Tabulator's own columns are fixed or grow by ratio.

## Direction to consider

- Let the container use a share of the viewport (for example a wider cap, or
  none) instead of one pixel figure, with the option of a "compact / wide"
  setting.
- Size the panel's height from the space left in the window.
- Prefer `grow` (share the remaining space) over fixed `width` for grid columns,
  and keep fixed widths only for narrow, predictable columns (ID, Year).
- Let a user widen a column with the mouse, which Tabulator already does, and
  remember the widths per user (Tabulator can persist them).
- Make the maximum width a **theme or user setting**, so it belongs with
  `TODO_THEMING.md` (themes are the same kind of per-user presentation choice).

## Narrow screens (added 2026-12-09)

This note was first written about wide screens and assumed the existing media
queries covered narrow ones. They do not fully cover the grids: on a phone the
fixed-width columns in the Records grid use up the width, the Subject column
shrinks to almost nothing, and the ⋯ (open) column was clipped at the right
edge, so a record could not be opened.

Quick fix done 2026-12-09: the ⋯ column is pinned to the right edge of the
Records and Searches grids and of the link-grid tabs, the whole cell is the
button, and it shows at full strength on touch screens. The cause is still the
fixed column widths, so the proportional sizing above should be designed with
phones in mind too: fewer fixed pixel widths, and a way to drop low-value
columns (County, Year) on narrow screens.

Also on touch: double-click is unreliable, so nothing should be reachable only
by double-click.

Status column (added 2026-12-09): the Status column in the Records grid is far
wider than its content ("active", "needs_review") and takes space the Subject
column needs. Narrow it first, since it is the cheapest gain on small screens.
Longer term, show Status as a single capital letter (A, N, E...) with a
lookup table supplying the letter and the full word as a tooltip; that belongs
to the prettifying stage.
