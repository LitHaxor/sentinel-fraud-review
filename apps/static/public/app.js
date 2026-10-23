const API = "/api/v1";
const TAPE_SIZE = 150;
const transactions = new Map();

// What the table shows: search, filters and sort order.
const view = {
  search: "",
  status: "all",
  category: "all",
  aboveHold: false,
  sortKey: "time",
  sortDir: "desc",
};

let selectedId = null;
let holdLine = 0.5;
let streamRunning = false;
let waitingFor = null; // the transaction whose chat reply we are waiting for

// The table and the tape hold still while the pointer is on them, so a click lands where you aimed.
const frozen = { feed: false, tape: false };
let feedIsStale = false;
let tapeIsStale = false;
let missedCount = 0;

const STATUS = {
  approved: { label: "Approved", icon: "ph-check", style: "text-slate-600" },
  held: { label: "On hold", icon: "ph-pause-circle", style: "font-medium text-amber-700" },
  verification_requested: { label: "Verifying", icon: "ph-hourglass-medium", style: "font-medium text-sky-700" },
  released: { label: "Released", icon: "ph-check-circle", style: "text-emerald-700" },
  blocked: { label: "Blocked", icon: "ph-prohibit", style: "text-red-700" },
};
const STATUS_ORDER = ["held", "verification_requested", "blocked", "released", "approved"];
const OPEN = ["held", "verification_requested"];
const DECIDED = ["released", "blocked"];

const STATUS_FILTERS = [
  ["all", "All"],
  ["open", "Needs review"],
  ["approved", "Approved"],
  ["decided", "Decided"],
];

// Category: label, icon, tag colours. The online and in-store versions share a colour.
const CATEGORIES = {
  shopping_net: ["Shopping, online", "ph-handbag", "bg-fuchsia-50 text-fuchsia-800"],
  shopping_pos: ["Shopping, in store", "ph-handbag", "bg-fuchsia-50 text-fuchsia-800"],
  grocery_net: ["Grocery, online", "ph-basket", "bg-teal-50 text-teal-800"],
  grocery_pos: ["Grocery, in store", "ph-basket", "bg-teal-50 text-teal-800"],
  misc_net: ["Misc, online", "ph-dots-three-circle", "bg-slate-100 text-slate-700"],
  misc_pos: ["Misc, in store", "ph-dots-three-circle", "bg-slate-100 text-slate-700"],
  gas_transport: ["Gas and transport", "ph-gas-pump", "bg-sky-50 text-sky-800"],
  travel: ["Travel", "ph-airplane-tilt", "bg-indigo-50 text-indigo-800"],
  food_dining: ["Food and dining", "ph-fork-knife", "bg-orange-50 text-orange-800"],
  entertainment: ["Entertainment", "ph-film-slate", "bg-purple-50 text-purple-800"],
  home: ["Home", "ph-house", "bg-stone-100 text-stone-700"],
  kids_pets: ["Kids and pets", "ph-paw-print", "bg-violet-50 text-violet-800"],
  health_fitness: ["Health and fitness", "ph-heartbeat", "bg-cyan-50 text-cyan-800"],
  personal_care: ["Personal care", "ph-drop", "bg-pink-50 text-pink-800"],
};

const COLUMNS = [
  ["time", "Time", ""],
  ["card", "Card", ""],
  ["merchant", "Merchant", ""],
  ["category", "Category", ""],
  ["amount", "Amount", "text-right"],
  ["risk", "Risk", "text-right"],
  ["status", "Status", ""],
];

// How each action looks on a decision card.
const ACTIONS = {
  block: { icon: "ph-prohibit", solid: "bg-red-700 text-white hover:bg-red-800", outline: "text-red-700" },
  request_verification: { icon: "ph-phone-call", solid: "bg-sky-700 text-white hover:bg-sky-800", outline: "text-sky-700" },
  release: { icon: "ph-check-circle", solid: "bg-emerald-700 text-white hover:bg-emerald-800", outline: "text-emerald-700" },
  dismiss: { icon: "ph-x", solid: "bg-slate-700 text-white", outline: "text-slate-600" },
};

const SUGGESTIONS = {
  open: ["Why was it held?", "How do I verify this with the customer?", "Should I block the card?"],
  approved: ["Why was this approved?", "Is anything unusual about it?"],
  decided: ["Summarise this case", "What should I tell the customer?"],
};

// ---------- small helpers ----------

function escape(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML.replaceAll('"', "&quot;");
}

