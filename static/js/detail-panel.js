/**
 * detail-panel.js
 *
 * Handles detail panel interactions:
 * - Opening detail panel for existing records (⋯ button)
 * - Opening detail panel for new records (+ Add button)
 * - Closing panel on × / Alt+X / Escape
 * - Tab switching (Tasks tab loads its list lazily on first activate)
 * - Save (Alt+S) — save and close; for tasks, swap back to project panel
 * - New  (Alt+N) — save current, open a fresh pre-filled form
 * - Discard (Alt+X / Escape) — discard and close; for tasks, swap back to project
 * - Add (Alt+A) — open a new record from anywhere on the page
 * - Alt+T — open/close the floating task-list popup (projects context)
 *
 * Hero image and detail panel occupy the same spot. Opening the panel
 * hides the hero (display:none) and shows the panel (display:flex).
 *
 * Field rendering is fetch-and-swap: opening a record fetches the
 * whole panel body — tab bar, form, everything — from
 * /panel/{entity}/{id} (or /panel/{entity}/new), built by fieldkit from
 * the entity's actual schema, and swaps it into .detail-panel wholesale.
 * There is no client-side knowledge of what fields or tabs any entity
 * has. Adding a new /crew entity requires no JS change; an entity whose
 * routes live elsewhere needs one line in ENTITY_ROUTES.
 *
 * Task full-panel swap: clicking a task in the list (or the popup) replaces
 * the entire panel with the task edit form via fetchAndSwapPanel('tasks', id).
 * Before swapping, openTaskPanel() stores panel.dataset.returnEntity and
 * panel.dataset.returnId so handleSave()/handleDiscard() know to swap back
 * to the project when done (returnToProject()). The Tasks tab is re-activated
 * automatically and its list reloaded after a save.
 */

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

function getPanel() {
  return document.querySelector('#detail-panel-container .detail-panel');
}

/**
 * Return whichever form is currently active.
 * With the full-panel-swap approach, both project and task editing use
 * #detail-form — no special casing needed.
 */
function getForm() {
  return document.getElementById('detail-form');
}

// ---------------------------------------------------------------------------
// Per-tab footer handlers
//
// The footer's Save / New buttons (and Alt+S / Alt+N) normally act on the
// record form. A widget living in a tab can take them over while its tab is
// the active one by registering handlers on its tab pane:
//
//   registerFooterHandlers(pane, {
//     save:         async () => {...},   // Save button / Alt+S
//     new:          () => {...},         // New button / Alt+N / Alt+A
//     canSave:      () => bool,          // optional; false greys out Save
//     isDirty:      () => bool,          // optional; unsaved edits in the tab
//     dirtyMessage: 'text',              // optional; asked before the panel closes
//   });
//
// Exit / × / Esc always close the panel, but ask first if the form or any tab
// has unsaved edits. The handlers live on the pane element, so they disappear
// with it when the panel body is swapped.
// ---------------------------------------------------------------------------

function getActivePane() {
  return getPanel()?.querySelector('.detail-tab-panel.active') ?? null;
}

function activeFooterHandlers() {
  return getActivePane()?._footerHandlers ?? null;
}

/** Grey out the footer Save button when the active tab cannot save right now. */
function syncFooterState() {
  const save = getPanel()?.querySelector('.btn-save');
  if (!save) return;
  const h = activeFooterHandlers();
  save.disabled = Boolean(h?.canSave && !h.canSave());
}

/** The main form's values as one comparable string. */
function formSnapshot(form) {
  return JSON.stringify([...new FormData(form)]);
}

/** Take the form as it stands to be the saved version. */
function markFormSaved() {
  const form = getForm();
  if (form) form._baseline = formSnapshot(form);
}

function isFormDirty() {
  const form = getForm();
  return Boolean(form?._baseline && form._baseline !== formSnapshot(form));
}

/** True if the open panel holds edits that would be lost by leaving it. */
function hasUnsavedEdits() {
  if (!getPanel()?.classList.contains('active')) return false;
  const panes = [...getPanel().querySelectorAll('.detail-tab-panel')];
  return isFormDirty() || panes.some(p => p._footerHandlers?.isDirty?.());
}

/** Ask about unsaved edits before an open panel's body is replaced. */
function mayReplacePanel(ask) {
  if (!ask || !getPanel()?.classList.contains('active')) return true;
  return confirmLeavePanel();
}

