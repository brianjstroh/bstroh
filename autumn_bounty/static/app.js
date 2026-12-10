const main = document.querySelector('#main');
const nav = document.querySelector('#nav');
const identity = document.querySelector('#identity');
const notice = document.querySelector('#notice');
const sizes = ['Minis', 'Kids', 'Gourmet'];
const dayFormat = new Intl.DateTimeFormat('en-US', {
  weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC',
});
const shortDate = new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', timeZone: 'UTC',
});
const timeFormat = new Intl.DateTimeFormat('en-US', {
  hour: 'numeric', minute: '2-digit', timeZone: 'America/Los_Angeles',
});
const state = { user: null, demo: false, today: '', day: '', data: null, admin: 'counts' };
let generation = 0;
let toastTimer;

function escape(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);
}

function dateLabel(day, format = dayFormat) {
  return format.format(new Date(day + 'T00:00:00Z'));
}

function requestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

async function api(path, payload) {
  const options = payload ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  } : {};
  const response = await fetch('/api/' + path, options);
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      state.user = null;
      renderLogin();
    }
    throw new Error(result.error || 'The workbook is temporarily unavailable.');
  }
  return result;
}

function toast(message) {
  clearTimeout(toastTimer);
  notice.textContent = message;
  notice.hidden = false;
  toastTimer = setTimeout(() => { notice.hidden = true; }, 4000);
}

function action(button, task, success) {
  return async event => {
    event.preventDefault();
    if (button.disabled) return;
    const form = event.currentTarget;
    const error = form.querySelector('[role="alert"]');
    error.textContent = '';
    button.disabled = true;
    try {
      await task(form);
      if (success) toast(success);
    } catch (problem) {
      error.textContent = problem.message;
    } finally {
      button.disabled = false;
    }
  };
}

function bind(id, task, success) {
  const form = document.getElementById(id);
  form.addEventListener('submit', action(form.querySelector('button[type="submit"]'), task, success));
}

function mutation(form, kind, payload) {
  // Preserve the ID if a connection drops after the server commits the entry.
  const body = JSON.stringify(payload);
  if (form.dataset.attempt !== body) {
    form.dataset.attempt = body;
    form.dataset.requestId = requestId();
  }
  return api(kind, { ...payload, id: form.dataset.requestId });
}

function passwordField(label, name, autocomplete, attributes = '') {
  return `<div class="password-field">
    <label for="password-${name}">${label}</label>
    <div class="password-entry">
      <input id="password-${name}" name="${name}" type="password" autocomplete="${autocomplete}"
        maxlength="512" ${attributes}>
      <button type="button" data-password="password-${name}" class="secondary"
        aria-label="Show ${label.toLowerCase()}">Show</button>
    </div></div>`;
}

function wirePasswordToggles(form) {
  for (const button of form.querySelectorAll('[data-password]')) {
    const input = document.getElementById(button.dataset.password);
    button.onclick = () => {
      const label = input.labels[0].textContent.toLowerCase();
      const visible = input.type === 'password';
      input.type = visible ? 'text' : 'password';
      button.textContent = visible ? 'Hide' : 'Show';
      button.setAttribute('aria-label', `${button.textContent} ${label}`);
    };
  }
}

function renderLogin() {
  state.canLeave = null;
  window.onbeforeunload = null;
  nav.hidden = identity.hidden = true;
  main.innerHTML = `
    <section class="login">
      <div class="login-art" aria-hidden="true">${foliage()}</div>
      <h1>Bakery workbook</h1>
      <p class="muted">Sign in with your name and Ida’s team password.</p>
      <form id="login">
        <label>Your name<input name="name" autocomplete="username" maxlength="48" required></label>
        ${passwordField('Password', 'password', 'current-password', 'required')}
        <p class="form-error" role="alert"></p>
        <button type="submit" class="primary full">Sign in</button>
        <p class="fine">This device will remember you for 90 days.</p>
      </form>
      ${state.demo ? '<div class="demo"><button type="button" data-demo="staff">Try staff</button><button type="button" data-demo="autumn">Try Autumn</button></div>' : ''}
    </section>`;
  const form = document.querySelector('#login');
  wirePasswordToggles(form);
  bind('login', async () => {
    const { name, password } = Object.fromEntries(new FormData(form));
    const result = await api('login', { name, password });
    state.user = result.user;
    await load();
  });
  for (const button of main.querySelectorAll('[data-demo]')) {
    button.onclick = () => {
      const role = button.dataset.demo;
      form.elements.name.value = role === 'staff' ? 'Jamie' : 'Autumn';
      form.elements.password.value = 'demo-' + role;
      form.requestSubmit();
    };
  }
}

function tab() {
  if (location.pathname === '/admin') return 'admin';
  const hash = location.hash.slice(1);
  return ['board', 'sales', 'orders', 'history'].includes(hash) ? hash : 'board';
}

function dateField(label = 'Workbook date') {
  return `<label class="day-picker">${label}<input type="date" id="day"
    min="2000-01-01" max="2100-12-31" value="${state.day}"></label>`;
}