function money(amount) {
  return "$" + amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function clock(iso) {
  return iso.slice(11, 16);
}

function percent(value) {
  return Math.round(value * 100) + "%";
}

function isWide() {
  return window.matchMedia("(min-width: 1024px)").matches;
}

function categoryLabel(category) {
  return CATEGORIES[category] ? CATEGORIES[category][0] : category;
}

function categoryTag(category) {
  const [label, icon, style] = CATEGORIES[category] || [category, "ph-tag", "bg-slate-100 text-slate-700"];
  return `<span class="inline-flex items-center gap-1 rounded-xs px-1.5 py-0.5 text-xs whitespace-nowrap ${style}">
    <i class="ph ${icon}" aria-hidden="true"></i>${escape(label)}</span>`;
}

function statusLabel(status) {
  const s = STATUS[status];
  return `<span class="inline-flex items-center gap-1 whitespace-nowrap ${s.style}"><i class="ph ${s.icon}" aria-hidden="true"></i>${s.label}</span>`;
}

// Risk as a heat cell: one hue, darker as the risk grows.
function heat(record) {
  const p = record.probability;
  if (p >= 0.8) return "bg-red-600 text-white";
  if (p >= record.threshold) return "bg-red-300 text-red-950";
  if (p >= 0.2) return "bg-red-100 text-red-900";
  if (p >= 0.05) return "bg-red-50 text-red-800";
  return "text-slate-500";
}

// ---------- the table ----------

function matches(record) {
  if (view.status === "open" && !OPEN.includes(record.status)) return false;
  if (view.status === "approved" && record.status !== "approved") return false;
  if (view.status === "decided" && !DECIDED.includes(record.status)) return false;
  if (view.category !== "all" && record.category !== view.category) return false;
  if (view.aboveHold && record.probability < record.threshold) return false;
  if (view.search) {
    const text = [record.merchant, record.card_id, record.category, categoryLabel(record.category), record.txn_id]
      .join(" ")
      .toLowerCase();
    if (!text.includes(view.search)) return false;
  }
  return true;
}

function sortValue(record, key) {
  if (key === "time") return record.time;
  if (key === "card") return record.card_id;
  if (key === "merchant") return record.merchant.toLowerCase();
  if (key === "category") return categoryLabel(record.category);
  if (key === "amount") return record.amount;
  if (key === "risk") return record.probability;
  return STATUS_ORDER.indexOf(record.status);
}

function visibleRecords() {
  const records = [...transactions.values()].reverse().filter(matches);
  records.sort((a, b) => {
    const x = sortValue(a, view.sortKey);
    const y = sortValue(b, view.sortKey);
    let order = 0;
    if (x < y) order = -1;
    if (x > y) order = 1;
    return view.sortDir === "asc" ? order : -order;
  });
  return records;
}

function filtersActive() {
  return view.search !== "" || view.status !== "all" || view.category !== "all" || view.aboveHold;
}

function renderHeadRow() {
  let html = "";
  for (const [key, label, align] of COLUMNS) {
    const active = view.sortKey === key;
    let icon = "ph-caret-up-down text-slate-400";
    let sort = "none";
    if (active) {
      icon = view.sortDir === "asc" ? "ph-caret-up" : "ph-caret-down";
      sort = view.sortDir === "asc" ? "ascending" : "descending";
    }
    html += `<th aria-sort="${sort}" class="px-2 font-medium first:pl-3 last:pr-3 ${align}">
      <button data-sort="${key}" class="inline-flex items-center gap-1 py-2 hover:text-slate-900 ${active ? "text-slate-900" : ""}">
        ${label}<i class="ph ${icon}" aria-hidden="true"></i></button></th>`;
  }
  document.getElementById("head-row").innerHTML = html;
}

function rowHtml(record, newId) {
  const selected = record.txn_id === selectedId;
  let tint = "";
  if (OPEN.includes(record.status)) tint = "bg-amber-50";
  const arrive = record.txn_id === newId ? "arrive" : "";
  return `<tr data-id="${record.txn_id}" tabindex="-1" aria-selected="${selected}"
      class="cursor-pointer border-b border-rule/70 ${tint} ${arrive} hover:bg-accent-soft/60 aria-selected:bg-accent-soft focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent">
    <td class="py-1.5 pr-2 pl-3 font-mono text-xs text-slate-600">${clock(record.time)}</td>
    <td class="px-2 py-1.5 font-mono text-xs">${escape(record.card_id)}</td>
    <td class="px-2 py-1.5"><div class="max-w-[240px] truncate">${escape(record.merchant)}</div></td>
    <td class="px-2 py-1.5">${categoryTag(record.category)}</td>
    <td class="px-2 py-1.5 text-right font-mono">${money(record.amount)}</td>
    <td class="px-2 py-1.5 text-right"><span class="inline-block w-12 rounded-xs px-1 py-0.5 text-right font-mono text-xs ${heat(record)}">${percent(record.probability)}</span></td>
    <td class="py-1.5 pr-3 pl-2 text-xs">${statusLabel(record.status)}</td>
  </tr>`;
}

function renderRows(newId) {
  const feed = document.getElementById("feed");
  const records = visibleRecords();

  // Keep the row you had focused (keyboard), and the row at the top of your view if you scrolled.
  const focused = document.activeElement.closest ? document.activeElement.closest("#rows tr") : null;
  const focusedId = focused ? focused.dataset.id : null;
  let anchor = null;
  let anchorOffset = 0;
  if (feed.scrollTop > 0) {
    for (const row of document.querySelectorAll("#rows tr")) {
      if (row.offsetTop + row.offsetHeight > feed.scrollTop) {
        anchor = row.dataset.id;
        anchorOffset = row.offsetTop - feed.scrollTop;
        break;
      }
    }
  }

  let html = "";
  for (const record of records) html += rowHtml(record, newId);
  document.getElementById("rows").innerHTML = html;
  setRovingFocus();

  if (anchor) {
    const same = document.querySelector(`#rows tr[data-id="${anchor}"]`);
    if (same) feed.scrollTop = same.offsetTop - anchorOffset;
  }
  if (focusedId) {
    const same = document.querySelector(`#rows tr[data-id="${focusedId}"]`);
    if (same) same.focus({ preventScroll: true });
  }

  renderEmptyTable(records.length);
  const count = document.getElementById("count");
  count.textContent = `${records.length} of ${transactions.size} shown`;
  count.hidden = !filtersActive();
  document.getElementById("clear-filters").hidden = !filtersActive();
  feedIsStale = false;
  missedCount = 0;
  document.getElementById("paused").hidden = true;
}

function renderEmptyTable(shown) {
  const empty = document.getElementById("empty");
  empty.hidden = shown > 0;
  if (shown > 0) return;
  if (transactions.size === 0) {
    empty.innerHTML = `<i class="ph ph-hourglass-medium text-2xl text-slate-400" aria-hidden="true"></i>
      <p class="mt-1">Waiting for the first transaction.</p>`;
  } else {
    empty.innerHTML = `<i class="ph ph-funnel-simple text-2xl text-slate-400" aria-hidden="true"></i>
      <p class="mt-1">No transactions match these filters.</p>
      <button data-clear class="mt-2 text-accent hover:underline">Clear filters</button>`;
  }
}

// Only one row is in the tab order: the selected one, or the first.
function setRovingFocus() {
  const rows = document.querySelectorAll("#rows tr");
  let current = null;
  for (const row of rows) {
    const selected = row.dataset.id === selectedId;
    row.setAttribute("aria-selected", selected);
    row.tabIndex = selected ? 0 : -1;
    if (selected) current = row;
  }
  if (!current && rows.length > 0) rows[0].tabIndex = 0;
}

function updateFeed(newId) {
  renderStats();
  renderStatusFilter();
  renderTape();
  if (!frozen.feed) {
    renderRows(newId);
    return;
  }
  feedIsStale = true;
  if (newId) missedCount += 1;
  if (missedCount > 0) {
    const paused = document.getElementById("paused");
    paused.innerHTML = `<i class="ph ph-pause" aria-hidden="true"></i>Paused while you point at the list, ${missedCount} new`;
    paused.hidden = false;
  }
}

function renderStatusFilter() {
  const counts = { all: 0, open: 0, approved: 0, decided: 0 };
  for (const record of transactions.values()) {
    counts.all += 1;
    if (OPEN.includes(record.status)) counts.open += 1;
    if (record.status === "approved") counts.approved += 1;
    if (DECIDED.includes(record.status)) counts.decided += 1;
  }
  let html = "";
  for (const [key, label] of STATUS_FILTERS) {
    const active = view.status === key;
    const style = active ? "bg-ink text-white" : "text-slate-700 hover:bg-ground";
    html += `<button data-status="${key}" aria-pressed="${active}" class="flex items-center gap-1.5 border-r border-rule px-2 py-1 last:border-r-0 ${style}">
      ${label}<span class="font-mono ${active ? "text-white/75" : "text-slate-500"}">${counts[key]}</span></button>`;
  }
  document.getElementById("status-filter").innerHTML = html;
}

function renderCategoryFilter() {
  let html = `<option value="all">All categories</option>`;
  for (const [key, [label]] of Object.entries(CATEGORIES)) {
    html += `<option value="${key}">${label}</option>`;
  }
  document.getElementById("category").innerHTML = html;
}

function renderStats() {
  let open = 0;
  let released = 0;
  let blocked = 0;
  let injected = 0;
  let caught = 0;
  let legitHeld = 0;
  for (const r of transactions.values()) {
    if (OPEN.includes(r.status)) open += 1;
    if (r.status === "released") released += 1;
    if (r.status === "blocked") blocked += 1;
    if (r.injected_fraud === true) {
      injected += 1;
      if (r.status !== "approved") caught += 1;
    }
    if (r.injected_fraud === false && r.status !== "approved") legitHeld += 1;
  }
  const tiles = [
    ["Transactions", transactions.size, ""],
    ["Needs review", open, open ? "text-amber-700" : ""],
    ["Released", released, released ? "text-emerald-700" : ""],
    ["Blocked", blocked, blocked ? "text-red-700" : ""],
    ["Injected fraud caught", injected ? `${caught}/${injected}` : "–", ""],
    ["Legit held", legitHeld, ""],
  ];
  let html = "";
  for (const [label, value, style] of tiles) {
    html += `<div class="px-4 py-2">
      <dt class="text-xs text-slate-600">${label}</dt>
      <dd class="font-mono text-xl font-medium ${style}">${value}</dd></div>`;
  }
  document.getElementById("stats").innerHTML = html;
}

// ---------- the risk tape ----------

function renderTape() {
  if (frozen.tape) {
    tapeIsStale = true;
    return;
  }
  const records = [...transactions.values()].slice(-TAPE_SIZE);
  let html = "";
  for (const r of records) {
    const height = Math.max(6, Math.round(r.probability * 100));
    const color = r.probability >= r.threshold ? "bg-red-400" : "bg-white/45";
    const ring = r.txn_id === selectedId ? "outline outline-white" : "";
    const tip = `${clock(r.time)} · ${r.merchant} · ${money(r.amount)} · risk ${percent(r.probability)} · ${STATUS[r.status].label}`;
    html += `<button type="button" tabindex="-1" data-id="${r.txn_id}" title="${escape(tip)}"
      class="flex h-full shrink-0 items-end hover:bg-white/15 ${ring}" style="width:calc((100% - ${TAPE_SIZE - 1}px) / ${TAPE_SIZE})">
      <span class="block w-full ${color}" style="height:${height}%"></span></button>`;
  }
  document.getElementById("tape").innerHTML = html;
  tapeIsStale = false;
}

function renderHoldLine() {
  document.getElementById("hold-line").style.bottom = holdLine * 100 + "%";
  document.getElementById("tape-legend").innerHTML = `
    <span class="inline-block w-4 border-t border-dashed border-white/70"></span>hold line ${percent(holdLine)}
    <span class="ml-2 inline-block h-2 w-2 bg-red-400"></span>held`;
  document.getElementById("above-hold-label").textContent = `Risk ${percent(holdLine)} or more`;
}

// ---------- the review panel: a chat with the fraud agent ----------
// Its frame is in index.html. Live events redraw only the part that changed, so what you
// type and what you have expanded stays as it is.

const thread = document.getElementById("thread");
let stickToBottom = true;

// Like any chat: follow new messages, unless you scrolled up to read.
thread.addEventListener("scroll", () => {
  stickToBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 40;
});
new ResizeObserver(() => {
  if (stickToBottom) thread.scrollTop = thread.scrollHeight;
}).observe(document.getElementById("chat-log"));

function openPanel(id, focusChat) {
  selectedId = id;
  setRovingFocus();
  renderTape();
  document.getElementById("panel-empty").hidden = true;
  document.getElementById("panel-case").hidden = false;
  document.getElementById("chat-input").value = "";
  showError("");
  thread.scrollTop = 0;
  stickToBottom = true;

  const record = transactions.get(id);
  renderCaseHead(record);
  renderDecideBar(record);
  renderReview(record);
  renderChatLog(record);
  if (!isWide()) {
    document.getElementById("panel").scrollIntoView({ behavior: "smooth" });
  } else if (focusChat) {
    document.getElementById("chat-input").focus();
  }
}

function renderCaseHead(record) {
  const above = record.probability >= record.threshold;
  document.getElementById("panel-head").innerHTML = `
    <div class="flex items-center justify-between gap-3 text-xs text-slate-600">
      <span class="flex items-center gap-2">${statusLabel(record.status)}
        <span class="font-mono">${escape(record.card_id)}</span><span class="font-mono">${clock(record.time)}</span></span>
      ${categoryTag(record.category)}
    </div>
    <div class="mt-1 flex items-baseline gap-3">
      <span class="font-mono text-2xl font-medium">${money(record.amount)}</span>
      <span class="min-w-0 truncate text-sm">${escape(record.merchant)}</span>
    </div>
    <div class="mt-2 flex justify-between text-xs text-slate-600">
      <span>Risk <span class="font-mono font-medium text-slate-900">${percent(record.probability)}</span></span>
      <span>hold line ${percent(record.threshold)}</span>
    </div>
    <div class="relative mt-1 h-1.5 bg-slate-200">
      <div class="h-full ${above ? "bg-red-600" : "bg-slate-500"}" style="width:${percent(record.probability)}"></div>
      <div class="absolute -top-1 -bottom-1 w-0.5 bg-ink" style="left:${percent(record.threshold)}"></div>
    </div>`;
}

function agentBubble(inner) {
  return `<div data-role="agent" class="flex gap-2.5">
    <div class="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-ink text-white"><i class="ph-fill ph-shield-check" aria-hidden="true"></i></div>
    <div class="min-w-0 flex-1">
      <div class="mb-1 text-xs font-medium text-slate-600">Fraud agent</div>
      <div class="rounded-sm border border-rule bg-white px-3 py-2 text-sm">${inner}</div>
    </div></div>`;
}

function humanBubble(text) {
  return `<div data-role="human" class="flex justify-end gap-2.5">
    <div class="max-w-[85%]">
      <div class="mb-1 text-right text-xs font-medium text-slate-600">You</div>
      <div class="rounded-sm bg-ink px-3 py-2 text-sm whitespace-pre-line text-white">${escape(text)}</div>
    </div>
    <div class="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-slate-200 text-slate-700"><i class="ph ph-user" aria-hidden="true"></i></div>
  </div>`;
}

function eventLine(text) {
  return `<div data-role="event" class="flex items-center gap-2 text-xs text-slate-600">
    <span class="h-px flex-1 bg-rule"></span><i class="ph ph-arrow-elbow-down-right" aria-hidden="true"></i>${escape(text)}<span class="h-px flex-1 bg-rule"></span></div>`;
}

function modelInput(record) {
  return `<details class="mt-3 border-t border-rule pt-2">
    <summary class="cursor-pointer text-xs font-medium text-slate-600">What the model read</summary>
    <pre class="mt-2 font-sans text-xs whitespace-pre-wrap text-slate-700">${escape(record.text)}</pre></details>`;
}

function renderReview(record) {
  const box = document.getElementById("review");
  if (record.status === "approved") {
    box.innerHTML = agentBubble(`
      <p>Approved automatically. Risk ${percent(record.probability)} is below the hold line of ${percent(record.threshold)}, so no review was needed. Ask me anything about it.</p>
      ${modelInput(record)}`);
    return;
  }
  const review = record.review;
  if (!review) {
    box.innerHTML = agentBubble(`<span class="typing text-slate-600">Reviewing this transaction…</span>`);
    return;
  }
  let facts = "";
  for (const fact of review.facts) facts += `<li>${escape(fact)}</li>`;
  let guidelines = "";
  for (const g of review.guidelines) {
    guidelines += `<details class="py-0.5 text-xs">
      <summary class="cursor-pointer">${escape(g.doc_title)} <span class="text-slate-600">· ${escape(g.title)}</span></summary>
      <p class="mt-1 mb-2 whitespace-pre-line text-slate-700">${escape(g.text)}</p></details>`;
  }
  box.innerHTML = agentBubble(`
    <p class="mb-1 flex items-center gap-1.5 font-medium text-amber-800"><i class="ph ph-pause-circle" aria-hidden="true"></i>Why it was held</p>
    <p class="whitespace-pre-line">${escape(review.explanation)}</p>
    <p class="mt-1 text-xs text-slate-600">Written by a small AI model. Check it against the facts below.</p>
    <div class="mt-3 border-t border-rule pt-2">
      <div class="mb-1 text-xs font-medium text-slate-600">Facts, computed in code</div>
      <ul class="list-disc space-y-0.5 pl-5">${facts}</ul>
    </div>
    <details class="mt-3 border-t border-rule pt-2">
      <summary class="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-600">
        <i class="ph ph-book-open-text" aria-hidden="true"></i>${review.guidelines.length} guidelines cited</summary>
      <div class="mt-1">${guidelines}</div>
    </details>
    ${modelInput(record)}`);
}

function answerText(message) {
  const action = message.answer.action;
  if (action === "superseded") return "Closed: a decision was made.";
  if (action === "dismiss") return "You dismissed this.";
  for (const option of message.card.options) {
    if (option.action === action) return `You chose: ${option.label}`;
  }
  return `You chose: ${action}`;
}

// A decision card: the agent asks, the admin presses one option. Nothing happens before that.
function cardHtml(message, index) {
  const card = message.card;
  if (message.answer) {
    return `<div class="mt-3 border-t border-rule pt-2 text-xs text-slate-600">
      <span class="font-medium">${escape(card.question)}</span><br>
      <span class="inline-flex items-center gap-1"><i class="ph ph-check" aria-hidden="true"></i>${escape(answerText(message))}</span></div>`;
  }
  let buttons = "";
  let decides = false;
  for (const option of card.options) {
    const look = ACTIONS[option.action];
    const style = option.recommended
      ? look.solid
      : `border border-rule bg-white ${look.outline} hover:border-slate-500`;
    if (option.action !== "dismiss") decides = true;
    buttons += `<button type="button" data-answer="${index}" data-action="${option.action}"
      class="flex items-center gap-1.5 rounded-sm px-2.5 py-1 text-sm font-medium ${style}">
      <i class="ph ${look.icon}" aria-hidden="true"></i>${escape(option.label)}</button>`;
  }
  const note = decides
    ? `<input data-note-for="${index}" placeholder="Note for the case file (optional)"
        class="mt-2 w-full rounded-sm border border-rule bg-white px-2 py-1 text-xs placeholder:text-slate-500 focus:border-accent focus:outline-none">`
    : "";
  return `<div class="mt-3 rounded-sm border border-accent/40 bg-accent-soft/70 p-2.5">
    <div class="mb-1 flex items-center gap-1.5 text-xs font-medium text-accent"><i class="ph ph-hand-pointing" aria-hidden="true"></i>Needs your decision</div>
    <p class="mb-2 font-medium">${escape(card.question)}</p>
    <div class="flex flex-wrap gap-1.5">${buttons}</div>
    ${note}
    <p class="mt-2 text-xs text-slate-600">Nothing happens until you choose.</p>
  </div>`;
}

function renderChatLog(record) {
  // Keep any case note being typed into a card.
  const notes = {};
  for (const input of document.querySelectorAll("[data-note-for]")) notes[input.dataset.noteFor] = input.value;

  let html = "";
  for (let index = 0; index < record.chat.length; index += 1) {
    const message = record.chat[index];
    if (message.role === "admin") {
      html += humanBubble(message.content);
    } else if (message.role === "event") {
      html += eventLine(message.content);
    } else {
      let inner = `<p class="whitespace-pre-line">${escape(message.content)}</p>`;
      if (message.card) inner += cardHtml(message, index);
      html += agentBubble(inner);
    }
  }
  if (waitingFor === record.txn_id) {
    html += agentBubble(`<span data-typing class="typing text-slate-600">Typing…</span>`);
  }
  document.getElementById("chat-log").innerHTML = html;

  for (const [index, value] of Object.entries(notes)) {
    const input = document.querySelector(`[data-note-for="${index}"]`);
    if (input) input.value = value;
  }
  renderSuggestions(record);
  if (stickToBottom && (record.chat.length > 0 || waitingFor === record.txn_id)) {
    thread.scrollTop = thread.scrollHeight;
  }
}

function renderSuggestions(record) {
  const box = document.getElementById("suggestions");
  let asked = false;
  for (const message of record.chat) {
    if (message.role === "admin") asked = true;
  }
  if (asked || waitingFor === record.txn_id) {
    box.innerHTML = "";
    return;
  }
  let questions = SUGGESTIONS.decided;
  if (OPEN.includes(record.status)) questions = SUGGESTIONS.open;
  if (record.status === "approved") questions = SUGGESTIONS.approved;
  let html = "";
  for (const question of questions) {
    html += `<button type="button" data-question="${escape(question)}"
      class="rounded-sm border border-rule px-2 py-0.5 text-xs text-slate-700 hover:border-accent hover:text-accent">${escape(question)}</button>`;
  }
  box.innerHTML = html;
}

// While a case is open there is always a place to decide, card or not.
function renderDecideBar(record) {
  const bar = document.getElementById("decide-bar");
  if (!OPEN.includes(record.status)) {
    bar.hidden = true;
    bar.innerHTML = "";
    return;
  }
  const labels = { release: "Release", request_verification: "Request verification", block: "Block card" };
  let html = `<span class="mr-1 text-xs font-medium text-slate-600">Decide</span>`;
  for (const action of ["release", "request_verification", "block"]) {
    if (action === "request_verification" && record.status === "verification_requested") continue;
    const look = ACTIONS[action];
    html += `<button type="button" data-decide="${action}"
      class="flex items-center gap-1.5 rounded-sm border border-rule bg-white px-2 py-0.5 text-xs font-medium ${look.outline} hover:border-slate-500">
      <i class="ph ${look.icon}" aria-hidden="true"></i>${labels[action]}</button>`;
  }
  bar.innerHTML = html;
  bar.hidden = false;
}

async function decide(action) {
  showError("");
  stickToBottom = true;
  try {
    const record = await call(`/transactions/${selectedId}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, note: "" }),
    });
    applyRecord(record);
  } catch (error) {
    showError(`That did not go through: ${error.message}`);
  }
}

function showError(message) {
  const error = document.getElementById("panel-error");
  if (!error) return;
  error.textContent = message;
  error.hidden = !message;
}

// ---------- server calls ----------

async function call(path, options = {}) {
  const response = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
  return response.json();
}

async function loadAll() {
  const health = await call("/health");
  holdLine = health.threshold;
  document.getElementById("model").textContent = `${health.model} · holds at ${percent(holdLine)} risk`;
  renderHoldLine();
  const records = await call("/transactions?limit=500");
  records.reverse();
  for (const record of records) transactions.set(record.txn_id, record);
  setStream((await call("/stream")).running);
  updateFeed();
}

function setStream(running) {
  streamRunning = running;
  const icon = running ? "ph-pause" : "ph-play";
  const label = running ? "Pause stream" : "Start stream";
  document.getElementById("stream-button").innerHTML = `<i class="ph ${icon}" aria-hidden="true"></i>${label}`;
}

async function sendChat(message) {
  if (!message || waitingFor) return;
  const id = selectedId;
  const record = transactions.get(id);
  record.chat.push({ role: "admin", content: message });
  waitingFor = id;
  document.getElementById("chat-input").value = "";
  showError("");
  stickToBottom = true; // your own message always scrolls into view
  renderChatLog(record);
  try {
    await call(`/transactions/${id}/chat`, { method: "POST", body: JSON.stringify({ message }) });
  } catch (error) {
    if (selectedId === id) showError(`The agent did not answer: ${error.message}`);
  } finally {
    waitingFor = null;
    if (selectedId === id) renderChatLog(transactions.get(id));
  }
}

async function answerCard(index, action) {
  const input = document.querySelector(`[data-note-for="${index}"]`);
  const note = input ? input.value : "";
  showError("");
  stickToBottom = true;
  try {
    const record = await call(`/transactions/${selectedId}/chat/${index}/answer`, {
      method: "POST",
      body: JSON.stringify({ action, note }),
    });
    applyRecord(record);
  } catch (error) {
    showError(`That did not go through: ${error.message}`);
  }
}

function exportCsv() {
  const lines = ["txn_id,time,card_id,merchant,category,amount,risk,status"];
  for (const r of visibleRecords()) {
    const cells = [r.txn_id, r.time, r.card_id, r.merchant, r.category, r.amount, r.probability, r.status];
    const quoted = [];
    for (const cell of cells) {
      const text = String(cell);
      quoted.push(/[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text);
    }
    lines.push(quoted.join(","));
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  link.download = "transactions.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}

// ---------- live events ----------

function applyRecord(record) {
  transactions.set(record.txn_id, record);
  updateFeed();
  if (record.txn_id === selectedId) {
    renderCaseHead(record);
    renderDecideBar(record);
    renderChatLog(record);
  }
}

function connect() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${location.host}${API}/ws`);
  const status = document.getElementById("socket");
  socket.onopen = () => {
    status.innerHTML = `<span class="h-2 w-2 rounded-full bg-emerald-400"></span>live`;
  };
  socket.onclose = () => {
    status.innerHTML = `<span class="h-2 w-2 rounded-full bg-red-400"></span>reconnecting`;
    setTimeout(connect, 2000);
  };
  socket.onmessage = (event) => {
    const { type, data } = JSON.parse(event.data);
    if (type === "transaction") {
      transactions.set(data.txn_id, data);
      while (transactions.size > 500) transactions.delete(transactions.keys().next().value);
      updateFeed(data.txn_id);
    } else if (type === "status") {
      applyRecord(data);
    } else if (type === "review") {
      const record = transactions.get(data.txn_id);
      if (!record) return;
      record.review = data.review;
      if (data.txn_id === selectedId) renderReview(record);
    } else if (type === "chat") {
      const record = transactions.get(data.txn_id);
      if (!record) return;
      record.chat = data.chat;
      if (data.txn_id === selectedId) renderChatLog(record);
    }
  };
}

// ---------- user events ----------

function holdStill(element, part, onLeave) {
  element.addEventListener("mouseenter", () => {
    frozen[part] = true;
  });
  element.addEventListener("mouseleave", () => {
    frozen[part] = false;
    onLeave();
  });
}

holdStill(document.getElementById("feed"), "feed", () => {
  if (feedIsStale) renderRows();
});
holdStill(document.getElementById("tape"), "tape", () => {
  if (tapeIsStale) renderTape();
});

const rows = document.getElementById("rows");
rows.addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  if (row) openPanel(row.dataset.id, true);
});
rows.addEventListener("keydown", (event) => {
  const row = event.target.closest("tr");
  if (!row) return;
  let next = null;
  if (event.key === "ArrowDown") next = row.nextElementSibling;
  if (event.key === "ArrowUp") next = row.previousElementSibling;
  if (next) {
    event.preventDefault();
    openPanel(next.dataset.id, false);
    next.focus();
  } else if (event.key === "Enter") {
    event.preventDefault();
    openPanel(row.dataset.id, true);
  }
});

