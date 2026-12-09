/**
 * link-grid.js
 *
 * Generic link-grid engine for Curator detail panels: a sortable Tabulator
 * grid of the items linked to a record (a search's Records), with a
 * type-ahead picker to add a link, an in-cell note, and a remove button.
 * Everything specific to one tab (URLs, columns, which fields the picker
 * shows) comes from the definition in curator.yaml's link_grid_tabs, passed
 * in as JSON on the widget's data-definition attribute.
 *
 *   initLinkGrid(root)   root is the .lg-widget element
 *
 * Save and delete follow the same contract as the other panel widgets:
 * a save answers with the saved link (flat) or {success: false, message};
 * delete answers 204, or {success: false, message}. Success is read from
 * body.success !== false, never from the HTTP status.
 *
 * A definition with can_link: false has no picker and no remove button; only
 * the note can be changed.
 *
 * A tab that can open its linked item also gets a ⋯ button on every row (the
 * same button the main grids use), pinned at the right edge so it stays
 * visible on a narrow screen. Double-click still works as a shortcut.
 * A column with format: "date" shows only the date part of a timestamp.
 *
 * Double-click a row (outside the note cell and the remove button) to open
 * the linked item in the detail panel. The picker hides items that are
 * already linked.
 */

const MAX_PICKER_MATCHES = 8;

/** Fill {parent_id} and {id} in a URL template from the definition. */
function fill(template, values) {
  return template.replace(/\{(\w+)\}/g, (_, key) => encodeURIComponent(values[key] ?? ''));
}

/** The date part of an ISO timestamp (2026-09-30T08:15:00Z -> 2026-09-30); anything else as is. */
function dateOnly(value) {
  const text = String(value ?? '');
  return /^\d{4}-\d{2}-\d{2}T/.test(text) ? text.slice(0, 10) : text;
}

/** Text shown for one picker item: its picker fields joined, blanks skipped. */
function pickerLabel(item, fields) {
  return fields.map((f) => item[f]).filter((v) => v !== null && v !== undefined && v !== '').join(' · ');
}