function heading(title, detail, control = '') {
  return `<header class="page-head"><div><h1>${title}</h1>
    <p class="muted">${detail}</p></div>${control}</header>`;
}

function foliage() {
  return '<div class="foliage"><i></i><i></i><i></i><i></i><i></i><i></i></div>';
}

function board() {
  const { rows, cakes = [], other } = state.data.board;
  const known = rows.reduce((total, row) => total + (row.batches ?? 0), 0);
  const missing = rows.some(row => row.batches === null);
  const totalCakes = cakeTotal(cakes) + rows.reduce((total, row) => total + cakeTotal(row.cakes ?? []), 0);
  return `
    <header class="hero">
      <div><p class="hero-date">${dateLabel(state.day)}</p><h1>Bake board</h1>
        <p>Everything the kitchen needs to make for this bake day.</p></div>
      <div class="hero-controls">${dateField('Bake day')}
        <button class="secondary" type="button" id="print">Print board</button></div>
      ${foliage()}
    </header>
    <div class="board-heading"><div><h2>To bake</h2>
      <p class="muted">${rows.length} ${rows.length === 1 ? 'flavor' : 'flavors'}${totalCakes ? ` · ${totalCakes} ${totalCakes === 1 ? 'cake' : 'cakes'}` : ''}${other.length ? ` · ${other.length} other ${other.length === 1 ? 'item' : 'items'}` : ''}</p></div>
      ${rows.length ? `<span class="total">${known}${missing ? ' known' : ''} ${known === 1 ? 'batch' : 'batches'}</span>` : ''}
    </div>
    ${rows.length || cakes.length ? `<div class="paper board-table"><table>
      <thead><tr><th scope="col" class="batch-column">Batches</th><th scope="col" class="board-flavor">Flavor</th>
        <th scope="col">Gourmet</th><th scope="col">Minis</th><th scope="col">Cakes</th><th scope="col">Kids</th></tr></thead>
      <tbody>${rows.map(row => `<tr><td class="batch-column">${row.batches === 0 ? boardQuantity(0)
        : `<span class="batch ${row.batches === null ? 'unset' : ''}">${row.batches ?? 'Set yield'}</span>`}</td>
        <th scope="row" class="board-flavor">${escape(row.name)}
        <span class="breakdown">${breakdown(row)}</span>${cakeDetails(row.cakes ?? [])}</th>
        ${[row.qty[2], row.qty[0], cakeTotal(row.cakes ?? []), row.qty[1]].map(qty => `<td>${boardQuantity(qty)}</td>`).join('')}</tr>`).join('')}
        ${cakes.length ? `<tr><td>${boardQuantity(0)}</td><th scope="row" class="board-flavor">
          Unassigned cakes${cakeDetails(cakes)}</th><td>${boardQuantity(0)}</td><td>${boardQuantity(0)}</td>
          <td>${cakeTotal(cakes)}</td><td>${boardQuantity(0)}</td></tr>` : ''}
        </tbody></table></div>` : (!other.length ? empty('Nothing to bake for this day.') : '')}
    ${other.length ? `<section class="other"><h2>Other items</h2><ul class="paper">
      ${other.map(item => `<li><strong>${item.qty} × ${escape(item.name)}</strong>
        <span>${escape(item.reference)}${item.notes ? ` · ${escape(item.notes)}` : ''}</span></li>`).join('')}
      </ul></section>` : ''}`;
}

function boardQuantity(quantity) {
  return quantity || '<span class="dash">—</span>';
}

function cakeTotal(items) {
  return items.reduce((total, item) => total + item.qty, 0);
}

function cakeDetails(items) {
  return items.map(item => `<span class="breakdown">${item.qty} × ${escape(item.name)} · ${escape(item.reference)}
    ${item.notes ? ` · ${escape(item.notes)}` : ''}</span>`).join('');
}

function breakdown(row) {
  const notes = [];
  if (row.special.some(Boolean)) notes.push(`Orders ${qtyLabel(row.special)}`);
  if (row.restockOverride !== null) notes.push(`Restock set to ${row.restockOverride} ${row.restockOverride === 1 ? 'batch' : 'batches'}`);
  return notes.join(' · ');
}

function empty(message) {
  return `<p class="paper empty">${message}</p>`;
}

function flavorOptions(optional = false) {
  return (optional ? '<option value="">Unassigned</option>' : '<option value="" disabled selected>Choose a flavor</option>')
    + state.data.flavors.filter(flavor => flavor.active)
      .map(flavor => `<option value="${escape(flavor.id)}">${escape(flavor.name)}</option>`).join('');
}

function numbers(name, values = [0, 0, 0]) {
  return `<div class="number-grid">${sizes.map((size, index) => `<label>${size}
    <input type="number" inputmode="numeric" min="0" max="9999" step="1" name="${name}-${index}"
      value="${values[index] ?? ''}" placeholder="0"></label>`).join('')}</div>`;
}

function readNumbers(form, name) {
  return sizes.map((_, index) => {
    const input = form.elements.namedItem(`${name}-${index}`);
    return Number(input.value);
  });
}

