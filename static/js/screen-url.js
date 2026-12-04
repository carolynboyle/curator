/**
 * screen-url.js
 *
 * Keeps the address bar and the dashboard screen in step, so the browser's
 * Back and Forward buttons move between screens and a copied link reopens
 * the screen it was copied from.
 *
 * A screen is described by these query parameters (alongside role=):
 *
 *   tab    dashboard tab                       tab=records
 *   open   entity shown in the detail panel    open=projects
 *   id     its record id, or "new"             id=12
 *   panel  tab inside the panel                panel=tasks  (omitted: Details)
 *   from   a task's project id                 from=12
 *
 * Two directions:
 *   screen -> address  A "curator:screen" event (sent by detail-panel.js and
 *                      by the dashboard tabs here) reads what is on screen
 *                      and adds a history entry if it differs from the URL.
 *   address -> screen  Back, Forward and page load read the URL and draw it.
 *
 * Does nothing on pages without a crew dashboard.
 */

const PARAMS = ['tab', 'open', 'id', 'panel', 'from'];
const SAFE_VALUE = /^[A-Za-z0-9_-]+$/;
const DEFAULT_PANEL = 'details';

// -- Address <-> screen description ------------------------------------------

/** The screen a query string describes. Unusable values are dropped. */
export function parseScreen(search) {
  const query = new URLSearchParams(search);
  const screen = {};
  PARAMS.forEach(name => {
    const value = query.get(name);
    if (value && SAFE_VALUE.test(value)) screen[name] = value;
  });
  if (!screen.open || !screen.id) {
    delete screen.open;
    delete screen.id;
    delete screen.panel;
    delete screen.from;
  }
  return screen;
}

/** The same address with its screen parameters replaced by `screen`'s. */
export function screenUrl(href, screen) {
  const url = new URL(href);
  PARAMS.forEach(name => {
    url.searchParams.delete(name);
    if (screen[name]) url.searchParams.set(name, screen[name]);
  });
  return url;
}

/** True if two descriptions mean the same screen. */
export function sameScreen(a, b, defaultTab) {
  const full = s => ({ tab: defaultTab, panel: DEFAULT_PANEL, ...s });
  const x = full(a);
  const y = full(b);
  return PARAMS.every(name => (x[name] ?? '') === (y[name] ?? ''));
}

// -- Reading the page ---------------------------------------------------------

const tabButtons = () => [...document.querySelectorAll('.tab-btn')];
const tabName = btn => btn.dataset.tab.replace(/^tab-/, '');
const defaultTab = () => (tabButtons()[0] ? tabName(tabButtons()[0]) : '');
const openPanel = () =>
  document.querySelector('#detail-panel-container .detail-panel.active');

/** The description of what is on screen now. */
function readScreen() {
  const screen = {};
  const tab = tabButtons().find(b => b.classList.contains('active'));
  if (tab) screen.tab = tabName(tab);

  const panel = openPanel();
  if (!panel || !panel.dataset.entity) return screen;

  screen.open = panel.dataset.entity;
  screen.id = panel.dataset.id || 'new';
  const panelTab = panel.querySelector('.detail-tab-button.active')?.dataset.tab;
  if (panelTab && panelTab !== DEFAULT_PANEL) screen.panel = panelTab;
  if (screen.open === 'tasks' && panel.dataset.returnId) {
    screen.from = panel.dataset.returnId;
  }
  return screen;
}

// -- History ------------------------------------------------------------------

let shownIndex = 0;      // position of the entry the page is showing
let drawing = false;     // true while drawing from the URL: add no entries
let undoingMove = false; // true while reversing a Back/Forward the person refused

function writeScreen({ replace = false } = {}) {
  const screen = readScreen();
  if (!replace &&
      sameScreen(screen, parseScreen(window.location.search), defaultTab())) {
    return;
  }
  if (!replace) shownIndex += 1;
  const method = replace ? 'replaceState' : 'pushState';
  history[method]({ curatorIndex: shownIndex }, '',
                  screenUrl(window.location.href, screen));
}