document.getElementById("tape").addEventListener("click", (event) => {
  const bar = event.target.closest("button");
  if (bar) openPanel(bar.dataset.id, true);
});

document.getElementById("head-row").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const key = button.dataset.sort;
  if (view.sortKey === key) {
    view.sortDir = view.sortDir === "asc" ? "desc" : "asc";
  } else {
    view.sortKey = key;
    view.sortDir = ["time", "amount", "risk"].includes(key) ? "desc" : "asc";
  }
  renderHeadRow();
  renderRows();
});

const search = document.getElementById("search");
search.addEventListener("input", () => {
  view.search = search.value.trim().toLowerCase();
  renderRows();
});
search.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    search.value = "";
    view.search = "";
    renderRows();
  }
});
document.addEventListener("keydown", (event) => {
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (event.key === "/" && !typing) {
    event.preventDefault();
    search.focus();
  }
});

document.getElementById("status-filter").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  view.status = button.dataset.status;
  renderStatusFilter();
  renderRows();
});

document.getElementById("category").addEventListener("change", (event) => {
  view.category = event.target.value;
  renderRows();
});

document.getElementById("above-hold").addEventListener("change", (event) => {
  view.aboveHold = event.target.checked;
  renderRows();
});

function clearFilters() {
  view.search = "";
  view.status = "all";
  view.category = "all";
  view.aboveHold = false;
  search.value = "";
  document.getElementById("category").value = "all";
  document.getElementById("above-hold").checked = false;
  renderStatusFilter();
  renderRows();
}
document.getElementById("clear-filters").addEventListener("click", clearFilters);
document.getElementById("empty").addEventListener("click", (event) => {
  if (event.target.closest("[data-clear]")) clearFilters();
});

document.getElementById("export").addEventListener("click", exportCsv);

document.getElementById("stream-button").addEventListener("click", async () => {
  const result = await call(streamRunning ? "/stream/stop" : "/stream/start", { method: "POST" });
  setStream(result.running);
});

const panel = document.getElementById("panel");
panel.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.answer) answerCard(Number(button.dataset.answer), button.dataset.action);
  if (button.dataset.decide) decide(button.dataset.decide);
  if (button.dataset.question) sendChat(button.dataset.question);
});
panel.addEventListener("submit", (event) => {
  event.preventDefault();
  sendChat(document.getElementById("chat-input").value.trim());
});

renderHeadRow();
renderStatusFilter();
renderCategoryFilter();
loadAll();
connect();