function buttonBar(label) {
  return `<p class="form-error" role="alert"></p>
    <div class="form-actions"><button class="primary" type="submit">${label}</button></div>`;
}

function sales() {
  return heading('Log sales', `Counts sold on ${dateLabel(state.today)}`)
    + `<div class="split"><section class="paper form-card">
      <h2>Sales entry</h2><form id="sale">
        <label>Flavor<select name="flavor" aria-label="Flavor" required>${flavorOptions()}</select></label>
        <p class="fine">Include cupcakes picked up from stock.</p>
        ${numbers('qty', [null, null, null])}
        ${buttonBar('Save sales')}
      </form></section>
      <section><h2>Sales logged today</h2>
      ${salesActivity(state.data.history.filter(record => record.kind === 'sale'))}</section></div>`;
}

function orders() {
  return heading('Special orders', 'Record orders and check what is coming up.', dateField())
    + `<div class="split orders-grid"><section class="paper form-card">
      <h2>New order</h2><form id="order">
        <label>Order reference<input name="reference" maxlength="80" placeholder="Name or ticket number" required></label>
        <div class="pair">
          <label>Bake date<input name="bake" type="date" min="${state.today}" value="${state.today}" required></label>
          <label>Pickup date<input name="due" type="date" min="${state.today}" value="${state.today}" required></label>
        </div>
        <div id="items"></div>
        <button class="secondary" type="button" id="add-item">Add another item</button>
        <label>Notes <span class="fine">(optional)</span>
          <textarea name="notes" maxlength="500" rows="2" placeholder="Packing or decorating details"></textarea>
        </label>
        ${buttonBar('Save order')}
      </form></section>
      <div class="order-lists"><section><h2>Taken ${state.day === state.today ? 'today' : escape(dateLabel(state.day, shortDate))}</h2>
        ${orderList(state.data.taken, 'No orders were taken on this day.')}</section>
      <section><h2>Upcoming pickups</h2><p class="muted">Selected day and the next three days</p>
        ${orderList(state.data.upcoming, 'No pickups scheduled in this window.')}</section></div>
    </div>`;
}

function orderList(ordersToShow, message) {
  if (!ordersToShow.length) return empty(message);
  return `<ul class="order-list">${ordersToShow.map(order => `
    <li class="paper order-card"><div class="order-top"><h3>${escape(order.reference)}</h3>
      <span class="tag">${dateLabel(order.due, shortDate)}</span></div>
        <p class="fine">${order.items.some(needsBake) ? `Bake ${dateLabel(order.day, shortDate)} · ` : ''}Entered by ${escape(order.by)}</p>
      <ul>${order.items.map(item => `<li>${item.qty} × ${escape(item.name)}
        ${item.size != null ? ` · ${sizes[item.size]}${needsBake(item) ? ' · Bake separately' : ' · From stock'}` : ''}</li>`).join('')}</ul>
      ${order.notes ? `<p class="order-notes">${escape(order.notes)}</p>` : ''}
    </li>`).join('')}</ul>`;
}

function addItem() {
  const list = document.querySelector('#items');
  if (list.children.length >= 30) return;
  const item = document.createElement('fieldset');
  item.className = 'order-item';
  item.innerHTML = `<legend>Order item</legend>
    <label>Item type<select name="type"><option value="cake">Cake</option><option value="cupcake">Cupcakes</option><option value="custom">Other item</option></select></label>
    <label data-cupcake>Flavor<select name="flavor" aria-label="Flavor" required>${flavorOptions()}</select></label>
    <label data-cake hidden>Flavor (optional)<select name="cakeFlavor" disabled>${flavorOptions(true)}</select></label>
    <label data-description hidden>Description<input name="itemName" maxlength="100" disabled></label>
    <div class="pair">
      <label data-cupcake>Size<select name="size">${sizes.map((size, i) => `<option value="${i}">${size}</option>`).join('')}</select></label>
      <label>Quantity<input name="itemQty" type="number" min="1" max="9999" inputmode="numeric" required></label>
    </div>
    <label data-cupcake class="order-bake-option"><input name="bakeSeparately" type="checkbox">
      Bake separately for a large order</label>
    <button type="button" class="text-button" data-remove>Remove item</button>`;
  const remove = item.querySelector('[data-remove]');
  const updateRemovers = () => {
    for (const button of list.querySelectorAll('[data-remove]')) button.hidden = list.children.length === 1;
  };
  remove.onclick = () => { item.remove(); updateRemovers(); updateBakeDate(); };
  const typeInput = item.querySelector('[name="type"]');
  typeInput.onchange = () => {
    const type = typeInput.value;
    for (const field of item.querySelectorAll('[data-cupcake], [data-cake], [data-description]')) {
      const enabled = field.hasAttribute(`data-${type}`) || (type !== 'cupcake' && field.hasAttribute('data-description'));
      field.hidden = !enabled;
      field.querySelector('input,select').disabled = !enabled;
    }
    item.querySelector('[name="itemName"]').required = type !== 'cupcake';
    updateBakeDate();
  };
  item.querySelector('[name="bakeSeparately"]').onchange = updateBakeDate;
  list.append(item);
  typeInput.onchange();
  updateRemovers();
}