export async function initLinkGrid(root) {
  if (!root || root.dataset.lgReady) return;
  root.dataset.lgReady = '1';

  const def = JSON.parse(root.dataset.definition);
  const parentId = root.dataset.parentId;
  const ids = { parent_id: parentId };
  const canLink = def.can_link !== false;

  const gridEl = root.querySelector('.lg-grid');
  const countEl = root.querySelector('.lg-count');
  const messageEl = root.querySelector('.lg-message');
  const input = root.querySelector('.lg-picker-input');
  const list = root.querySelector('.lg-picker-list');
  const noteInput = root.querySelector('.lg-note-input');
  const addBtn = root.querySelector('.lg-add-btn');

  let table = null;        // the Tabulator, created once the rows have loaded
  let built = false;       // true after Tabulator's tableBuilt event
  let chosen = null;       // picker item waiting to be added
  let pickerItems = null;  // every linkable item, fetched on first use
  let matches = [];
  let activeIndex = -1;

  // ---------------------------------------------------------------------
  // Messages and the count in the header
  // ---------------------------------------------------------------------
  function showMessage(text) {
    messageEl.textContent = text;
    messageEl.hidden = !text;
  }

  function updateCount() {
    if (table && built) countEl.textContent = `(${table.getDataCount()})`;
  }

  // ---------------------------------------------------------------------
  // Server calls — each returns {ok, body}; ok follows body.success !== false
  // ---------------------------------------------------------------------
  async function post(url, payload) {
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload),
      });
      const body = await resp.json();
      return { ok: resp.ok && body.success !== false, body };
    } catch (err) {
      return { ok: false, body: { message: `Could not reach the server (${err.message}).` } };
    }
  }

  async function remove(url) {
    try {
      const resp = await fetch(url, { method: 'DELETE', headers: { 'Accept': 'application/json' } });
      if (resp.status === 204) return { ok: true, body: {} };
      const body = await resp.json();
      return { ok: false, body };
    } catch (err) {
      return { ok: false, body: { message: `Could not reach the server (${err.message}).` } };
    }
  }

  // ---------------------------------------------------------------------
  // Grid
  // ---------------------------------------------------------------------
  const columns = def.columns.map((c) => {
    const column = {
      title: c.title,
      field: c.field,
      sorter: 'string',
      headerFilter: 'input',
      headerFilterLiveFilter: true,
      headerFilterFunc: 'like',
      headerFilterPlaceholder: 'Filter',
    };
    if (c.width) {
      column.width = c.width;
    } else {
      column.widthGrow = c.grow || 1;
    }
    if (c.format === 'date') {
      column.formatter = (cell) => dateOnly(cell.getValue());
    }
    if (c.field === def.note_field) {
      column.editor = 'input';
      column.cssClass = 'lg-note-cell';
    }
    return column;
  });

  /** Open the linked item (the entity and id come from the definition). */
  function openLinked(row) {
    if (!def.open_entity) return;
    const target = row.getData()[def.open_id_field];
    if (target && window.openDetailPanel) window.openDetailPanel(def.open_entity, target);
  }

  if (def.open_entity) columns.push({
    title: '',
    field: '_open',
    width: 44,
    hozAlign: 'center',
    headerSort: false,
    resizable: false,
    frozen: true,
    cssClass: 'col-detail',
    formatter: () => `<button type="button" class="detail-icon" title="Open this ${def.noun}" aria-label="Open this ${def.noun}">⋯</button>`,
    cellClick: (e, cell) => {
      e.stopPropagation();
      openLinked(cell.getRow());
    },
  });

  if (canLink) columns.push({
    title: '',
    field: '_remove',
    width: 44,
    frozen: true,
    hozAlign: 'center',
    headerSort: false,
    cssClass: 'lg-remove-cell',
    formatter: () => `<button type="button" class="lg-remove-btn" title="Remove this ${def.noun} from the list" aria-label="Remove this ${def.noun}">✕</button>`,
    cellClick: async (e, cell) => {
      e.stopPropagation();
      await removeLink(cell.getRow());
    },
  });

  /** Build the grid once the rows are in hand. */
  function buildTable(rows) {
    table = new Tabulator(gridEl, {
      data: rows,
      layout: 'fitColumns',
      maxHeight: '60vh',
      placeholder: def.empty_text || `No ${def.noun}s linked yet.`,
      columns,
      cellDblClick: (e, cell) => {
        const field = cell.getField();
        if (field === def.note_field || field === '_remove' || field === '_open') return;
        openLinked(cell.getRow());
      },
      cellEdited: async (cell) => {
        const row = cell.getRow();
        const data = row.getData();
        const result = await post(fill(def.save_url, { ...ids, id: data.id }), {
          [def.note_field]: cell.getValue(),
        });
        if (!result.ok) {
          cell.restoreOldValue();
          showMessage(result.body.message || 'The note could not be saved.');
          return;
        }
        showMessage('');
        // Only the note: the save answers in the search side's row shape
        row.update({ [def.note_field]: result.body[def.note_field] });
      },
    });
    table.on('tableBuilt', () => {
      built = true;
      updateCount();
    });

    // A grid built inside a hidden tab measures zero wide; redraw when the
    // tab becomes visible.
    new ResizeObserver(() => {
      if (built && gridEl.offsetWidth > 0) table.redraw(true);
    }).observe(gridEl);
  }

  async function removeLink(row) {
    const data = row.getData();
    const label = data[def.picker_fields[0]] || def.noun;
    if (!window.confirm(`Remove ${label} from this list? The ${def.noun} itself is not deleted.`)) return;
    const result = await remove(fill(def.delete_url, { ...ids, id: data.id }));
    if (!result.ok) {
      showMessage(result.body.message || `The ${def.noun} could not be removed.`);
      return;
    }
    showMessage('');
    await row.delete();
    updateCount();
  }

  async function load() {
    let rows = [];
    try {
      const resp = await fetch(fill(def.list_url, ids), { headers: { 'Accept': 'application/json' } });
      const body = await resp.json();
      if (Array.isArray(body)) rows = body;
    } catch (err) {
      showMessage(`Could not load the list (${err.message}).`);
    }
    buildTable(rows);
  }

  // ---------------------------------------------------------------------
  // Picker
  // ---------------------------------------------------------------------
  async function ensurePickerItems() {
    if (pickerItems) return;
    try {
      const resp = await fetch(def.picker_url, { headers: { 'Accept': 'application/json' } });
      const body = await resp.json();
      const items = def.picker_list_key ? body[def.picker_list_key] : body;
      pickerItems = Array.isArray(items) ? items : [];
    } catch (err) {
      pickerItems = [];
      showMessage(`Could not load the ${def.noun} list (${err.message}).`);
    }
  }

  function linkedIds() {
    return new Set((table ? table.getData() : []).map((row) => String(row[def.linked_id_field])));
  }

  function findMatches(text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    const taken = linkedIds();
    const found = [];
    for (const item of pickerItems) {
      if (taken.has(String(item[def.picker_id_field]))) continue;
      const haystack = pickerLabel(item, def.picker_fields).toLowerCase();
      if (words.every((w) => haystack.includes(w))) found.push(item);
      if (found.length === MAX_PICKER_MATCHES) break;
    }
    return found;
  }

  function closeList() {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    activeIndex = -1;
  }

  function setActive(index) {
    activeIndex = index;
    [...list.children].forEach((li, i) => {
      li.classList.toggle('lg-picker-active', i === index);
      li.setAttribute('aria-selected', String(i === index));
    });
  }

  function renderList() {
    list.replaceChildren();
    if (!matches.length) {
      closeList();
      return;
    }
    matches.forEach((item, i) => {
      const li = document.createElement('li');
      li.setAttribute('role', 'option');
      li.textContent = pickerLabel(item, def.picker_fields);
      li.addEventListener('mousedown', (e) => {
        e.preventDefault();  // keep focus in the input
        choose(i);
      });
      list.appendChild(li);
    });
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    setActive(0);
  }

  function choose(index) {
    chosen = matches[index];
    input.value = pickerLabel(chosen, def.picker_fields);
    addBtn.disabled = false;
    closeList();
    noteInput.focus();
  }

  async function onType() {
    chosen = null;
    addBtn.disabled = true;
    await ensurePickerItems();
    matches = findMatches(input.value);
    renderList();
  }

  // ---------------------------------------------------------------------
  // Add
  // ---------------------------------------------------------------------
  async function addLink() {
    if (!chosen) return;
    addBtn.disabled = true;
    const payload = {
      [def.parent_key]: Number(parentId),
      [def.link_key]: chosen[def.picker_id_field],
    };
    const note = noteInput.value.trim();
    if (note) payload[def.note_field || 'notes'] = note;

    const result = await post(def.save_new_url, payload);
    if (!result.ok) {
      showMessage(result.body.message || `The ${def.noun} could not be added.`);
      addBtn.disabled = false;
      return;
    }
    showMessage('');
    if (table) await table.addData([result.body], true);
    updateCount();
    chosen = null;
    input.value = '';
    noteInput.value = '';
    input.focus();
  }

  if (canLink) {
    input.addEventListener('input', onType);
    input.addEventListener('focus', ensurePickerItems);
    input.addEventListener('blur', closeList);
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' && matches.length) {
        e.preventDefault();
        setActive(Math.min(activeIndex + 1, matches.length - 1));
      } else if (e.key === 'ArrowUp' && matches.length) {
        e.preventDefault();
        setActive(Math.max(activeIndex - 1, 0));
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (!list.hidden && activeIndex >= 0) choose(activeIndex);
        else if (chosen) addLink();
      } else if (e.key === 'Escape') {
        closeList();
      }
    });
    noteInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && chosen) {
        e.preventDefault();
        addLink();
      }
    });
    addBtn.addEventListener('click', addLink);
  }

  await load();
}

window.initLinkGrid = initLinkGrid;
