const pages = {
  overview: 'Workroom', assistant: 'Ask ResolveAI', leave: 'Leave & time off', assets: 'My equipment',
  tickets: 'Support requests', knowledge: 'Handbook', settings: 'My account',
};
const policySearch = document.querySelector('#policy-search');
const ticketFilter = document.querySelector('#ticket-filter');
const ticketDialog = document.querySelector('#ticket-dialog');
const ticketForm = document.querySelector('#ticket-form');
const ticketStatus = document.querySelector('#ticket-status');
const ticketConfirm = document.querySelector('#confirm-ticket');
const ticketCancel = document.querySelector('#cancel-ticket');
const workspaceMenu = document.querySelector('#workspace-menu');
const dateFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
let workspace = null;
let policiesPromise = null;
let activePage;
let manualTicketId;
let ticketReturnFocus;

function byId(id) {
  return document.getElementById(id);
}

function formatDate(value) {
  return dateFormat.format(new Date(value.length === 10 ? `${value}T12:00:00` : value));
}

function navigateTo(page) {
  if (location.hash !== `#${page}`) location.hash = page;
  showPage(page);
}

function openLocation() {
  let [page, section] = location.hash.slice(1).split('/');
  if (!Object.hasOwn(pages, page)) page = 'overview';
  showPage(page, section);
}