function needsBake(item) {
  return item.fulfillment !== 'stock';
}

function updateBakeDate() {
  const list = document.querySelector('#items');
  const scheduled = Array.from(list.children).some(item =>
    item.querySelector('[name="type"]').value !== 'cupcake'
      || item.querySelector('[name="bakeSeparately"]').checked,
  );
  const bake = document.querySelector('#order [name="bake"]');
  bake.disabled = !scheduled;
  bake.closest('label').hidden = !scheduled;
}

function itemValues(item) {
  const value = name => item.querySelector(`[name="${name}"]`).value;
  const qty = Number(value('itemQty'));
  const type = value('type');
  if (type === 'cupcake') return {
    flavorId: value('flavor'), size: Number(value('size')), qty,
    fulfillment: item.querySelector('[name="bakeSeparately"]').checked ? 'bake' : 'stock',
  };
  return {
    kind: type === 'cake' ? 'cake' : 'other',
    flavorId: type === 'cake' ? value('cakeFlavor') : '', name: value('itemName'), qty,
  };
}

function qtyLabel(values) {
  return values.map((qty, i) => qty ? `${qty} ${sizes[i].toLowerCase()}` : '').filter(Boolean).join(', ');
}

const activityTypes = { sale: 'Sales', order: 'Order' };

function historyEntries() {
  return state.data.history.filter(record => Object.hasOwn(activityTypes, record.kind));
}

function activityDetails(record) {
  if (record.kind === 'sale') return [record.name, [['Sold', qtyLabel(record.qty)]]];
  return [record.reference, [
    ...(record.items.some(needsBake) ? [['Bake day', dateLabel(record.day, shortDate)]] : []),
    ['Pickup', dateLabel(record.due, shortDate)],
    ...record.items.map(item => [
      'Item', `${item.qty} × ${item.name}${item.size != null
        ? ` · ${sizes[item.size]}${needsBake(item) ? ' · Bake separately' : ' · From stock'}` : ''}`,
    ]),
    ...(record.notes ? [['Notes', record.notes]] : []),
  ]];
}

function salesActivity(records) {
  if (!records.length) return empty('No entries to show.');
  return `<ul class="paper activity">${records.map(record => `<li>
    <strong>${escape(record.name)}</strong><span>${qtyLabel(record.qty)}</span>
    <span>${escape(record.by)} · ${timeFormat.format(new Date(record.at))}
      ${record.voided ? ' · Voided' : ''}</span>
  </li>`).join('')}</ul>`;
}

function activityTable(records) {
  if (!records.length) return empty('No entries match this view.');
  const allowVoid = state.user.role === 'admin';
  return `<div class="paper activity-table"><table aria-label="Activity entries">
    <thead><tr><th scope="col">Time</th><th scope="col">Employee</th>
      <th scope="col">Action</th><th scope="col">Flavor or order</th>
      <th scope="col">Details</th><th scope="col">Status</th></tr></thead>
    <tbody>${records.map(record => {
      const [subject, details] = activityDetails(record);
      const canVoid = allowVoid && !record.voided && ['sale', 'order'].includes(record.kind);
      return `<tr>
        <td class="log-time"><time datetime="${escape(record.at)}">${timeFormat.format(new Date(record.at))}</time>
          ${record.made !== state.day ? `<span>${dateLabel(record.made, shortDate)}</span>` : ''}</td>
        <td class="log-person">${escape(record.by)}</td>
        <td class="log-action"><span class="activity-type type-${record.kind}">${activityTypes[record.kind]}</span></td>
        <th class="log-subject" scope="row">${escape(subject)}</th>
        <td class="log-details"><dl>${details.map(([label, value]) =>
          `<dt>${label}</dt><dd>${escape(value)}</dd>`).join('')}</dl></td>
        <td class="log-status">${record.voided ? '<span class="voided">Voided</span>' : canVoid
          ? `<button class="text-button" type="button" data-void="${escape(record.id)}">Void</button>` : ''}</td>
      </tr>`;
    }).join('')}</tbody></table></div>`;
}

function historyPage() {
  const records = historyEntries();
  const employees = [...new Set(records.map(record => record.by))]
    .sort((left, right) => left.localeCompare(right));
  return heading('Activity log', 'Sales and orders entered by the team.', dateField())
    + `<div class="history-filters">
      <label>Employee<select id="history-employee"><option value="">All employees</option>
        ${employees.map(employee => `<option>${escape(employee)}</option>`).join('')}</select></label>
      <label>Action<select id="history-action"><option value="">All actions</option>
        ${Object.entries(activityTypes).map(([key, name]) =>
          `<option value="${key}">${name}</option>`).join('')}</select></label>
    </div><div id="history-results">${activityTable(records)}</div>`
    + `<dialog id="void-dialog"><form id="void" class="form-card">
      <h2>Void this entry?</h2><p>The entry stays in History with a Voided status.</p>
      <label>Reason<input name="reason" required maxlength="160"></label>
      <p class="form-error" role="alert"></p><div class="demo">
        <button type="button" class="secondary" id="cancel-void">Cancel</button>
        <button type="submit" class="primary">Void entry</button>
      </div></form></dialog>`;
}

