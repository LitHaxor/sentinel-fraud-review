const API = "/api/v1";
const transactions = new Map();
let selectedId = null;
let filter = "all";
let streamRunning = false;
let waitingForReply = false;

const STATUS = {
  approved: { label: "Approved", style: "bg-slate-100 text-slate-600" },
  held: { label: "On hold", style: "bg-amber-100 text-amber-800" },
  verification_requested: { label: "Verifying", style: "bg-sky-100 text-sky-800" },
  released: { label: "Released", style: "bg-emerald-100 text-emerald-800" },
  blocked: { label: "Blocked", style: "bg-rose-100 text-rose-800" },
};
const OPEN = ["held", "verification_requested"];

function escape(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function money(amount) {
  return "$" + amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function clock(iso) {
  return iso.slice(11, 16);
}

function badge(status) {
  const s = STATUS[status];
  return `<span class="rounded-full px-2 py-0.5 text-xs font-medium ${s.style}">${s.label}</span>`;
}

function riskBar(record) {
  const percent = Math.round(record.probability * 100);
  const color = record.probability >= record.threshold ? "bg-rose-500" : "bg-slate-300";
  return `<div class="flex items-center gap-2">
    <div class="h-1.5 w-16 rounded-full bg-slate-100"><div class="h-1.5 rounded-full ${color}" style="width:${percent}%"></div></div>
    <span class="w-8 text-xs tabular-nums text-slate-500">${percent}%</span></div>`;
}

// ---------- rendering ----------

function visible(record) {
  if (filter === "open") return OPEN.includes(record.status);
  if (filter === "decided") return ["released", "blocked"].includes(record.status);
  return true;
}

function renderRows(newId) {
  const records = [...transactions.values()].reverse().filter(visible);
  document.getElementById("empty").hidden = records.length > 0;
  document.getElementById("rows").innerHTML = records
    .map((r) => {
      const selected = r.txn_id === selectedId ? "bg-slate-100" : "hover:bg-slate-50";
      const arrive = r.txn_id === newId ? "arrive" : "";
      return `<tr data-id="${r.txn_id}" class="cursor-pointer border-t border-slate-100 ${selected} ${arrive}">
        <td class="px-4 py-2 tabular-nums text-slate-500">${clock(r.time)}</td>
        <td class="px-2 py-2 font-mono text-xs">${escape(r.card_id)}</td>
        <td class="px-2 py-2"><div class="truncate max-w-[220px]">${escape(r.merchant)}</div>
          <div class="text-xs text-slate-400">${escape(r.category)}</div></td>
        <td class="px-2 py-2 text-right tabular-nums">${money(r.amount)}</td>
        <td class="px-2 py-2">${riskBar(r)}</td>
        <td class="px-4 py-2">${badge(r.status)}</td>
      </tr>`;
    })
    .join("");
}

function renderStats() {
  const records = [...transactions.values()];
  const count = (test) => records.filter(test).length;
  const injected = count((r) => r.injected_fraud);
  const caught = count((r) => r.injected_fraud && r.status !== "approved");
  const falseAlarms = count((r) => r.injected_fraud === false && r.status !== "approved");
  const tiles = [
    ["Transactions", records.length],
    ["Needs review", count((r) => OPEN.includes(r.status))],
    ["Released", count((r) => r.status === "released")],
    ["Blocked", count((r) => r.status === "blocked")],
    ["Injected fraud caught", injected ? `${caught} / ${injected}` : "–"],
    ["Legit held", falseAlarms],
  ];
  document.getElementById("stats").innerHTML = tiles
    .map(([label, value]) => `<div class="rounded-lg border border-slate-200 bg-white px-4 py-3">
      <div class="text-xs text-slate-500">${label}</div>
      <div class="text-xl font-semibold tabular-nums">${value}</div></div>`)
    .join("");
}

function renderFilters() {
  document.querySelectorAll("#filters button").forEach((button) => {
    const active = button.dataset.filter === filter;
    button.className = `rounded px-2 py-1 ${active ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"}`;
  });
}

function renderReview(record) {
  const review = record.review;
  if (record.status === "approved") {
    return `<p class="text-sm text-slate-500">The model scored this ${Math.round(record.probability * 100)}%,
      below the hold line of ${Math.round(record.threshold * 100)}%, so it went through.</p>`;
  }
  if (!review) {
    return `<p class="text-sm text-slate-500">The assistant is reviewing this transaction…</p>`;
  }
  const facts = review.facts.map((fact) => `<li>${escape(fact)}</li>`).join("");
  const guidelines = review.guidelines
    .map((g) => `<details class="rounded border border-slate-200 px-3 py-2">
      <summary class="cursor-pointer text-sm">${escape(g.doc_title)} · <span class="text-slate-500">${escape(g.title)}</span></summary>
      <p class="mt-2 whitespace-pre-line text-xs text-slate-600">${escape(g.text)}</p></details>`)
    .join("");
  return `
    <div class="rounded-md bg-amber-50 p-3">
      <div class="mb-1 text-xs font-semibold uppercase tracking-wide text-amber-800">Why it was held</div>
      <p class="mb-2 text-xs text-amber-700">Written by a small AI model. Check it against the facts below.</p>
      <p class="whitespace-pre-line text-sm">${escape(review.explanation)}</p>
      <p class="mt-2 text-sm"><span class="font-medium">Recommendation:</span> ${escape(review.recommendation)}</p>
      <p class="mt-1 text-xs text-amber-800">The AI only recommends. You decide.</p>
    </div>
    <div>
      <div class="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Facts (computed in code)</div>
      <ul class="list-disc space-y-1 pl-5 text-sm">${facts}</ul>
    </div>
    <div>
      <div class="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Guidelines cited</div>
      <div class="space-y-1">${guidelines}</div>
    </div>`;
}

function renderChat(record) {
  if (record.status === "approved") return "";
  const messages = record.chat
    .map((m) => {
      const mine = m.role === "admin";
      return `<div class="flex ${mine ? "justify-end" : ""}">
        <div class="max-w-[85%] whitespace-pre-line rounded-lg px-3 py-2 text-sm ${mine ? "bg-slate-900 text-white" : "bg-slate-100"}">${escape(m.content)}</div></div>`;
    })
    .join("");
  const typing = waitingForReply ? `<p class="text-xs text-slate-400">Assistant is typing…</p>` : "";
  return `<div>
    <div class="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Ask the assistant</div>
    <div id="chat-log" class="mb-2 max-h-64 space-y-2 overflow-y-auto">${messages}${typing}</div>
    <form id="chat-form" class="flex gap-2">
      <input id="chat-input" class="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm" placeholder="e.g. How do I verify this with the customer?" autocomplete="off">
      <button class="rounded-md bg-slate-900 px-3 py-1.5 text-sm text-white hover:bg-slate-700">Send</button>
    </form></div>`;
}

function renderActions(record) {
  if (!OPEN.includes(record.status)) {
    if (!record.decision) return "";
    return `<p class="text-sm text-slate-600">Decision: <span class="font-medium">${escape(record.decision.action.replace("_", " "))}</span>
      ${record.decision.note ? "– " + escape(record.decision.note) : ""}</p>`;
  }
  return `<div class="space-y-2 border-t border-slate-200 pt-3">
    <input id="note" class="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm" placeholder="Case note (optional)">
    <div class="flex flex-wrap gap-2">
      <button data-action="release" class="rounded-md bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700">Release</button>
      <button data-action="request_verification" class="rounded-md bg-sky-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-700">Request verification</button>
      <button data-action="block" class="rounded-md bg-rose-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-rose-700">Block card</button>
    </div></div>`;
}

function renderPanel() {
  const panel = document.getElementById("panel");
  const record = transactions.get(selectedId);
  if (!record) {
    panel.innerHTML = `<p class="px-4 py-10 text-center text-sm text-slate-400">Select a transaction to review it.</p>`;
    return;
  }
  panel.innerHTML = `
    <div class="flex items-start gap-3 border-b border-slate-200 px-4 py-3">
      <div class="mr-auto">
        <div class="text-lg font-semibold tabular-nums">${money(record.amount)}</div>
        <div class="text-sm text-slate-500">${escape(record.merchant)} · ${escape(record.category)} · ${escape(record.card_id)}</div>
      </div>
      ${badge(record.status)}
    </div>
    <div class="max-h-[calc(100vh-280px)] space-y-4 overflow-y-auto px-4 py-3">
      ${renderReview(record)}
      <details><summary class="cursor-pointer text-xs text-slate-500">What the model read</summary>
        <pre class="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs">${escape(record.text)}</pre></details>
      ${renderChat(record)}
      ${renderActions(record)}
    </div>`;
  const log = document.getElementById("chat-log");
  if (log) log.scrollTop = log.scrollHeight;
}

function renderAll(newId) {
  renderStats();
  renderRows(newId);
  renderPanel();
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
  document.getElementById("model").textContent = `model: ${health.model} · hold at ${Math.round(health.threshold * 100)}%`;
  const records = await call("/transactions?limit=500");
  records.reverse().forEach((r) => transactions.set(r.txn_id, r));
  setStream((await call("/stream")).running);
  renderAll();
}

function setStream(running) {
  streamRunning = running;
  document.getElementById("stream-button").textContent = running ? "Pause stream" : "Start stream";
}

function connect() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${location.host}${API}/ws`);
  const status = document.getElementById("socket");
  socket.onopen = () => (status.innerHTML = `<span class="h-2 w-2 rounded-full bg-emerald-500"></span>live`);
  socket.onclose = () => {
    status.innerHTML = `<span class="h-2 w-2 rounded-full bg-rose-500"></span>reconnecting`;
    setTimeout(connect, 2000);
  };
  socket.onmessage = (event) => {
    const { type, data } = JSON.parse(event.data);
    if (type === "transaction" || type === "status") {
      transactions.set(data.txn_id, data);
      while (transactions.size > 500) transactions.delete(transactions.keys().next().value);
      renderAll(type === "transaction" ? data.txn_id : null);
    } else if (type === "review") {
      const record = transactions.get(data.txn_id);
      if (record) record.review = data.review;
      renderAll();
    } else if (type === "chat") {
      const record = transactions.get(data.txn_id);
      if (record) record.chat = data.chat;
      if (data.txn_id === selectedId) renderPanel();
    }
  };
}

// ---------- events ----------

document.getElementById("rows").addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  if (!row) return;
  selectedId = row.dataset.id;
  renderRows();
  renderPanel();
});

document.getElementById("filters").addEventListener("click", (event) => {
  if (!event.target.dataset.filter) return;
  filter = event.target.dataset.filter;
  renderFilters();
  renderRows();
});

document.getElementById("stream-button").addEventListener("click", async () => {
  const result = await call(streamRunning ? "/stream/stop" : "/stream/start", { method: "POST" });
  setStream(result.running);
});

document.getElementById("panel").addEventListener("click", async (event) => {
  const action = event.target.dataset.action;
  if (!action) return;
  const note = document.getElementById("note").value;
  try {
    const record = await call(`/transactions/${selectedId}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, note }),
    });
    transactions.set(record.txn_id, record);
    renderAll();
  } catch (error) {
    alert(error.message);
  }
});

document.getElementById("panel").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("chat-input");
  const message = input.value.trim();
  if (!message || waitingForReply) return;
  const record = transactions.get(selectedId);
  record.chat.push({ role: "admin", content: message });
  waitingForReply = true;
  renderPanel();
  try {
    await call(`/transactions/${selectedId}/chat`, { method: "POST", body: JSON.stringify({ message }) });
  } catch (error) {
    alert(error.message);
  } finally {
    waitingForReply = false;
    renderPanel();
  }
});

renderFilters();
loadAll();
connect();