function showPage(page, section) {
  if (page !== activePage) {
    for (const name of Object.keys(pages)) byId(`page-${name}`).hidden = name !== page;
    for (const link of document.querySelectorAll('[data-page]')) {
      if (link.dataset.page === page) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    byId('page-title').textContent = pages[page];
    const accountPage = ['settings', 'leave', 'assets'].includes(page);
    byId('account-nav').hidden = !accountPage;
    if (accountPage) byId('account-link').setAttribute('aria-current', 'page');
    else byId('account-link').removeAttribute('aria-current');
    activePage = page;
    workspaceMenu.setAttribute('aria-expanded', 'false');
    window.scrollTo(0, 0);
  }
  if (page === 'knowledge') {
    if (section) policySearch.value = '';
    showPolicies(section);
  }
}

function empty(text) {
  return element('p', text, 'empty');
}

function statusBadge(status) {
  const labels = { open: 'Open', in_progress: 'In progress', closed: 'Closed',
    approved: 'Approved', pending: 'Pending', declined: 'Declined' };
  return element('span', labels[status] || status, `badge ${status}`);
}

function recordList(records, fallback) {
  if (!records.length) return empty(fallback);
  const list = element('ul', undefined, 'record-list');
  for (const { title, subtitle, date } of records) {
    const row = element('li', undefined, date ? 'activity-row' : '');
    const copy = element('div');
    copy.append(element('strong', title), element('small', subtitle));
    row.append(copy);
    if (date) {
      const time = element('time', formatDate(date));
      time.dateTime = date;
      row.append(time);
    }
    list.append(row);
  }
  return list;
}

function table(headers, rows, label) {
  const scroll = element('div', undefined, 'table-scroll');
  const grid = element('table');
  grid.setAttribute('aria-label', label);
  const head = grid.createTHead().insertRow();
  for (const title of headers) {
    const cell = element('th', title);
    cell.scope = 'col';
    head.append(cell);
  }
  const body = grid.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  scroll.append(grid);
  return scroll;
}

function count(value, unit) {
  const line = element('p', undefined, 'stat');
  line.append(element('strong', value), element('span', unit));
  return line;
}

function leaveMeter(balance) {
  const row = element('div', undefined, 'meter-row');
  const labels = element('div');
  labels.append(element('strong', capitalized(balance.leave_type)),
    element('span', `${balance.remaining} of ${balance.entitlement} days`));
  const progress = element('progress');
  progress.max = balance.entitlement || 1;
  progress.value = balance.remaining;
  progress.setAttribute('aria-label', `${balance.leave_type} leave remaining`);
  row.append(labels, progress);
  return row;
}

function capitalized(value) {
  return value[0].toUpperCase() + value.slice(1);
}

function ticketCode(ticket) {
  const parts = ticket.ticket_id.split('-');
  return `RA-${parts[0].slice(0, 4)}${parts.at(-1).slice(-4)}`.toUpperCase();
}

function profileDetails(employee) {
  if (!employee) return empty('No demo profile is available.');
  const profile = element('dl', undefined, 'profile');
  const fields = [
    ['Employee', employee.display_name || employee.employee_id], ['Role', employee.job_title],
    ['Department', employee.department], ['Manager', employee.manager], ['Location', employee.work_location],
    ['Joined', employee.joined_on ? formatDate(employee.joined_on) : null],
  ];
  for (const [label, value] of fields) {
    if (!value) continue;
    const row = element('div');
    row.append(element('dt', label), element('dd', value));
    profile.append(row);
  }
  return profile;
}

function renderWorkspace(data) {
  if (data.employee) {
    const name = data.employee.display_name;
    byId('overview-title').textContent = name ? `Welcome, ${name.split(' ')[0]}.` : 'Your workroom';
    byId('account-name').textContent = name || 'My account';
    byId('account-avatar').textContent = name ? name.split(/\s+/).map((part) => part[0]).slice(0, 2).join('') : 'LH';
  }
  const balances = [...data.balances].sort((a, b) =>
    ['annual', 'sick', 'casual'].indexOf(a.leave_type) - ['annual', 'sick', 'casual'].indexOf(b.leave_type));
  const activeTickets = data.tickets.filter((ticket) => ticket.status !== 'closed');
  const total = balances.reduce((sum, balance) => sum + balance.remaining, 0);
  byId('overview-leave').textContent = balances.length ? `${total} days available` : 'No balance assigned';
  byId('overview-tickets').textContent = `${activeTickets.length} active`;
  byId('overview-assets').textContent = `${data.assets.length} assigned`;
  const activity = data.tickets.map((ticket) => ({
    title: ticket.subject, subtitle: `Support ticket · ${ticketCode(ticket)}`, date: ticket.created_at,
  })).concat(data.leave_history.map((leave) => ({
    title: `${capitalized(leave.leave_type)} leave`, subtitle: `${leave.days} days · ${leave.status}`, date: leave.start_on,
  }))).sort((a, b) => b.date.localeCompare(a.date));
  byId('activity').replaceChildren(recordList(activity.slice(0, 4), 'No recent activity.'));
  byId('settings-profile').replaceChildren(profileDetails(data.employee));
  byId('leave-balances').replaceChildren(...(balances.length ? balances.map((balance) => {
    const card = element('section', undefined, 'card');
    card.append(element('h2', `${capitalized(balance.leave_type)} leave`),
      count(balance.remaining, 'days remaining'), leaveMeter(balance));
    return card;
  }) : [empty('No leave balance is assigned to this account.')]));
  byId('leave-history').replaceChildren(data.leave_history.length ? table(
    ['Leave type', 'Start date', 'Days', 'Status'],
    data.leave_history.map((leave) => [
      capitalized(leave.leave_type), formatDate(leave.start_on), leave.days, statusBadge(leave.status),
    ]), 'Leave history') : empty('No leave history is available.'));
  byId('asset-list').replaceChildren(...(data.assets.length ? data.assets.map((asset) => {
    const card = element('section', undefined, 'card');
    const heading = element('div', undefined, 'card-heading');
    heading.append(element('span', '▱', 'tile-icon blue'), element('h2', asset.name));
    card.append(heading, recordList([
      { title: 'Asset tag', subtitle: asset.asset_tag },
      { title: 'Type', subtitle: asset.device_type },
      { title: 'Assigned', subtitle: formatDate(asset.assigned_on) },
    ], ''));
    return card;
  }) : [empty('No assigned devices.')]));
  renderTickets();
}

function renderTickets() {
  if (!workspace) return;
  const status = ticketFilter.value;
  const tickets = workspace.tickets.filter((ticket) => status === 'all' || ticket.status === status);
  byId('ticket-list').replaceChildren(tickets.length ? table(
    ['Ticket', 'Subject', 'Category', 'Priority', 'Status', 'Created'],
    tickets.map((ticket) => [
      ticketCode(ticket), ticket.subject, ticket.topic === 'General' ? ticket.category : ticket.topic, capitalized(ticket.priority),
      statusBadge(ticket.status), formatDate(ticket.created_at),
    ]), 'Support tickets') : empty('No tickets match this status.'));
}

async function loadWorkspace() {
  const status = byId('workspace-status');
  const retry = byId('workspace-retry');
  status.textContent = 'Loading workspace…';
  retry.hidden = true;
  try {
    const response = await workspaceFetch('/api/workspace');
    if (!response.ok) throw new Error();
    workspace = await response.json();
    renderWorkspace(workspace);
    status.textContent = '';
  } catch {
    status.textContent = 'Workspace records are temporarily unavailable.';
    retry.hidden = false;
    if (workspace) return;
    for (const id of ['activity', 'leave-balances', 'leave-history', 'asset-list', 'ticket-list', 'settings-profile']) {
      byId(id).replaceChildren(empty('Workspace records are unavailable.'));
    }
  }
}

async function loadPolicies() {
  if (!policiesPromise) {
    policiesPromise = workspaceFetch('/api/policies').then((response) => {
      if (!response.ok) throw new Error();
      return response.json();
    }).catch((error) => {
      policiesPromise = null;
      throw error;
    });
  }
  return policiesPromise;
}

async function showPolicies(section) {
  const list = byId('policy-list');
  const status = byId('policy-count');
  try {
    const policies = await loadPolicies();
    if (activePage !== 'knowledge') return;
    const terms = policySearch.value.toLowerCase().trim().split(/\s+/);
    const matches = policies.filter((policy) => {
      const searchable = `${policy.title} ${policy.section} ${policy.body}`.toLowerCase();
      return terms.every((term) => searchable.includes(term));
    });
    status.textContent = `${matches.length} handbook sections`;
    list.replaceChildren();
    for (const policy of matches) {
      const entry = element('details');
      entry.id = `policy-${policy.chunk_id}`;
      entry.open = policy.chunk_id === section;
      entry.append(element('summary', policy.section), element('small', policy.title), element('p', policy.body));
      list.append(entry);
      if (entry.open) entry.scrollIntoView({ block: 'nearest' });
    }
    if (!matches.length) list.append(empty('No policies match your search.'));
  } catch {
    status.textContent = 'Policies are temporarily unavailable.';
    list.replaceChildren(actionButton('Retry policies', () => showPolicies(section)));
  }
}

async function saveTicket(draft) {
  const response = await workspaceFetch('/api/tickets', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Ticket could not be saved. Try again.');
  }
  const ticket = await response.json();
  if (workspace && !workspace.tickets.some((row) => row.ticket_id === ticket.ticket_id)) {
    workspace.tickets.unshift(ticket);
    renderWorkspace(workspace);
  } else if (!workspace) {
    loadWorkspace();
  }
  return ticket;
}

function openTicketForm() {
  ticketReturnFocus = byId('new-ticket');
  manualTicketId = crypto.randomUUID();
  ticketForm.reset();
  byId('ticket-topic-field').hidden = false;
  ticketStatus.textContent = '';
  byId('ticket-notice').textContent = '';
  ticketDialog.showModal();
}
byId('new-ticket').addEventListener('click', openTicketForm);
byId('workroom-ticket').addEventListener('click', () => {
  navigateTo('tickets');
  openTicketForm();
});
ticketCancel.addEventListener('click', () => ticketDialog.close());
ticketForm.elements.category.addEventListener('change', () => {
  byId('ticket-topic-field').hidden = ticketForm.elements.category.value === 'HR';
});
ticketDialog.addEventListener('cancel', (event) => { if (ticketConfirm.disabled) event.preventDefault(); });
ticketDialog.addEventListener('close', () => ticketReturnFocus?.focus());
ticketForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (ticketConfirm.disabled) return;
  const draft = { ...Object.fromEntries(new FormData(ticketForm)), ticket_id: manualTicketId };
  ticketConfirm.disabled = true;
  ticketCancel.disabled = true;
  ticketStatus.textContent = 'Saving ticket…';
  try {
    const ticket = await saveTicket(draft);
    ticketFilter.value = 'all';
    renderTickets();
    ticketDialog.close();
    byId('ticket-notice').textContent = `Ticket ${ticketCode(ticket)} created.`;
  } catch (error) {
    ticketStatus.textContent = error.message;
  } finally {
    ticketConfirm.disabled = false;
    ticketCancel.disabled = false;
  }
});