function adminPage() {
  if (state.user.role !== 'admin') return heading('Autumn’s settings', 'Sign in as Autumn to edit the workbook.');
  const counts = state.admin === 'counts';
  const passwords = state.admin === 'passwords';
  const groups = counts ? dailyColumns : flavorColumns;
  const flavors = [...state.data.flavors].sort((left, right) => Number(right.active) - Number(left.active));
  return heading('Autumn’s settings', 'Set regular stock levels and enter daily bake quantities.', counts ? dateField('Bake day') : '')
    + `<div class="segmented admin-tabs" aria-label="Admin sections">
      <button type="button" data-admin="counts" aria-pressed="${counts}">Daily counts</button>
      <button type="button" data-admin="flavors" aria-pressed="${state.admin === 'flavors'}">Flavors &amp; par</button>
      <button type="button" data-admin="passwords" aria-pressed="${passwords}">Update passwords</button>
    </div>${passwords ? passwordSettings() : `
    <p class="fine grid-help" id="grid-help">${counts
      ? 'Changes save automatically. Yellow means restock. Red means a size is at half its target or lower. Clear a manual batch count to restore Auto. Use Orders for extra cupcakes to bake for orders taken outside the app.'
      : 'Enter cupcakes per full batch. Use 0 for an unknown yield. Uncheck Active to archive a flavor.'}
      <span class="scroll-tip">Swipe sideways for more columns.</span></p>
    <form id="admin-grid">
      <div class="grid-toolbar">
        ${counts ? '' : '<button type="button" id="add-flavor" class="secondary">Add flavor</button>'}
        <span class="fine grid-status" role="status"></span>
        ${counts ? '<button class="secondary" type="submit" hidden>Retry save</button>'
          : '<button class="primary" type="submit" disabled>Save changes</button>'}
      </div>
      <p class="form-error" role="alert"></p>
      <fieldset class="grid-fields">
        <div class="paper grid-scroll" tabindex="0" role="region" aria-label="${counts ? 'Daily counts' : 'Flavor settings'} grid"
          aria-describedby="grid-help">
          <table class="edit-grid ${counts ? 'daily-grid' : 'flavor-grid'}">
            <colgroup><col class="grid-name"></colgroup>
            ${counts ? '<colgroup><col class="grid-restock"></colgroup>' : ''}
            ${groups.map(() => '<colgroup span="3"></colgroup>').join('')}
            ${counts ? '' : '<colgroup><col class="grid-active"></colgroup>'}
            <thead><tr><th scope="col" rowspan="2" class="grid-first">Flavor</th>
              ${counts ? '<th scope="col" rowspan="2">Restock<br>batches</th>' : ''}
              ${groups.map(([, label]) => `<th scope="colgroup" colspan="3">${label}</th>`).join('')}
              ${counts ? '' : '<th scope="col" rowspan="2">Active</th>'}</tr>
              <tr>${groups.map(() => sizes.map(size => `<th scope="col">${size}</th>`).join('')).join('')}</tr>
            </thead>
            <tbody>${flavors.map(flavor => gridRow(flavor, counts)).join('')}</tbody>
          </table>
        </div>
      </fieldset>
    </form>`}`;
}

function passwordSettings() {
  return `<section class="paper form-card password-settings">
    <h2>Team and admin passwords</h2>
    <form id="password-settings">
      ${passwordField('Current admin password', 'current_password', 'current-password', 'required')}
      ${passwordField('New staff password', 'staff_password', 'new-password', 'minlength="8"')}
      ${passwordField('New admin password', 'admin_password', 'new-password', 'minlength="8"')}
      <p class="fine">Use at least 8 characters. Fill in only the passwords you want to change.
        Users will sign in again after an update.</p>
      <p class="form-error" role="alert"></p>
      ${state.demo ? '<p class="fine">Password updates are available on the live app.</p>' : ''}
      <div class="form-actions"><button type="submit" class="primary" ${state.demo ? 'disabled' : ''}>Save passwords</button></div>
    </form>
  </section>`;
}

const dailyColumns = [['opening', 'Opening stock'], ['special', 'Orders']];
const flavorColumns = [['par', 'Par stock'], ['yield', 'Cupcakes per batch']];
const stockLabels = { ready: 'At target', short: 'Needs baking', low: 'Low stock', unset: 'No target' };