/**
 * Tell screen-url.js that what is on screen changed. replace: overwrite the
 * current history entry (an unsaved "new" form should not be returned to).
 */
function announceScreen(detail = {}) {
  document.dispatchEvent(new CustomEvent('curator:screen', { detail }));
}

/**
 * True if saving the record may go ahead: asks when a tab holds unsaved
 * edits of its own, which saving the record would not keep.
 */
function confirmLeaveTabs() {
  const panes = getPanel()?.querySelectorAll('.detail-tab-panel') ?? [];
  for (const pane of panes) {
    const h = pane._footerHandlers;
    if (h?.isDirty?.()) {
      // eslint-disable-next-line no-alert
      return confirm(h.dirtyMessage ||
        'There are changes that have not been saved.\n\nDiscard them and continue?');
    }
  }
  return true;
}

/**
 * True if the panel may be left (closed or replaced). Asks the person when
 * any tab or the form holds unsaved edits.
 */
function confirmLeavePanel() {
  const panes = [...(getPanel()?.querySelectorAll('.detail-tab-panel') ?? [])];
  if (panes.some(p => p._footerHandlers?.isDirty?.())) return confirmLeaveTabs();
  if (isFormDirty()) {
    // eslint-disable-next-line no-alert
    return confirm('There are changes that have not been saved.\n\nDiscard them and continue?');
  }
  return true;
}

export function registerFooterHandlers(pane, handlers) {
  if (!pane) return;
  pane._footerHandlers = handlers;
  syncFooterState();
}

function getHero() {
  return document.querySelector('.crew-header');
}

function getCrewSection() {
  return document.querySelector('.crew-section');
}

function showPanel() {
  const panel   = getPanel();
  const hero    = getHero();
  const section = getCrewSection();
  if (panel)   panel.classList.add('active');
  if (hero)    hero.classList.add('hidden');
  if (section) section.classList.add('panel-open');
}

// The grid row the panel was opened from. The grids are display:none while
// a panel is open, so closing the panel would otherwise leave the page at
// the top instead of where the person was working.
let _originRow = null;

function rememberOriginRow(e) {
  const row = e.target.closest?.('.tabulator-row');
  if (row) _originRow = row;
}

/** Scroll back to the row the panel was opened from (or to the tabs). */
function restoreGridPosition() {
  const row    = _originRow?.isConnected ? _originRow : null;
  const target = row ?? document.querySelector('.crew-section .tabs');
  // Next frame: the grids only get their layout back once panel-open is gone
  requestAnimationFrame(() => {
    target?.scrollIntoView({ block: row ? 'center' : 'start' });
  });
}

function hidePanel(screen) {
  const panel   = getPanel();
  const section = getCrewSection();
  if (panel)   panel.classList.remove('active');
  // The hero (.crew-header) is deliberately NOT restored: it is much taller
  // than the panel, so bringing it back pushed the grid the person came
  // from below the fold. It stays hidden until the page is reloaded.
  if (section) section.classList.remove('panel-open');
  restoreGridPosition();
  announceScreen(screen);
}

function resetToDetailsTab() {
  const panel = getPanel();
  if (!panel) return;
  panel.querySelectorAll('.detail-tab-button').forEach(b => b.classList.remove('active'));
  panel.querySelectorAll('.detail-tab-panel').forEach(p => p.classList.remove('active'));
  const firstBtn   = panel.querySelector('.detail-tab-button');
  const detailsTab = panel.querySelector('.detail-tab-panel[data-tab="details"]');
  if (firstBtn)   firstBtn.classList.add('active');
  if (detailsTab) detailsTab.classList.add('active');
}

/**
 * Activate a named tab inside panel without a user click.
 * Used by returnToProject() to switch to the Tasks tab after task save/discard.
 */
function activateTab(panel, tabName) {
  if (!panel) return;
  panel.querySelectorAll('.detail-tab-button').forEach(b => b.classList.remove('active'));
  panel.querySelectorAll('.detail-tab-panel').forEach(p => p.classList.remove('active'));
  const btn  = panel.querySelector(`.detail-tab-button[data-tab="${tabName}"]`);
  const pane = panel.querySelector(`.detail-tab-panel[data-tab="${tabName}"]`);
  if (btn)  btn.classList.add('active');
  if (pane) pane.classList.add('active');
}

