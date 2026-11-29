# Link-grid widget (a search's Records tab)

Status: built 2026-11-28 on branch `record-documents`; not yet tried live.

## What it is

A detail-panel tab showing a **sortable grid** of the items linked to the open
record. First use: a search's **Records** tab (which ledger records a search
turned up). It sits beside the list-and-edit widget (`list_edit_widget_design.md`):
that one is for a handful of child items edited one at a time; this one is for
a longer list you compare across columns.

Data: `seanchai.search_records` (steward `10n_seanchai_search_records.sql`),
many-to-many between searches and records, one optional note per link.

## How it behaves

- Columns: Record, Type, Subject, Year, County, Status, Note. Click a heading to
  sort; each column has a filter box.
- **Add**: type an ID or part of the subject in the picker, choose a match
  (mouse, or arrow keys and Enter), optionally type a note, press Add. Records
  already linked are not offered. The picker holds the full record list in the
  page (fetched on first focus) and filters it in the browser.
- **Note**: click the Note cell and type; saved when you leave the cell.
- **Open**: double-click any other cell to open that record's panel.
- **Remove**: the x button, with a confirm. Removes the link only, never the record.
- New searches have no Records tab until saved (a link needs the search's id).
- Footer Save/New keep acting on the main form.

## Where things live

| Piece | File |
|---|---|
| Tab definitions (URLs, columns, picker fields) | `curator.yaml` `link_grid_tabs:` |
| Reads and checks the definitions | `src/curator/link_grid.py` |
| Markup | `templates/partials/_link_grid.html` |
| Behaviour | `static/js/link-grid.js` |
| Layout (theme variables only) | `static/css/components/link-grid.css` |
| Endpoints | `src/curator/web/routes/search_records.py` |
| Database | steward `10n`: `list_search_records`, `list_record_searches`, `save_search_record`, `delete_search_record` |

A second use needs only a new entry under `link_grid_tabs:` and the matching
endpoints; no JS or template change.

## Known limits / follow-ups

- Tested in a browser only against a stand-in for Tabulator (the library could
  not be downloaded in the build sandbox). Real header sorting, header filters,
  the cell editor and column layout need a first look on the VPS.
- The picker loads every record into the page. Fine for hundreds; revisit with
  a server-side search if the ledger grows into the thousands.
- Status shows the raw value (e.g. `needs_review`).
- "Found by searches" on the record form: the database call and route
  (`/seanchai/records/{id}/searches`) exist; no tab yet.
- No permission checks (see the Captain-role work in `TODO_FAMILY_ACCESS.md`).