function gridRow(flavor, counts) {
  const data = counts ? state.data.counts[flavor.id] : flavor;
  const groups = counts ? dailyColumns : flavorColumns;
  const name = flavor.name || 'New flavor';
  const cells = groups.map(([key, group]) => sizes.map((size, index) => {
    const value = data?.[key]?.[index] ?? (key === 'opening' ? '' : 0);
    const placeholder = key === 'opening' && flavor.active ? flavor.par[index] : 0;
    return `<td><input name="${key}-${index}" type="number" inputmode="numeric"
      min="0" max="9999" step="1" value="${value}" placeholder="${placeholder}"
      aria-label="${escape(`${name} — ${group} — ${size}`)}"></td>`;
  }).join('')).join('');
  const stock = state.data.stock?.[flavor.id] ?? { status: 'unset' };
  const automatic = stock?.automaticBatches ?? '';
  const batchValue = data?.restockBatches ?? automatic;
  const override = data?.restockBatches != null;
  return `<tr data-flavor="${escape(flavor.id)}">
    <th scope="row" class="grid-first">${counts
      ? `${escape(name)}${flavor.active ? '' : ' <span class="fine">(archived)</span>'}
        <span class="stock-status stock-${stock.status}">${stockLabels[stock.status]}</span>`
      : `<input name="name" aria-label="${flavor.id ? escape(`${name} — Flavor name`) : 'New flavor name'}"
        value="${escape(flavor.name)}" maxlength="60" placeholder="Flavor name" required>`
    }${flavor.id ? '' : '<button type="button" class="text-button remove-flavor">Remove new row</button>'}</th>
    ${counts ? `<td><input type="number" inputmode="decimal" name="restock-batches"
      min="0" max="9999" step="0.5" value="${batchValue}" data-auto="${override ? '' : automatic}"
      aria-label="${escape(`${name} — Restock batches`)}">
      <span class="batch-source ${batchSourceClass(override, automatic)}">${batchSourceText(override, automatic)}</span></td>` : ''}
    ${cells}${counts ? '' : `<td><label class="grid-checkbox"><input type="checkbox" name="active"
      aria-label="${escape(`${name} — Active`)}" ${flavor.active ? 'checked' : ''}></label></td>`}
  </tr>`;
}

function batchSourceClass(manual, automatic) {
  return manual ? 'source-manual' : automatic === '' ? 'source-unset' : 'source-auto';
}

function batchSourceText(manual, automatic) {
  return manual ? 'Manual' : automatic === '' ? 'Set yield' : 'Auto';
}

function readGridRow(row, counts, day) {
  const keys = (counts ? dailyColumns : flavorColumns).map(([key]) => key);
  const values = { flavorId: row.dataset.flavor };
  for (const key of keys) {
    values[key] = sizes.map((_, index) => {
      const input = row.querySelector(`[name="${key}-${index}"]`);
      return input.value === '' && key === 'opening' ? null : Number(input.value);
    });
  }
  if (counts) {
    const batch = row.querySelector('[name="restock-batches"]');
    const restockBatches = batch.value === '' || (
      batch.dataset.auto !== '' && Number(batch.value) === Number(batch.dataset.auto)
    ) ? null : Number(batch.value);
    return { ...values, day, restockBatches };
  }
  const name = row.querySelector('[name="name"]').value.trim().replace(/\s+/g, ' ');
  return { ...values, name, active: row.querySelector('[name="active"]').checked };
}

function wireDailyCounts(form) {
  const day = state.day;
  const body = form.querySelector('tbody');
  const status = form.querySelector('.grid-status');
  const error = form.querySelector('[role="alert"]');
  const retry = form.querySelector('[type="submit"]');
  const original = new Map(Array.from(body.rows, row => [row, readGridRow(row, true, day)]));
  const edited = new Set();
  let timer;
  let saving = null;
  let failed = false;

  function updateRow(row) {
    const values = readGridRow(row, true, day);
    const changed = JSON.stringify(values) !== JSON.stringify(original.get(row))
      || Boolean(row.querySelector('input:invalid'));
    if (changed) edited.add(row);
    else edited.delete(row);
    row.classList.toggle('edited', changed);
    const automatic = state.data.stock?.[row.dataset.flavor]?.automaticBatches ?? '';
    const manual = values.restockBatches !== null;
    const source = row.querySelector('.batch-source');
    source.className = `batch-source ${batchSourceClass(manual, automatic)}`;
    source.textContent = batchSourceText(manual, automatic);
  }

  function updateStatus() {
    if (!form.isConnected) return;
    status.textContent = saving ? 'Saving…' : failed ? 'Autosave paused'
      : edited.size ? 'Changes pending' : 'Autosave on · Up to date';
    retry.hidden = !failed || !edited.size;
    retry.disabled = Boolean(saving);
    window.onbeforeunload = saving || edited.size
      ? event => { event.preventDefault(); event.returnValue = ''; } : null;
  }

  async function refreshStock() {
    const { stock } = await api(`workbook?day=${encodeURIComponent(day)}`);
    if (!form.isConnected || !stock) return;
    state.data.stock = stock;
    for (const row of body.rows) {
      const snapshot = stock[row.dataset.flavor];
      const indicator = row.querySelector('.stock-status');
      indicator.className = `stock-status stock-${snapshot.status}`;
      indicator.textContent = stockLabels[snapshot.status];
      if (edited.has(row)) continue;
      const input = row.querySelector('[name="restock-batches"]');
      const override = original.get(row).restockBatches;
      const automatic = snapshot.automaticBatches ?? '';
      input.dataset.auto = override === null ? automatic : '';
      input.value = override ?? automatic;
      updateRow(row);
    }
  }

  async function savePending() {
    while (edited.size && form.isConnected) {
      const rows = Array.from(edited).filter(row => !row.querySelector('input:invalid'));
      if (!rows.length) throw new Error('Check the highlighted counts. Restock batches use half-batch increments.');
      for (const row of rows) {
        if (!edited.has(row) || row.querySelector('input:invalid')) continue;
        const payload = readGridRow(row, true, day);
        await mutation(row, 'counts', payload);
        original.set(row, payload);
        updateRow(row);
      }
      try {
        await refreshStock();
      } catch {
        if (form.isConnected) error.textContent = 'Counts saved. Stock indicators will refresh the next time you open Daily counts.';
      }
    }
    return edited.size === 0;
  }

  function flush() {
    clearTimeout(timer);
    if (saving) return saving;
    if (!edited.size) return Promise.resolve(true);
    failed = false;
    error.textContent = '';
    saving = savePending().catch(problem => {
      failed = true;
      error.textContent = problem.message;
      return false;
    }).finally(() => {
      saving = null;
      updateStatus();
    });
    updateStatus();
    return saving;
  }

  body.oninput = event => {
    updateRow(event.target.closest('tr'));
    failed = false;
    error.textContent = '';
    clearTimeout(timer);
    if (edited.size && !saving) timer = setTimeout(flush, 800);
    updateStatus();
  };
  form.onsubmit = event => { event.preventDefault(); flush(); };
  updateStatus();
  return flush;
}