/**
 * Bring the panel into view and put the cursor in the form.
 *
 * The panel renders below its grid, so on a long list (the seanchaí
 * ledger) opening it used to give no visible feedback. This scrolls the
 * panel to the top of the viewport, then focuses the Name field if the
 * entity has one (projects, contacts — unchanged behaviour), otherwise
 * the first field the user can actually type in (skips hidden and
 * read-only inputs, e.g. seanchaí's auto-assigned Record ID).
 */
function focusFirstField() {
  const panel = getPanel();
  if (panel) {
    // The navbar is sticky, so a plain block:'start' scroll parks the top
    // of the panel underneath it. Leave room for the bar's actual height.
    const navbar = document.querySelector('.navbar');
    panel.style.scrollMarginTop = `${(navbar?.offsetHeight ?? 0) + 8}px`;
    panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  const form = getForm();
  if (!form) return;

  const target = form.querySelector('#detail-name') ?? form.querySelector(
    'input:not([type=hidden]):not([readonly]), select, textarea:not([readonly])'
  );
  if (!target) return;

  target.focus({ preventScroll: true });
  if (typeof target.select === 'function' && target.tagName !== 'SELECT') target.select();
}

/**
 * Escape text for safe innerHTML insertion.
 */
function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ---------------------------------------------------------------------------
// Breadcrumb
// ---------------------------------------------------------------------------

/**
 * Entity key → display section label.
 * Entries with › are pre-composed (JS only appends the record label).
 * The task entry is plain "Tasks" — openTaskPanel() prepends the project
 * name separately via _bcProjectName when drilling in from a project panel.
 */
const CRUMB_SECTION = {
  projects:      'Projects',
  contacts:      'Contacts',
  organizations: 'Organizations',
  tasks:         'Tasks',
  records:       'Seanchaí › Records',
  searches:      'Seanchaí › Searches',
};

/**
 * Project name captured just before openTaskPanel() replaces the panel.
 * Lets task breadcrumbs read "FamilySearch Research › Tasks › …".
 * Cleared by returnToProject(), openDetailPanel(), openNewRecordPanel().
 */
let _bcProjectName = null;

/**
 * Update the breadcrumb span in the currently rendered form-actions bar.
 *
 * Reads data-bc-entity and data-bc-label written by _form_actions.html,
 * maps entity → section label via CRUMB_SECTION, prepends the stored
 * project name for task panels, truncates long labels, and sets the
 * textContent of the always-present .form-breadcrumb span.
 *
 * Safe to call after every fetchAndSwapPanel(); silently does nothing
 * when no .form-actions bar is in the DOM.
 */
function updateBreadcrumb() {
  const bar = document.querySelector('.form-actions');
  if (!bar) return;

  const entity = bar.dataset.bcEntity || '';
  const label  = (bar.dataset.bcLabel || '').trim();

  let section = CRUMB_SECTION[entity]
    ?? (entity ? entity[0].toUpperCase() + entity.slice(1) : '');

  // Task panels: prepend the project name captured in openTaskPanel()
  if (entity === 'tasks' && _bcProjectName) {
    section = _bcProjectName + ' › ' + section;
  }

  const MAX     = 40;
  const display = label.length > MAX ? label.slice(0, MAX - 1) + '…' : label;
  const crumb   = section + ' › ' + (display || 'New');

  const span = bar.querySelector('.form-breadcrumb');
  if (span) span.textContent = crumb;
}

/**
 * Fetch the full panel body HTML for one entity + record (or 'new')
 * and swap it into .detail-panel — tab bar, form, everything. Swapping
 * the whole thing (not just the field inputs) is what lets opening a
 * different entity show the *right* tab set (e.g. contacts' Emails/
 * Phones/URLs/Organizations, not projects' Tasks/Links/Contacts left
 * over from whatever entity the page originally rendered with).
 *
 * After swapping innerHTML, any <script> tags in the fetched HTML are
 * re-created as new DOM elements — this is required because innerHTML
 * assignment does not execute embedded scripts. Replacing a script node
 * with a new one of the same content causes the browser to run it.
 *
 * Returns true on success, false on failure (network error, 404 —
 * caller decides whether to proceed with showing the panel).
 *
 * `params` (optional) become query parameters; /panel/{entity}/new
 * forwards them into the blank record, pre-filling matching fields.
 */
async function fetchAndSwapPanel(entity, recordIdOrNew, params = {}) {
  const panel = getPanel();
  if (!panel) return false;

  const clean = Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')
  );
  const qs = new URLSearchParams(clean).toString();

  try {
    const res = await fetch(`/panel/${entity}/${recordIdOrNew}${qs ? '?' + qs : ''}`);
    if (!res.ok) throw new Error(`Fetch failed: ${res.status}`);
    panel.innerHTML = await res.text();
    markFormSaved();

    // Re-execute any <script> tags injected via innerHTML (they don't run
    // automatically). Replacing each old node with a fresh script element
    // causes the browser to parse and execute it, including type="module".
    panel.querySelectorAll('script').forEach(oldScript => {
      const newScript = document.createElement('script');
      [...oldScript.attributes].forEach(attr =>
        newScript.setAttribute(attr.name, attr.value)
      );
      newScript.textContent = oldScript.textContent;
      oldScript.replaceWith(newScript);
    });

    updateBreadcrumb();
    return true;
  } catch (err) {
    console.error('Could not fetch panel content:', err);
    return false;
  }
}