// -- Drawing a screen ---------------------------------------------------------

function showDashboardTab(button) {
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  tabButtons().forEach(b => b.classList.remove('active'));
  document.getElementById(button.dataset.tab).classList.add('active');
  button.classList.add('active');
}

/** True if the open panel already shows the record `screen` names. */
function showsRecord(screen) {
  const now = readScreen();
  return now.open === screen.open && now.id === screen.id;
}

async function openRecord(screen) {
  const { open, id, from } = screen;
  const quiet = { ask: false }; // drawScreen() has already asked

  if (open === 'tasks' && from) {
    // A task sits "inside" its project: Save and Exit return there
    if (!showsRecord({ open: 'projects', id: from })) {
      if (!await window.openDetailPanel('projects', from, quiet)) return;
    }
    await window.openTaskPanel(id, from, quiet);
  } else if (id === 'new') {
    await window.openNewRecordPanel(open, {}, quiet);
  } else {
    await window.openDetailPanel(open, id, quiet);
  }
}

/** Click the panel tab `screen` names, so it loads as it would for a person. */
function showPanelTab(screen) {
  const name = screen.panel ?? DEFAULT_PANEL;
  const button = openPanel()?.querySelector(`.detail-tab-button[data-tab="${name}"]`);
  if (button && !button.classList.contains('active')) button.click();
}

/**
 * Draw the screen the URL describes. Returns false, changing nothing, if
 * the person chose to keep unsaved edits.
 */
async function drawScreen(screen) {
  const leaving = openPanel() && !(screen.open && showsRecord(screen));
  if (leaving && !window.confirmLeavePanel()) return false;

  drawing = true;
  try {
    const wanted = screen.tab ?? defaultTab();
    const button = tabButtons().find(b => tabName(b) === wanted);
    if (button && !button.classList.contains('active')) button.click();

    if (!screen.open) {
      if (openPanel()) window.closeDetailPanel();
      return true;
    }
    if (leaving) window.closeDetailPanel(); // a record that fails to load shows nothing
    if (!showsRecord(screen)) await openRecord(screen);
    if (showsRecord(screen)) showPanelTab(screen);
    return true;
  } finally {
    drawing = false;
  }
}

async function onPopState(event) {
  const index = event.state?.curatorIndex ?? 0;
  if (undoingMove) {
    undoingMove = false;
    return;
  }
  const target = parseScreen(window.location.search);
  // Saving a new record can leave two entries for one screen: step past the
  // repeat, so Back never appears to do nothing.
  if (index !== shownIndex && sameScreen(target, readScreen(), defaultTab())) {
    const step = Math.sign(index - shownIndex);
    shownIndex = index;
    history.go(step);
    return;
  }
  const drawn = await drawScreen(target);
  if (drawn) {
    shownIndex = index;
  } else if (index !== shownIndex) {
    undoingMove = true;
    history.go(shownIndex - index);
  }
}

// -- Init ---------------------------------------------------------------------

function init() {
  if (!tabButtons().length) return;

  tabButtons().forEach(btn => {
    btn.addEventListener('click', () => {
      showDashboardTab(btn);
      if (!drawing) writeScreen();
    });
  });

  document.addEventListener('curator:screen', (e) => {
    if (!drawing) writeScreen(e.detail);
  });

  // One move at a time, even if Back is pressed twice quickly
  let queue = Promise.resolve();
  window.addEventListener('popstate', (e) => {
    queue = queue.then(() => onPopState(e)).catch(err => console.error(err));
  });

  // Draw the linked screen once the grids are set up. Anything the link
  // names that cannot be shown is then dropped from the address.
  window.addEventListener('load', async () => {
    shownIndex = history.state?.curatorIndex ?? 0;
    const wanted = parseScreen(window.location.search);
    await drawScreen(wanted);
    if (Object.keys(wanted).length) writeScreen({ replace: true });
    else history.replaceState({ curatorIndex: shownIndex }, '');
  });
}

if (typeof document !== 'undefined') init();