function wireAdmin() {
  for (const button of main.querySelectorAll('[data-admin]')) {
    button.onclick = async () => {
      if (state.admin === button.dataset.admin || (state.canLeave && !(await state.canLeave()))) return;
      state.admin = button.dataset.admin;
      load();
    };
  }
  const passwords = document.querySelector('#password-settings');
  if (passwords) {
    wirePasswordToggles(passwords);
    bind('password-settings', async form => {
      const fields = Object.fromEntries(new FormData(form));
      await api('passwords', { ...fields, id: requestId() });
      await load();
    }, 'Passwords updated.');
    return;
  }
  const form = document.querySelector('#admin-grid');
  if (!form) return;
  if (state.admin === 'counts') {
    state.canLeave = wireDailyCounts(form);
    return;
  }
  const day = state.day;
  const body = form.querySelector('tbody');
  const fieldset = form.querySelector('fieldset');
  const status = form.querySelector('.grid-status');
  const save = form.querySelector('button[type="submit"]');
  const add = document.querySelector('#add-flavor');
  const originals = new Map(Array.from(body.rows, row =>
    [row, JSON.stringify(readGridRow(row, false, day))],
  ));
  const edited = new Set();
  let saving = false;
  function updateStatus() {
    const count = edited.size;
    status.textContent = saving ? 'Saving…' : count ? `${count} changed ${count === 1 ? 'row' : 'rows'}` : 'No unsaved changes';
    save.disabled = saving || count === 0;
    if (form.isConnected) {
      window.onbeforeunload = count ? event => { event.preventDefault(); event.returnValue = ''; } : null;
    }
  }
  state.canLeave = () => !saving && (!edited.size || window.confirm('Discard the unsaved grid changes?'));
  updateStatus();
  body.oninput = event => {
    const row = event.target.closest('tr');
    const changed = JSON.stringify(readGridRow(row, false, day)) !== originals.get(row);
    if (changed) edited.add(row);
    else edited.delete(row);
    row.classList.toggle('edited', changed);
    updateStatus();
  };
  if (add) {
    add.onclick = () => {
      body.insertAdjacentHTML('afterbegin', gridRow({
        id: '', name: '', active: true, yield: state.data.defaultYield,
      }, false));
      const row = body.firstElementChild;
      edited.add(row);
      row.classList.add('edited');
      row.querySelector('input').focus();
      updateStatus();
    };
    body.onclick = event => {
      if (!event.target.closest('.remove-flavor')) return;
      const row = event.target.closest('tr');
      edited.delete(row);
      row.remove();
      add.focus();
      updateStatus();
    };
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (saving || !edited.size) return;
    const error = form.querySelector('[role="alert"]');
    error.textContent = '';
    saving = fieldset.disabled = true;
    if (add) add.disabled = true;
    updateStatus();
    const count = edited.size;
    try {
      for (const row of edited) {
        const payload = readGridRow(row, false, day);
        await mutation(row, 'flavor', payload);
        const id = payload.flavorId || row.dataset.requestId;
        row.insertAdjacentHTML('afterend', gridRow({ ...payload, id }, false));
        const savedRow = row.nextElementSibling;
        originals.delete(row);
        originals.set(savedRow, JSON.stringify(readGridRow(savedRow, false, day)));
        row.remove();
        edited.delete(row);
      }
      toast(`Saved ${count} ${count === 1 ? 'row' : 'rows'}.`);
    } catch (problem) {
      const row = edited.values().next().value;
      const flavor = row.querySelector('[name="name"]')?.value.trim() || row.cells[0].textContent.trim();
      const savedCount = count - edited.size;
      error.textContent = `${savedCount ? `Saved ${savedCount} of ${count} rows. ` : ''}${flavor}: ${problem.message}`;
      row.scrollIntoView({ block: 'nearest' });
    } finally {
      saving = fieldset.disabled = false;
      if (add) add.disabled = false;
      updateStatus();
    }
  };
}