// ---------------------------------------------------------------------------
// Task list rendering
// ---------------------------------------------------------------------------

/**
 * Fetch the task list for a project and render it as a <ul> listbox
 * inside `container`. Called lazily when the Tasks tab is first activated,
 * or by returnToProject() after a task save to show the refreshed list.
 *
 * Handles both a raw JSON array response and `{data: [...]}` / `{records: [...]}`.
 */
export async function loadTaskList(projectId, container) {
  if (!container || !projectId) return;
  container.innerHTML = '<p class="task-list-empty">Loading…</p>';

  try {
    const res = await fetch(
      `/api/query/tasks/for_project?params=${encodeURIComponent(projectId)}`
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const tasks = Array.isArray(data) ? data : (data.data ?? data.records ?? []);

    if (tasks.length === 0) {
      container.innerHTML = '<p class="task-list-empty">No tasks yet.</p>';
      return;
    }

    const ul = document.createElement('ul');
    ul.className = 'task-list';

    tasks.forEach(task => {
      const li = document.createElement('li');
      li.className = 'task-list-item';
      li.dataset.id = task.id;
      li.innerHTML = `
        <span class="task-description" title="${escapeHtml(task.description)}">${escapeHtml(task.description || '(no description)')}</span>
        <span class="task-badges">
          ${task.status   ? `<span class="task-badge">${escapeHtml(task.status)}</span>`   : ''}
          ${task.priority ? `<span class="task-badge">${escapeHtml(task.priority)}</span>` : ''}
        </span>
      `;
      li.addEventListener('click', () => openTaskPanel(task.id, projectId));
      ul.appendChild(li);
    });

    container.innerHTML = '';
    container.appendChild(ul);
  } catch (err) {
    console.error('Could not load task list:', err);
    container.innerHTML = '<p class="task-list-empty">Could not load tasks.</p>';
  }
}

// ---------------------------------------------------------------------------
// Task panel swap (full panel → task form → back)
// ---------------------------------------------------------------------------

/**
 * Replace the entire panel body with a task's edit form (full panel swap).
 *
 * Before swapping, stores returnEntity/returnId on the panel so that
 * handleSave() and handleDiscard() know to swap back to the project when done.
 *
 * taskIdOrNew — numeric task id, or the string 'new'
 * projectId   — the project this task belongs to
 */
async function openTaskPanel(taskIdOrNew, projectId, { ask = true } = {}) {
  const panel = getPanel();
  if (!panel || !mayReplacePanel(ask)) return;

  // Store return context before the swap overwrites panel HTML
  panel.dataset.returnEntity = 'projects';
  panel.dataset.returnId     = String(projectId);

  // Capture project name for task breadcrumb ("Project Name › Tasks › …").
  // The current form-actions bar (project panel) holds it as data-bc-label.
  const currentBar = document.querySelector('.form-actions');
  _bcProjectName   = currentBar?.dataset.bcLabel?.trim() || null;

  const params = (taskIdOrNew === 'new' && projectId) ? { project_id: projectId } : {};
  const ok = await fetchAndSwapPanel('tasks', taskIdOrNew, params);
  if (!ok) return;

  panel.dataset.entity = 'tasks';
  panel.dataset.id     = taskIdOrNew === 'new' ? '' : String(taskIdOrNew);

  closeTaskPopup();
  focusFirstField();
  announceScreen();
}

/**
 * Swap the panel back to the project after a task save or discard.
 *
 * forceReload: true  — always reload the task list (after a save)
 *              false — reload only if the list hasn't been fetched yet
 */
async function returnToProject(entity, id, { forceReload = true, replace = false } = {}) {
  const panel = getPanel();
  if (!panel) return;

  const ok = await fetchAndSwapPanel(entity, id);
  if (!ok) return;

  _bcProjectName = null;   // task drill-in context no longer applies

  panel.dataset.entity = entity;
  panel.dataset.id     = String(id);
  delete panel.dataset.returnEntity;
  delete panel.dataset.returnId;

  activateTab(panel, 'tasks');

  // Reload the task list so it reflects any changes made
  const tasksPane     = panel.querySelector('.detail-tab-panel[data-tab="tasks"]');
  const listContainer = tasksPane?.querySelector('.task-list-container');
  if (listContainer && (forceReload || !listContainer.querySelector('ul'))) {
    loadTaskList(id, listContainer);
  }
  announceScreen({ replace });
}

// ---------------------------------------------------------------------------
// Floating task popup
// ---------------------------------------------------------------------------

/** Active document-level click handler — stored so closeTaskPopup can remove it. */
let _popupClickHandler = null;

function _removePopupClickHandler() {
  if (_popupClickHandler) {
    document.removeEventListener('click', _popupClickHandler, true);
    _popupClickHandler = null;
  }
}

/**
 * Open (or toggle closed) the floating task-list popup anchored inside the panel.
 * Alt+T and the "↗ Tasks" button in the tab bar both call this.
 */
function openTaskPopup(projectId) {
  // Toggle: if already open, close it
  if (document.getElementById('task-popup')) { closeTaskPopup(); return; }

  const panel = getPanel();
  if (!panel) return;

  const popup = document.createElement('div');
  popup.id        = 'task-popup';
  popup.className = 'task-popup';
  popup.innerHTML = `
    <div class="task-popup-header">
      <span class="task-popup-title">Tasks</span>
      <button type="button" class="task-popup-add">+ New Task</button>
    </div>
    <div class="task-popup-body"></div>
  `;
  panel.appendChild(popup);

  popup.querySelector('.task-popup-add').addEventListener('click', (e) => {
    e.stopPropagation();
    openTaskPanel('new', projectId);
  });

  loadTaskList(projectId, popup.querySelector('.task-popup-body'));

  // Close on any click outside the popup or its trigger button
  _popupClickHandler = (e) => {
    const p       = document.getElementById('task-popup');
    const trigger = document.querySelector('.task-popup-trigger');
    if (!p) { _removePopupClickHandler(); return; }
    if (!p.contains(e.target) && !(trigger && trigger.contains(e.target))) {
      closeTaskPopup();
    }
  };
  // Defer so the click that opened the popup doesn't immediately close it
  setTimeout(() => document.addEventListener('click', _popupClickHandler, true), 0);
}

function closeTaskPopup() {
  document.getElementById('task-popup')?.remove();
  _removePopupClickHandler();
}

// ---------------------------------------------------------------------------
// Per-entity routing
//
// Most entities live under /crew/{entity}/... and the projects grid is
// the one to refresh after a save. Entities that live elsewhere (the
// seanchaí ledger) are listed here with their own save base URL and the
// window-level refresh hook their grid registers. Anything not listed
// falls back to the /crew default, so existing entities are unaffected.
// ---------------------------------------------------------------------------

//
// "update" is an optional window-level hook that takes the saved record and
// updates (or adds) just that row in place. When an entity has one, saving
// no longer reloads the whole grid, so the person keeps their filter, sort
// and scroll position. Entities without one fall back to "refresh".
const ENTITY_ROUTES = {
  records:  { base: '/seanchai/records',  refresh: '_refreshRecordsGrid',
              update: '_updateRecordsRow' },
  searches: { base: '/seanchai/searches', refresh: '_refreshSearchesGrid',
              update: '_updateSearchesRow' },
  tasks:    { base: '/crew/tasks',        refresh: null }, // handled by returnToProject
};

function saveBaseFor(entity) {
  return ENTITY_ROUTES[entity]?.base ?? `/crew/${entity}`;
}

function refreshGridFor(entity) {
  const hook = ENTITY_ROUTES[entity]?.refresh ?? '_refreshProjectsGrid';
  if (hook && typeof window[hook] === 'function') window[hook]();
}

/** Put a just-saved record into its grid: in place if the grid can, else reload. */
function applySavedToGrid(entity, saved) {
  const hook = ENTITY_ROUTES[entity]?.update;
  if (hook && typeof window[hook] === 'function') {
    window[hook](saved);
    return;
  }
  refreshGridFor(entity);
}

// ---------------------------------------------------------------------------
// Save to server
// Returns the saved record on success, null on failure.
// ---------------------------------------------------------------------------

// Guard against double-saves from rapid clicks or accesskey + click firing together
let _saving = false;

async function saveForm() {
  const form = getForm();
  if (!form) return null;

  const entity   = form.dataset.entity;
  const recordId = form.dataset.id;
  const isNew    = !recordId;

  const formData = new FormData(form);
  const data     = Object.fromEntries(formData);

  const base = saveBaseFor(entity);
  const url  = isNew
    ? `${base}/save`
    : `${base}/${recordId}/save`;

  try {
    const res  = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    const body = await res.json();

    // FOUND BUG (fixed here): this used to check res.ok, but crew.py's
    // proc-backed save routes return failures as {"success": false,
    // "message": "...", "data": ...} at HTTP 200 — not a non-2xx status.
    // res.ok was always true, so a rejected save (duplicate name, etc.)
    // was silently treated as successful: form.dataset.id got set to
    // undefined (saved.id on a failure body), and the caller proceeded
    // as if the record had saved. The only reliable check is
    // body.success !== false, matching datasheet.js's saveRow().
    if (body.success === false) {
      alert(body.message || 'Save failed');
      return null;
    }

    // Update form id to the newly saved record's id
    form.dataset.id = body.id;
    markFormSaved();
    const panel = getPanel();
    if (panel) panel.dataset.id = body.id;
    return body;
  } catch (err) {
    console.error('Save error:', err);
    alert('Save error: ' + err.message);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Button handlers
// ---------------------------------------------------------------------------

async function handleSave() {
  // A tab with its own Save (Documents) takes over while it is active
  const tab = activeFooterHandlers();
  if (tab?.save) {
    if (tab.canSave && !tab.canSave()) return;
    await tab.save();
    return;
  }
  // Saving the record closes the panel, which would drop edits in other tabs
  if (!confirmLeaveTabs()) return;

  if (_saving) return;
  _saving = true;
  try {
    const form   = getForm();
    const isTask = form?.dataset.entity === 'tasks';
    const panel  = getPanel();
    const wasNew = !form?.dataset.id;

    const saved = await saveForm();
    if (!saved) return;

    if (isTask) {
      const returnEntity = panel?.dataset.returnEntity;
      const returnId     = panel?.dataset.returnId;
      if (returnEntity && returnId) {
        // Swap back to project and show refreshed task list
        await returnToProject(returnEntity, returnId, { forceReload: true, replace: wasNew });
      } else {
        // Standalone task (no return context) — just close
        hidePanel({ replace: wasNew });
      }
    } else {
      applySavedToGrid(form?.dataset.entity, saved);
      hidePanel({ replace: wasNew });
    }
  } finally {
    _saving = false;
  }
}

async function handleNew() {
  // A tab with its own New (Documents) takes over while it is active
  const tab = activeFooterHandlers();
  if (tab?.new) {
    tab.new();
    return;
  }
  // Save-and-new replaces the panel body, which would drop edits in other tabs
  if (!confirmLeaveTabs()) return;

  if (_saving) return;
  _saving = true;
  try {
    const form   = getForm();
    const isTask = form?.dataset.entity === 'tasks';
    const panel  = getPanel();

    const saved = await saveForm();
    if (!saved) return;

    if (isTask) {
      // Save task, then open a blank new task form for the same project
      const projectId = panel?.dataset.returnId ?? '';
      await openTaskPanel('new', projectId, { ask: false });
    } else {
      const entity = form?.dataset.entity;
      // Re-open a fresh blank panel rather than clearing inputs in place, so
      // the page's defaults (e.g. the dashboard's crew role on a new
      // project) are pre-filled again instead of being blanked.
      await openNewRecordPanel(entity, {}, { ask: false });
      applySavedToGrid(entity, saved);
    }
  } finally {
    _saving = false;
  }
}

async function handleDiscard() {
  if (!confirmLeavePanel()) return;

  const form   = getForm();
  const isTask = form?.dataset.entity === 'tasks';
  const panel  = getPanel();

  if (isTask) {
    const returnEntity = panel?.dataset.returnEntity;
    const returnId     = panel?.dataset.returnId;
    if (returnEntity && returnId) {
      // Swap back to project — nothing was saved, so no need to force-reload
      // the list (but do load it lazily if it hasn't appeared yet)
      await returnToProject(returnEntity, returnId, { forceReload: false });
      return;
    }
  }

  closeTaskPopup();
  hidePanel();
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/**
 * Open detail panel for an existing record.
 * Fetches the whole panel body from /panel/{entity}/{id} and swaps it
 * in wholesale — tab bar included — rather than fetching JSON and
 * manually populating known field names.
 */
export async function openDetailPanel(entity, recordId, { ask = true } = {}) {
  const panel = getPanel();
  if (!panel || !mayReplacePanel(ask)) return false;

  if (entity !== 'tasks') _bcProjectName = null;

  const ok = await fetchAndSwapPanel(entity, recordId);
  if (!ok) return false;

  panel.dataset.entity = entity;
  panel.dataset.id     = recordId;
  delete panel.dataset.returnEntity;
  delete panel.dataset.returnId;

  const form = getForm();
  if (form) {
    form.dataset.entity = entity;
    form.dataset.id     = recordId;
  }

  resetToDetailsTab();
  showPanel();
  focusFirstField();
  announceScreen();
  return true;
}

/**
 * Open detail panel in new-record mode.
 * Fetches the whole panel body from /panel/{entity}/new (empty values)
 * and swaps it in. Save will POST to {base}/save — /crew/{entity} by
 * default, or the entity's entry in ENTITY_ROUTES.
 *
 * Pre-fill: the page may set window.newRecordDefaults[entity] (crew.html
 * sets projects.crew_role_id to the dashboard's role); `params` passed
 * here override those.
 */
export async function openNewRecordPanel(entity, params = {}, { ask = true } = {}) {
  const panel = getPanel();
  if (!panel || !mayReplacePanel(ask)) return;

  if (entity !== 'tasks') _bcProjectName = null;

  const defaults = window.newRecordDefaults?.[entity] ?? {};
  const ok = await fetchAndSwapPanel(entity, 'new', { ...defaults, ...params });
  if (!ok) return;

  _originRow = null;   // nothing to scroll back to; the new row is added at the top

  panel.dataset.entity = entity;
  panel.dataset.id     = '';
  delete panel.dataset.returnEntity;
  delete panel.dataset.returnId;

  const form = getForm();
  if (form) {
    form.dataset.entity = entity;
    form.dataset.id     = '';
  }

  resetToDetailsTab();
  showPanel();
  focusFirstField();
  announceScreen();
}

/**
 * Close the detail panel (the hero image stays hidden — see hidePanel()).
 */
export function closeDetailPanel() {
  closeTaskPopup();
  hidePanel();
}

// ---------------------------------------------------------------------------
// Init — wire up all event listeners
// ---------------------------------------------------------------------------

export function initDetailPanel() {
  // Remember which grid row a panel is opened from (capture phase, so this
  // runs before the cell's own click handler opens the panel)
  document.addEventListener('click', rememberOriginRow, true);

  // Tab switching + lazy task list loading
  document.addEventListener('click', (e) => {
    if (e.target.classList.contains('detail-tab-button')) {
      const panel = e.target.closest('.detail-panel');
      if (!panel) return;
      const targetTab = e.target.dataset.tab;
      panel.querySelectorAll('.detail-tab-button').forEach(b => b.classList.remove('active'));
      panel.querySelectorAll('.detail-tab-panel').forEach(p => p.classList.remove('active'));
      e.target.classList.add('active');
      const tabPanel = panel.querySelector(`.detail-tab-panel[data-tab="${targetTab}"]`);
      if (tabPanel) {
        tabPanel.classList.add('active');
        syncFooterState();

        // Lazy-load task list on first visit to the Tasks tab
        if (targetTab === 'tasks') {
          const listContainer = tabPanel.querySelector('.task-list-container');
          const projectId     = listContainer?.dataset.projectId;
          if (listContainer && projectId) loadTaskList(projectId, listContainer);
        }

        // Tabulator initialises while the tab has display:none, so it measures
        // 0px height and renders nothing. Force a redraw once the tab is visible
        // and the browser has laid it out (setTimeout defers past the paint).
        tabPanel.querySelectorAll('[id$="-datasheet"]').forEach(el => {
          const tabu = window[`tabulator_${el.id}`];
          if (tabu && typeof tabu.redraw === 'function') {
            setTimeout(() => tabu.redraw(true), 0);
          }
        });
        announceScreen();
      }
    }

    // Floating task-list popup toggle
    if (e.target.classList.contains('task-popup-trigger')) {
      const _panel = getPanel();
      const projectId = e.target.dataset.projectId
        || (_panel?.dataset.entity === 'tasks' ? _panel?.dataset.returnId : _panel?.dataset.id);
      if (projectId) openTaskPopup(projectId);
      return;
    }

    if (e.target.classList.contains('detail-close-button')) handleDiscard();

    // btn-save is type="submit" with form="detail-form" so clicking it also
    // triggers native form submission. Without preventDefault here, the
    // browser's native GET-to-current-URL submission races the fetch() in
    // handleSave() and wins, since nothing else stops it.
    //
    // closest() rather than e.target: the labels underline their accelerator
    // letter in a <u>, and a click landing on that letter has the <u> as its
    // target, not the button.
    if (e.target.closest('.btn-save')) {
      e.preventDefault();
      handleSave();
    }
    if (e.target.closest('.btn-new'))     handleNew();
    if (e.target.closest('.btn-discard')) handleDiscard();
  });

  // Keyboard shortcuts
  //
  // Alt+letter shortcuts match on e.code (the physical key), not e.key
  // (the character produced). On macOS, Option+S produces "ß", Option+N
  // a dead key, Option+A "å", etc., so e.key === 's' never matched there.
  document.addEventListener('keydown', (e) => {
    const panel     = getPanel();
    const panelOpen = panel?.classList.contains('active');

    // Alt+A — Add new record, from anywhere on the page.
    // Panel closed: clicks whichever "+ Add" button is currently visible
    // (so on the seanchaí page it follows the active Records/Searches tab).
    // Panel open: same as Alt+N — save the current record, then new.
    if (e.altKey && e.code === 'KeyA') {
      e.preventDefault();
      if (panelOpen) { handleNew(); return; }
      const addBtn = [...document.querySelectorAll('.add-icon')]
        .find(b => b.offsetParent !== null);
      if (addBtn) addBtn.click();
      return;
    }

    if (!panelOpen) return;

    // Alt+S — Save and close (or save task and return to project)
    if (e.altKey && e.code === 'KeyS') { e.preventDefault(); handleSave(); return; }
    // Alt+N — Save and new
    if (e.altKey && e.code === 'KeyN') { e.preventDefault(); handleNew(); return; }

    // Alt+T — Toggle floating task popup (projects context, or while editing a task)
    if (e.altKey && e.code === 'KeyT') {
      e.preventDefault();
      const projectId = panel?.dataset.entity === 'tasks'
        ? panel?.dataset.returnId
        : panel?.dataset.id;
      if (projectId) openTaskPopup(projectId);
      return;
    }

    // Alt+X or Escape — Discard; if popup open, close popup first
    if ((e.altKey && e.code === 'KeyX') || e.key === 'Escape') {
      e.preventDefault();
      if (document.getElementById('task-popup')) { closeTaskPopup(); return; }
      handleDiscard();
    }
  });

  // Leaving the page (Home, reload, closing the tab) with unsaved edits
  window.addEventListener('beforeunload', (e) => {
    if (!hasUnsavedEdits()) return;
    e.preventDefault();
    e.returnValue = '';
  });

  // Safety net: catch any native form submission (e.g. pressing Enter in a
  // text input, which submits the nearest form by default browser behavior)
  // that isn't already intercepted by the btn-save click handler above.
  // Without this, Enter-to-submit falls back to a GET on the current URL
  // with form fields as query params.
  document.addEventListener('submit', (e) => {
    if (e.target.id === 'detail-form') {
      e.preventDefault();
      handleSave();
    }
  });
}

// ---------------------------------------------------------------------------
// Expose for non-module scripts (e.g. _projects_table.html, inline scripts)
// ---------------------------------------------------------------------------
window.openDetailPanel    = openDetailPanel;
window.openNewRecordPanel = openNewRecordPanel;
window.closeDetailPanel   = closeDetailPanel;
window.openTaskPanel      = openTaskPanel;
window.loadTaskList       = loadTaskList;
window.registerFooterHandlers = registerFooterHandlers;
window.syncFooterState        = syncFooterState;
window.confirmLeavePanel      = confirmLeavePanel;

// Initialize
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initDetailPanel);
} else {
  initDetailPanel();
}
