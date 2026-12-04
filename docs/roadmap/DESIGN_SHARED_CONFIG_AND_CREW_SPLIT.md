# Shared Config Library and crew.py Split — Design Notes

Logged 2026-12-03. Nothing here is started.

## Why

`web/routes/crew.py` (about 260 lines) does several jobs, and its tab
definitions are lists and labels in Python, which `project_rules.md` says
belong in config. `_render_crew_dashboard_html` is at Pylint's limit of 15
local variables.

## Decided

- The shared config helper will be a **small standalone package** in
  `dev-utils`, Unix style: one job, needing only `pyyaml`.

## Order

1. **Query endpoint to `web/routes/query.py`.** Small, no dependency on the
   library, can be done at any time. Moves `run_query` and its `QueryLoader`
   setup; register the router in `app.py`. The URL does not change.
2. **Build the config package in `dev-utils`**, with its own tests and a clean
   Pylint run, then point Curator's `config.py` at it.
3. **Tabs to YAML.** Move `_ROLE_TABS` and `_DEFAULT_TABS` to a file in
   `data/`, loaded with the new package. Curator keeps only the check that each
   tab has `id`, `label` and `template`. Update the comment in
   `_tab_identities.html` that names `_ROLE_TABS`.
4. **Page data to its own module.** `_fetch_lookups`, `_fetch_crew_role_id`
   and `_fetch_research_lookups`, ideally behind one function that gathers the
   page data.

## Config package: starting scope

From item 1 of the dev-utils move list (`curator_dev_utils_move_list.md`, in
the Claude project docs):

- `load_yaml` with one error type
- `deep_merge`
- shipped-default plus user-override resolver, taking the app name and
  defaults file as parameters
- "validate entries, skip bad ones with a warning" helper

## Still open

- Package name.
- Whether a user override should merge lists by `id` instead of replacing the
  whole list.