function render(page) {
  state.canLeave = null;
  window.onbeforeunload = null;
  nav.hidden = identity.hidden = false;
  document.querySelector('#person').textContent = state.user.name;
  document.querySelector('#admin-link').hidden = state.user.role !== 'admin';
  for (const link of nav.querySelectorAll('[data-tab]')) {
    if (link.dataset.tab === page) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  main.innerHTML = { board, sales, orders, history: historyPage, admin: adminPage }[page]();
  const day = document.querySelector('#day');
  if (day) day.onchange = async () => {
    if (!day.reportValidity() || !day.value) return;
    if (state.canLeave && !(await state.canLeave())) {
      day.value = state.day;
      return;
    }
    state.day = day.value;
    load();
  };
  if (page === 'board') document.querySelector('#print').onclick = () => window.print();
  if (page === 'sales') {
    bind('sale', async form => {
      await mutation(form, 'sale', { flavorId: form.elements.flavor.value, qty: readNumbers(form, 'qty') });
      await load();
    }, 'Sales saved.');
  }
  if (page === 'orders') {
    addItem();
    document.querySelector('#add-item').onclick = addItem;
    bind('order', async form => {
      const data = new FormData(form);
      await mutation(form, 'order', {
        reference: data.get('reference'), due: data.get('due'), bake: data.get('bake') || data.get('due'),
        notes: data.get('notes'), items: Array.from(form.querySelectorAll('.order-item'), itemValues),
      });
      state.day = state.today;
      await load();
    }, 'Order saved.');
  }
  if (page === 'history') {
    const dialog = document.querySelector('#void-dialog');
    const results = document.querySelector('#history-results');
    const employee = document.querySelector('#history-employee');
    const kind = document.querySelector('#history-action');
    function filterHistory() {
      state.historyEmployee = employee.value;
      state.historyAction = kind.value;
      results.innerHTML = activityTable(historyEntries().filter(record =>
        (!employee.value || record.by === employee.value) && (!kind.value || record.kind === kind.value),
      ));
    }
    employee.value = Array.from(employee.options).some(option => option.value === state.historyEmployee)
      ? state.historyEmployee : '';
    kind.value = Object.hasOwn(activityTypes, state.historyAction) ? state.historyAction : '';
    employee.onchange = kind.onchange = filterHistory;
    if (employee.value || kind.value) filterHistory();
    let target;
    results.onclick = event => {
      const button = event.target.closest('[data-void]');
      if (!button) return;
      target = state.data.history.find(record => record.id === button.dataset.void);
      dialog.querySelector('form').reset();
      dialog.querySelector('[role="alert"]').textContent = '';
      dialog.showModal();
    };
    document.querySelector('#cancel-void').onclick = () => dialog.close();
    bind('void', async form => {
      await mutation(form, 'void', {
        day: target.day, target: target.id, targetKind: target.kind, reason: form.elements.reason.value,
      });
      dialog.close();
      await load();
    }, 'Entry voided.');
  }
  if (page === 'admin') wireAdmin();
}

async function load() {
  if (!state.user) return renderLogin();
  const current = ++generation;
  const page = tab();
  const day = page === 'sales' || (page === 'admin' && state.admin !== 'counts')
    ? state.today : state.day;
  try {
    const data = await api(`workbook?day=${encodeURIComponent(day)}`);
    if (current !== generation) return;
    if (state.today !== data.today) {
      if (state.day === state.today) state.day = data.today;
      state.today = data.today;
      if (day !== state.today) return load();
    }
    state.data = data;
    render(page);
  } catch (error) {
    if (!state.user || current !== generation) return;
    main.innerHTML = `<div class="paper empty"><p>${escape(error.message)}</p>
      <button type="button" id="retry" class="secondary">Try again</button></div>`;
    document.querySelector('#retry').onclick = load;
  }
}

async function start() {
  try {
    const session = await api('session');
    Object.assign(state, session, { day: session.today });
    await load();
  } catch {
    main.innerHTML = '<p class="paper empty">The workbook could not open. Refresh the page to try again.</p>';
  }
}

document.querySelector('#logout').onclick = async () => {
  if (state.canLeave && !(await state.canLeave())) return;
  try {
    await api('logout', {});
    state.user = null;
    generation++;
    renderLogin();
  } catch (error) {
    toast(error.message);
  }
};
document.addEventListener('click', async event => {
  const link = event.target.closest('a[data-tab], a.brand');
  if (!link || !state.canLeave || event.button !== 0 ||
      event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (await state.canLeave()) location.assign(link.href);
});
window.addEventListener('hashchange', load);
start();
