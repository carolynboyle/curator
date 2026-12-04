# TODO: unit tests for the browser JavaScript

Noted 2026-12-04. `project_rules.md` requires unit tests, but Curator has no
setup for testing JavaScript, so `static/js/` is untested. Back/Forward
navigation (`screen-url.js`) and the unsaved-changes warning
(`detail-panel.js`) shipped with deploy-checklist steps instead (section 9 of
`tests/DEPLOY_CHECKLIST.md`), as an agreed exception.

Why it matters: this grows in importance as Curator is adapted for new
business roles, when a change for one role can break screens for another.

To decide:

- Test runner, run inside the Docker test image so nothing is installed
  globally, and from the same `scripts/check.sh` and GitHub Actions run.
- First targets: the pure functions in `screen-url.js` (`parseScreen`,
  `screenUrl`, `sameScreen`), then panel open, close and dirty-check flows,
  which need a browser or a simulated page.