ticketFilter.addEventListener('change', renderTickets);
workspaceMenu.addEventListener('click', () => workspaceMenu.setAttribute(
  'aria-expanded', String(workspaceMenu.getAttribute('aria-expanded') !== 'true')
));
byId('workspace-navigation').addEventListener('click', () => workspaceMenu.setAttribute('aria-expanded', 'false'));
byId('sign-out').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  byId('sign-out-status').textContent = '';
  try {
    const response = await fetch('/api/auth/logout', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
    });
    if (!response.ok) throw new Error();
    location.replace('/login');
  } catch {
    byId('sign-out-status').textContent = 'Could not sign out. Try again.';
    button.disabled = false;
  }
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && workspaceMenu.getAttribute('aria-expanded') === 'true') {
    workspaceMenu.setAttribute('aria-expanded', 'false');
    workspaceMenu.focus();
  }
});
policySearch.addEventListener('input', () => showPolicies());
byId('workspace-retry').addEventListener('click', loadWorkspace);
byId('quick-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const question = byId('quick-message');
  submit(question.value);
  question.value = '';
});

const appearance = byId('appearance');
const scheme = matchMedia('(prefers-color-scheme: dark)');
function setTheme() {
  document.documentElement.dataset.theme = appearance.value === 'system' ?
    (scheme.matches ? 'dark' : 'light') : appearance.value;
}
appearance.value = readPreference('appearance') || 'light';
if (!appearance.value) appearance.value = 'light';
appearance.addEventListener('change', () => { setTheme(); savePreference('appearance', appearance.value); });
scheme.addEventListener('change', setTheme);
setTheme();
const today = new Date();
byId('today').dateTime = today.toISOString().slice(0, 10);
byId('today').textContent = formatDate(today.toISOString());
window.addEventListener('hashchange', openLocation);
openLocation();
loadWorkspace();
workspaceFetch('/api/mode').then((response) => response.ok ? response.json() : {}).then((mode) => {
  if (mode.handbook_only) byId('model-mode').textContent = 'Handbook search mode';
}).catch(() => {});
workspaceFetch('/api/session').then((response) => response.ok ? response.json() : {}).then((session) => {
  byId('workspace-context').hidden = !session.demo;
}).catch(() => {});
