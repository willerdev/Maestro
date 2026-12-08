const login = document.querySelector("#login");
const home = document.querySelector("#home");
const notice = document.querySelector("#notice");
const signout = document.querySelector("#signout");
const sheet = document.querySelector("#sheet");
const form = document.querySelector("#action-form");
const receipt = document.querySelector("#receipt");
let mfaToken = "";
let homeBody = null;
let action = null;
let generation = 0;

function headers(json) {
  const value = { "X-Tradeguard-Request": "1" };
  if (json) value["Content-Type"] = "application/json";
  return value;
}

function errorText(body, fallback) {
  const detail = body && body.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const text = detail.map((item) => item.msg || item.message || "").filter(Boolean).join(" ");
    if (text) return text;
  }
  return fallback;
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      credentials: "include",
      headers: headers(Boolean(options.body)),
      ...options,
    });
  } catch {
    throw new Error("The wallet did not answer. Check your connection and try again.");
  }
  const text = await response.text();
  let body = {};
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error(
        response.ok
          ? "The wallet returned an unexpected response. Refresh and try again."
          : "The default wallet did not answer. Try again in a moment."
      );
    }
  }
  if (!response.ok) throw new Error(errorText(body, "That did not go through"));
  return body;
}

function showNotice(text) {
  notice.hidden = !text;
  notice.textContent = text || "";
}

function signedIn(on) {
  login.hidden = on;
  home.hidden = !on;
  signout.hidden = !on;
  const opening = on && !document.body.classList.contains("in");
  document.body.classList.toggle("in", on);
  document.querySelector("#menu").hidden = !on;
  if (opening) showView("wallet");
  else if (!on) document.querySelector("#title").textContent = "Sign in";
  paintTheme();
}

const savedTheme = localStorage.getItem("maestro-phone-theme") === "dark" ? "dark" : "light";
document.body.classList.toggle("gate-dark", savedTheme === "dark");

function money(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value || "0");
  return number.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function coinName(value) {
  if (!value || value === "usdttrc20" || value === "usdt") return "USDT";
  return String(value).toUpperCase();
}

function statusText(row) {
  if (row.direction === "withdraw" && row.status === "paused") return "Paused";
  if (row.direction === "withdraw" && (row.status === "requested" || row.status === "pending")) return "Processing internal transactions";
  if (row.direction === "deposit" && row.status === "pending") return "Waiting for payment";
  if (row.status === "requested") return "Waiting for approval";
  if (row.status === "pending") return "Sending";
  if (row.status === "posted") return row.direction === "deposit" ? "Added" : "Sent";
  if (row.status === "rejected" || row.status === "failed") return "Rejected";
  return row.status || "";
}

function statusClass(row) {
  const text = statusText(row).toLowerCase();
  if (text === "added" || text === "sent") return "ok";
  if (text.startsWith("processing") || text === "paused" || text.includes("waiting") || text === "sending") return "wait";
  return "";
}

function directionText(row) {
  if (row.purpose_label) return row.purpose_label;
  if (row.direction === "withdraw") return "Withdrawal";
  if (row.direction === "contract") return "Contract";
  if (row.direction === "expense") return "Expense";
  if (row.direction === "mining_upgrade") return "Mining upgrade";
  return "Deposit";
}

function incomingTransfer(row) {
  return !["withdraw", "expense", "contract", "mining_upgrade"].includes(row.direction);
}

function whenText(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 16).replace("T", " ");
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function miningAccounts() {
  return (homeBody?.accounts || []).filter((account) => account.action === "convert");
}

const SECTIONS = {
  trading: [["accounts", "Accounts"], ["trades", "Trades"], ["journal", "Journal"]],
  wallet: [["wallet", "Wallet"], ["funds", "Funds"]],
  connect: [["contracts", "Contracts"], ["passprops", "Pass Props"], ["coin", "Project Coin"], ["investment", "Investment"], ["servers", "Servers"]],
  more: [["more", "More"], ["settings", "Settings"], ["payments", "Payments"], ["telegram", "Telegram"], ["approvals", "Approvals"], ["webhooks", "Webhooks"]],
};
const TITLES = { more: "More", wallet: "Wallet", funds: "Funds", accounts: "Accounts", trades: "Trades", journal: "Journal", contracts: "Contracts", passprops: "Pass Props", coin: "Project Coin", investment: "Investment", servers: "Servers", payments: "Payments", telegram: "Telegram", webhooks: "Webhooks", approvals: "Approvals", settings: "Settings" };

function groupFor(section) {
  return Object.keys(SECTIONS).find((group) => SECTIONS[group].some(([id]) => id === section)) || "wallet";
}

function visibleItems(group) {
  return SECTIONS[group].filter(([id]) => (id !== "webhooks" && id !== "approvals") || Boolean(homeBody?.user?.admin));
}

function showView(name) {
  const group = groupFor(name);
  const items = visibleItems(group);
  const section = items.some(([id]) => id === name) ? name : items[0][0];
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== section;
  });
  document.querySelectorAll("#menu button").forEach((button) => {
    button.classList.toggle("on", button.dataset.group === group);
  });
  const subnav = document.querySelector("#subnav");
  if (group === "more") {
    subnav.hidden = section === "more";
    subnav.innerHTML = section === "more" ? "" : `<button type="button" data-section="more">Back</button>`;
  } else {
    subnav.hidden = items.length < 2;
    subnav.innerHTML = items.map(([id, label]) => `<button type="button" data-section="${id}" class="${id === section ? "on" : ""}">${label}</button>`).join("");
  }
  document.querySelector("#title").textContent = TITLES[section] || "Wallet";
  const loaders = {
    funds: loadFunds,
    trades: loadTrades,
    journal: loadJournal,
    passprops: loadPassProps,
    payments: loadPayments,
    telegram: loadTelegram,
    webhooks: loadWebhooks,
    approvals: loadApprovals,
    contracts: loadContractsPanel,
    settings: loadSettings,
    servers: loadServers,
    investment: loadInvestment,
  };
  if (loaders[section]) loaders[section]().catch((error) => showNotice(error.message));
}

async function loadContractsPanel() {
  await load();
  await loadTopups();
}

function renderInvestment(body) {
  if (!body) return;
  const funds = document.querySelector("#investment-funds");
  if (funds) funds.textContent = money(body.operational_funds || "0");
  const enabled = Boolean(body.investment_project);
  const closing = Boolean(body.investment_closing);
  const hours = Number(body.investment_hours_left || 0);
  const status = document.querySelector("#investment-status");
  const note = document.querySelector("#investment-note");
  const help = document.querySelector("#investment-help");
  const enableBtn = document.querySelector("#investment-enable");
  const disableBtn = document.querySelector("#investment-disable");
  const returnBtn = document.querySelector("#investment-return");
  if (status) {
    status.textContent = closing ? `Closing · ${hours || 1}h left` : enabled ? "On · 10% working days" : "Off";
  }
  if (note) {
    if (closing) {
      note.textContent = "Investment is closing. Return operational funds to the USDT wallet within 24 hours.";
    } else if (enabled) {
      note.textContent = "Funding deposits not on a contract earn 10% on working days. Daily profit is credited to Available USDT and can be withdrawn normally.";
    } else {
      note.textContent = "Enable to earn 10% on working days from funding deposits not on a contract.";
    }
  }
  if (help) {
    help.textContent = closing
      ? "Tap Return funds to move Investment back into the spendable USDT wallet. If the window ends first, Investment turns off and the funds unlock automatically."
      : "While Investment is on, operational funds stay in the product. Disable it when you want them back; you then have 24 hours to return them to the USDT wallet.";
  }
  if (enableBtn) enableBtn.hidden = enabled;
  if (disableBtn) disableBtn.hidden = !enabled || closing;
  if (returnBtn) returnBtn.hidden = !closing;
}

async function loadInvestment() {
  renderInvestment(homeBody || {});
}

function formatServerDate(value) {
  if (!value) return "—";
  const stamp = new Date(value);
  if (Number.isNaN(stamp.getTime())) return String(value).slice(0, 10);
  return stamp.toLocaleDateString();
}

function serverStatusLabel(row) {
  if (row.status === "expired") return "Expired";
  if (row.expiring_soon) return row.days_left <= 1 ? "Expires tomorrow" : `Expires in ${row.days_left} days`;
  return `${row.days_left} days left`;
}

function renderMiningServers(rows) {
  const html = (rows || []).map((row) => `
    <article class="account ${row.status === "expired" ? "server-expired" : row.expiring_soon ? "server-warn" : ""}">
      <strong>${escapeHtml(row.label || row.ip_address)}</strong>
      <span class="meta">${escapeHtml(row.ip_address)}${row.hostname ? ` · ${escapeHtml(row.hostname)}` : ""}</span>
      <span class="meta">${escapeHtml(row.specs || "No specs")}</span>
      <span class="meta">Expires ${escapeHtml(formatServerDate(row.expires_at))}</span>
      <span class="meta">${row.online ? `Online · CPU ${Number(row.cpu_percent || 0).toFixed(0)}% · RAM ${Number(row.ram_percent || 0).toFixed(0)}%` : "Offline · start Windows agent"}</span>
      <span class="pill">${row.online ? "Online" : escapeHtml(serverStatusLabel(row))}</span>
      <button class="ghost" type="button" data-action="reveal-agent-token" data-id="${escapeHtml(row.id)}">Show agent token</button>
      <button class="ghost" type="button" data-action="restart-agent" data-id="${escapeHtml(row.id)}">Restart agent</button>
    </article>`).join("") || `<p class="muted">No mining server registered yet. Add Project Coin to save the server IP, specs, and expire date.</p>`;
  document.querySelectorAll("#mining-servers, #wallet-mining-servers").forEach((box) => {
    box.innerHTML = html;
  });
}

async function loadServers() {
  const box = document.querySelector("#servers");
  const rows = await api("/api/v1/chain/mining/plans");
  const servers = (rows || []).filter((row) => row.kind === "server");
  box.innerHTML = servers.map((row) => `
    <article class="server-card ${row.active ? "on" : ""}">
      <div class="server-top">
        <div>
          <p class="label">${escapeHtml(row.tier)}</p>
          <strong>${escapeHtml(row.name)}</strong>
        </div>
        <p class="server-price">${money(row.price)} USDT</p>
      </div>
      <div class="server-specs">
        <p><span>vCPU</span><strong>${escapeHtml(row.vcpu)}</strong></p>
        <p><span>Memory</span><strong>${escapeHtml(row.memory_gb)} GB</strong></p>
        <p><span>Disk</span><strong>${escapeHtml(row.disk_gb)} GB</strong></p>
      </div>
      <p class="meta">About ${escapeHtml(row.estimate_daily_pcoin)} PCoin a day · ${money(row.estimate_daily_usdt)} USDT. Over ${escapeHtml(String(row.duration_days))} days, about ${escapeHtml(row.estimate_term_pcoin)} PCoin · ${money(row.estimate_term_usdt)} USDT.</p>
      ${row.active ? `<span class="pill">Rented</span>` : `<button class="primary" type="button" data-action="rent-server" data-id="${row.id}" data-name="${escapeHtml(row.name)}" data-price="${escapeHtml(row.price)}">Rent with wallet</button>`}
    </article>`).join("") || `<p class="muted">No virtual servers are listed yet.</p>`;
}

let rentChoice = "";

async function loadTopups() {
  const box = document.querySelector("#topups");
  const rows = await api("/api/v1/mobile/contracts/topups");
  box.innerHTML = (rows || []).map((row) => `
    <article class="account">
      <strong>${money(row.amount)} USDT</strong>
      <span class="meta">${escapeHtml(row.earned_on || "Today")}${row.address ? ` · ${escapeHtml(row.address)}` : ""}</span>
      <span class="pill">${escapeHtml(row.status)}</span>
      ${row.status === "waiting" && !row.backdated ? `<button class="ghost" type="button" data-action="verify-topup" data-id="${row.id}">Verify wallet</button>` : ""}
    </article>`).join("") || `<p class="muted">No direct contract top-ups yet.</p>`;
}

async function loadSettings() {
  const body = await api("/api/v1/setup/status");
  document.querySelector("#mfa-state").textContent = body.mfa_enabled ? "On" : "Off";
  document.querySelector("#mfa-setup").hidden = Boolean(body.mfa_enabled);
  document.querySelector("#mfa-secret").textContent = body.mfa_secret || "Open this page again to load the key.";
}

async function loadFunds() {
  const ledgerBox = document.querySelector("#ledger");
  const fundBox = document.querySelector("#funds");
  let ledger = null;
  let funds = [];
  try {
    [ledger, funds] = await Promise.all([api("/api/v1/ledger"), api("/api/v1/funds")]);
  } catch (error) {
    ledgerBox.innerHTML = `<p class="muted">${escapeHtml(error.message)}</p>`;
    fundBox.innerHTML = "";
    return;
  }
  const accounts = ledger.accounts || [];
  ledgerBox.innerHTML = accounts.length
    ? `<article class="account"><strong>${ledger.balanced ? "Books balanced" : "Books out of balance"}</strong>${accounts.map((row) => `<p class="meta">${escapeHtml(row.code)} ${escapeHtml(row.name)} · ${escapeHtml(row.balance)}</p>`).join("")}</article>`
    : `<p class="muted">No posted movements yet.</p>`;
  fundBox.innerHTML = listOrEmpty(funds, (fund) => `
    <article class="account">
      <strong>${escapeHtml(fund.name)}</strong>
      <p class="meta">Equity ${escapeHtml(fund.aum)} ${escapeHtml(fund.base_currency)}</p>
      <p class="meta">Unit price ${escapeHtml(fund.unit_price)} · Units ${escapeHtml(fund.units_outstanding)}</p>
    </article>
  `, "No funds yet. Funds are created in the desk software.");
}

function listOrEmpty(rows, card, empty) {
  return rows.length ? rows.map(card).join("") : `<p class="muted">${empty}</p>`;
}

async function loadTrades() {
  const body = await api("/api/v1/trades");
  const rows = body.trades || [];
  document.querySelector("#trades").innerHTML = listOrEmpty(rows, (row) => `
    <article class="account">
      <strong>${escapeHtml(row.symbol)} · ${escapeHtml(row.direction)}</strong>
      <span class="meta">${escapeHtml(row.account_name || "")} · lot ${escapeHtml(row.lot)}</span>
      <span class="pill">${escapeHtml(row.floating_pl ?? "")}</span>
    </article>`, "No open trades.");
}

async function loadJournal() {
  const accounts = await api("/api/v1/journal/accounts");
  if (!accounts.length) {
    document.querySelector("#journal").innerHTML = `<p class="muted">No trading account to journal yet.</p>`;
    return;
  }
  const journal = await api(`/api/v1/journal?account_id=${accounts[0].id}`);
  const summary = journal.summary || {};
  const days = (journal.days || []).slice(0, 8);
  document.querySelector("#journal").innerHTML = `
    <article class="account"><strong>${escapeHtml(journal.account_name || accounts[0].display_name)}</strong><span class="meta">Net ${escapeHtml(summary.net || "0")} ${escapeHtml(journal.currency || "")} · ${escapeHtml(summary.trades || 0)} trades</span></article>
    ${listOrEmpty(days, (day) => `<article class="account"><strong>${escapeHtml(String(day.date).slice(0, 10))}</strong><span class="meta">${escapeHtml(day.trade_count)} trades · ${escapeHtml(day.net)}</span><span class="pill ${day.result === "profit" ? "ok" : day.result === "loss" ? "wait" : ""}">${escapeHtml(day.result)}</span></article>`, "No closed days yet.")}`;
}

async function loadPassProps() {
  const rows = (await api("/api/v1/accounts")).filter((row) => row.connection_method === "passprop");
  document.querySelector("#passprops").innerHTML = listOrEmpty(rows, (row) => `
    <article class="account">
      <strong>${escapeHtml(row.passprop?.firm_name || row.display_name)}</strong>
      <span class="meta">${escapeHtml(row.passprop?.account_size || row.account_number)} · ${escapeHtml(row.equity || "")} ${escapeHtml(row.currency || "")}</span>
      <span class="pill">${escapeHtml(row.status)}</span>
    </article>`, "No Pass Props account yet. Add one in the desk software.");
}

async function loadPayments() {
  const rows = await api("/api/v1/payments");
  document.querySelector("#payments").innerHTML = listOrEmpty(rows, (row) => `
    <article class="account">
      <strong>${escapeHtml(row.purpose || "Payment")} · ${escapeHtml(row.price_amount)} ${escapeHtml(row.price_currency)}</strong>
      <span class="meta">${escapeHtml(row.provider || "")}</span>
      <span class="pill">${escapeHtml(row.status)}</span>
    </article>`, "No payments yet.");
}

async function loadTelegram() {
  const body = await api("/api/v1/telegram/notify");
  const form = document.querySelector("#telegram-form");
  form.app_id.value = body.app_id || "";
  form.chat_id.value = body.chat_id || "";
  form.api_hash.required = !body.api_hash_set;
  form.bot_token.required = !body.bot_token_set;
  form.api_hash.placeholder = body.api_hash_set ? "Saved. Leave blank to keep it" : "From my.telegram.org";
  form.bot_token.placeholder = body.bot_token_set ? "Saved. Leave blank to keep it" : "From BotFather";
  const state = document.querySelector("#telegram-state");
  state.textContent = body.connected ? "Connected" : "Not connected";
  state.classList.toggle("ok", Boolean(body.connected));
}

document.querySelector("#telegram-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const error = document.querySelector("#telegram-error");
  const button = document.querySelector("#telegram-save");
  const data = new FormData(form);
  error.hidden = true;
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    await api("/api/v1/telegram/notify", {
      method: "PUT",
      body: JSON.stringify({
        app_id: String(data.get("app_id") || "").trim(),
        api_hash: String(data.get("api_hash") || "").trim(),
        bot_token: String(data.get("bot_token") || "").trim(),
        chat_id: String(data.get("chat_id") || "").trim(),
      }),
    });
    form.api_hash.value = "";
    form.bot_token.value = "";
    showNotice("Telegram connected.");
    await loadTelegram();
  } catch (err) {
    error.hidden = false;
    error.textContent = err.message;
  } finally {
    button.disabled = false;
    button.textContent = "Save and connect";
  }
});

document.querySelector("#telegram-test").addEventListener("click", async () => {
  const button = document.querySelector("#telegram-test");
  button.disabled = true;
  try {
    await api("/api/v1/telegram/notify/test", { method: "POST" });
    showNotice("Test sent. Check Telegram.");
  } catch (err) {
    showNotice(err.message);
  } finally {
    button.disabled = false;
  }
});

async function loadWebhooks() {
  const rows = (await api("/api/v1/accounts")).filter((row) => row.connection_method === "webhook");
  document.querySelector("#webhooks").innerHTML = listOrEmpty(rows, (row) => `
    <article class="account"><strong>${escapeHtml(row.display_name)}</strong><span class="meta">${escapeHtml(row.account_number)}</span><span class="pill">${escapeHtml(row.status)}</span></article>`, "No webhook accounts.");
}

function minedCards(days) {
  return days.map((row) => `
      <article class="account">
        <strong>${escapeHtml(row.date)}</strong>
        <span class="meta">${escapeHtml(row.pcoin)} PCoin · ${money(row.usdt)} USDT</span>
        <span class="pill">${row.can_convert ? "Ready" : "Working"}</span>
        ${row.can_convert ? `<button class="primary" type="button" data-action="convert-mined" data-amount="${escapeHtml(row.convertible || row.pcoin)}">Convert to USDT wallet</button>` : `<span class="meta">This coin converts after it has worked for 24 hours.</span>`}
      </article>`).join("") || `<p class="muted">No mined coin is waiting on this wallet.</p>`;
}

function accountButton(account) {
  if (account.action === "convert") return `<button class="ghost" type="button" data-action="convert" data-id="${account.id}">Convert to USDT</button>`;
  if (account.action === "contract") return `<button class="ghost" type="button" data-action="fund" data-id="${account.id}">Transfer in</button>`;
  if (account.method === "local_mt5") return `<p class="meta">MT5 ${escapeHtml(account.number)} · ${escapeHtml(account.status)}</p>`;
  return `<p class="meta">Shown from the broker. Cash moves through the USDT wallet.</p>`;
}

function accountCard(account) {
  return `
    <article class="account">
      <strong>${escapeHtml(account.name)}</strong>
      <span class="meta">${money(account.balance)} ${account.currency}</span>
      <span class="pill">${account.status}</span>
      ${accountButton(account)}
    </article>
  `;
}

function render(body) {
  homeBody = body;
  document.querySelector("#who").hidden = false;
  document.querySelector("#who").textContent = body.user.full_name || body.user.email;
  const moreAdmin = document.querySelector("#more-admin");
  if (moreAdmin) moreAdmin.hidden = !body.user.admin;
  document.querySelector("#usdt").textContent = money(body.usdt);
  const closing = Boolean(body.investment_closing);
  const roiMode = Boolean(body.roi_mode) && !closing;
  const todayProfit = document.querySelector("#today-profit");
  if (todayProfit) todayProfit.textContent = money(body.today_profit || body.usdt || "0");
  const operational = document.querySelector("#operational-funds");
  if (operational) operational.textContent = money(body.operational_funds || "0");
  const pnl = document.querySelector("#pnl");
  if (pnl) pnl.textContent = money(body.pnl || "0");
  const availableNote = document.querySelector("#available-note");
  if (availableNote) {
    if (closing) {
      availableNote.textContent = "Investment closing · USDT wallet still withdrawable";
    } else if (roiMode) {
      availableNote.textContent = "USDT wallet balance";
    } else {
      availableNote.textContent = "Spendable USDT wallet";
    }
  }
  const pnlNote = document.querySelector("#pnl-note");
  if (pnlNote) {
    if (roiMode) {
      pnlNote.textContent = "Daily 10% shows in Available";
    } else {
      pnlNote.textContent = "Contract and mining deposits";
    }
  }
  const spendableLine = document.querySelector("#spendable-line");
  if (spendableLine) spendableLine.hidden = true;
  document.querySelector("#pcoin").textContent = `${body.pcoin} PCoin`;
  document.querySelector("#pcoin-usdt").textContent = `≈ ${money(body.pcoin_usdt)} USDT`;
  document.querySelector("#rate").textContent = body.rate || "";
  const payout = document.querySelector("#payout-address");
  payout.textContent = body.payout_address || "Not set";
  payout.classList.toggle("muted", !body.payout_address);
  renderMiningServers(body.mining_servers || []);
  renderInvestment(body);
  const mining = body.accounts.filter((account) => account.action === "convert");
  const coinEmpty = `<p class="muted">No Project Coin account on this login.</p>`;
  const coinCards = mining.map(accountCard).join("") || coinEmpty;
  document.querySelector("#accounts").innerHTML = body.accounts.map(accountCard).join("") || `<p class="muted">No accounts on this login yet.</p>`;
  document.querySelector("#coin-accounts").innerHTML = coinCards;
  const walletCoin = document.querySelector("#wallet-coin");
  if (walletCoin) walletCoin.innerHTML = coinCards;
  const funded = Boolean(body.funded);
  const addAccounts = document.querySelector("#add-accounts");
  const addLocked = document.querySelector("#add-locked");
  if (addAccounts) addAccounts.hidden = !funded;
  if (addLocked) addLocked.hidden = funded;
  const days = body.day_wallets || [];
  const mined = minedCards(days);
  const dayBox = document.querySelector("#day-wallets");
  if (dayBox) dayBox.innerHTML = mined;
  const minedBox = document.querySelector("#mined-days");
  if (minedBox) minedBox.innerHTML = mined;
  const waiting = (body.pending && body.pending.lines) || [];
  const pendingBox = document.querySelector("#pending-deductions");
  if (pendingBox) {
    pendingBox.innerHTML = waiting.map((row) => `
      <article class="account">
        <strong>${escapeHtml(row.reason)}</strong>
        <span class="meta">${money(row.amount)} USDT${row.earned_on ? ` · ${escapeHtml(row.earned_on)}` : ""}</span>
        <span class="pill">${escapeHtml(row.status)}</span>
      </article>`).join("") || `<p class="muted">Nothing is waiting. The balance stays at zero instead of going negative.</p>`;
  }
  const openContracts = (body.contracts || []).filter((row) => {
    const status = String(row.status || "");
    return !status.includes("returned") && !status.includes("cancelled");
  });
  const cashAmount = (value) => Number(String(value || "0").replace(/,/g, ""));
  const initialDeposit = openContracts.reduce((sum, row) => sum + cashAmount(row.principal), 0);
  const heldTotal = openContracts.reduce((sum, row) => sum + cashAmount(row.held), 0);
  const yieldTotal = openContracts.reduce((sum, row) => sum + cashAmount(row.yield_earned), 0);
  const initialDepositEl = document.querySelector("#initial-deposit");
  if (initialDepositEl) initialDepositEl.textContent = money(initialDeposit);
  const walletContract = document.querySelector("#wallet-contract-card");
  if (walletContract) {
    walletContract.hidden = openContracts.length === 0;
    const principalEl = document.querySelector("#wallet-contract-principal");
    if (principalEl) principalEl.textContent = money(initialDeposit);
    const metaEl = document.querySelector("#wallet-contract-meta");
    if (metaEl) {
      metaEl.textContent = openContracts.length
        ? `${money(heldTotal)} USDT held · ${money(yieldTotal)} USDT profit · Accounts → Contracts`
        : "Open Accounts → Contracts for transfers and top-ups.";
    }
  }
  document.querySelector("#contracts").innerHTML = (body.contracts || []).map((row) => `
    <article class="account">
      <strong>${escapeHtml(row.account || "Contract")}</strong>
      <span class="label">Initial deposit</span>
      <span class="meta">${money(row.principal)} USDT</span>
      <span class="meta">${money(row.held)} USDT held · ${money(row.yield_earned)} USDT profit</span>
      <span class="pill">${escapeHtml(row.status || "")}</span>
      ${row.can_withdraw ? `<button class="ghost" type="button" data-action="release" data-id="${row.id}">Withdraw to wallet</button>` : `<p class="meta">Locked until ${String(row.unlock_at || "").slice(0, 10)}</p>`}
    </article>
  `).join("") || `<p class="muted">No contract transfers.</p>`;
  const transfers = body.transfers || [];
  document.querySelector("#activity").innerHTML = transfers.map((row) => {
    const inbound = incomingTransfer(row);
    const side = inbound ? "in" : "out";
    const when = whenText(row.created_at);
    return `
      <article class="feed-row">
        <div class="mark ${side}" aria-hidden="true">${inbound ? "↓" : "↑"}</div>
        <div class="feed-main">
          <p class="feed-title">${escapeHtml(directionText(row))}</p>
          <p class="meta">${escapeHtml([when, statusText(row)].filter(Boolean).join(" · "))}</p>
        </div>
        <p class="sum ${side}">${inbound ? "+" : "−"}${money(row.amount)}<span>${coinName(row.currency)}</span></p>
        ${row.direction === "deposit" && row.status === "pending" ? `<button class="ghost" type="button" data-action="pay" data-id="${row.id}">Show address</button>` : ""}
      </article>`;
  }).join("") || `<p class="muted">Deposits and withdrawals show up here.</p>`;
}

const HOME_CACHE = "maestro-phone-home";

function cachedHome() {
  try {
    const saved = sessionStorage.getItem(HOME_CACHE);
    return saved ? JSON.parse(saved) : null;
  } catch {
    return null;
  }
}

async function load() {
  const mine = ++generation;
  const cached = cachedHome();
  if (cached) {
    signedIn(true);
    render(cached);
  }
  const body = await api("/api/v1/mobile/home");
  if (mine !== generation) return;
  try {
    sessionStorage.setItem(HOME_CACHE, JSON.stringify(body));
  } catch {
    /* the wallet still renders without a saved copy */
  }
  signedIn(true);
  render(body);
}

function closeSheet() {
  sheet.hidden = true;
  document.body.style.overflow = "";
}

function openSheet(next) {
  action = next;
  const titles = { deposit: "Deposit USDT", withdraw: "Withdraw USDT", convert: "Convert Project Coin", fund: "Transfer to contract", topup: "Top up contract", address: "Your wallet address", "add-contract": "Blockchain contract", "add-mt5": "Trading account", "add-coin": "Mining account", "add-pocket": "Pocket Option" };
  document.querySelector("#sheet-title").textContent = titles[next.kind];
  document.querySelector("#sheet-help").textContent = next.help || "";
  const addressLabel = document.querySelector("#address-label");
  addressLabel.hidden = next.kind !== "withdraw" && next.kind !== "address";
  document.querySelector("#address").required = next.kind === "withdraw" || next.kind === "address";
  const detailsOnly = next.kind === "address" || String(next.kind).startsWith("add-");
  const extra = document.querySelector("#extra");
  extra.hidden = true;
  extra.innerHTML = "";
  if (next.kind === "add-contract") {
    extra.hidden = false;
    extra.innerHTML = `<label>Name<input name="name" maxlength="160" placeholder="Optional name" /></label><label class="check"><input type="checkbox" name="terms" required /><span>${escapeHtml(next.terms || "")}</span></label>`;
  }
  if (next.kind === "add-coin") {
    extra.hidden = false;
    extra.innerHTML = `
      <label>Name<input name="name" maxlength="160" placeholder="Optional name" /></label>
      <label>Server IP<input name="server_ip" autocomplete="off" required placeholder="203.0.113.10" /></label>
      <label>Server specs<input name="server_specs" maxlength="400" required placeholder="4 vCPU · 8 GB RAM · 160 GB SSD" /></label>
      <label>Server expire date<input name="server_expires_at" type="date" required /></label>
      <p class="muted">Mining tracks this server and warns when the expire date is near.</p>
      <label class="check"><input type="checkbox" name="terms" required /><span>${escapeHtml(next.terms || "")}</span></label>`;
  }
  if (next.kind === "add-pocket") {
    extra.hidden = false;
    extra.innerHTML = `<label>Name<input name="name" maxlength="160" placeholder="Optional name" /></label><label>Session<input name="pocket_session_id" autocomplete="off" required /></label>`;
  }
  if (next.kind === "topup") {
    const contracts = (homeBody?.accounts || []).filter((account) => account.action === "contract");
    extra.hidden = false;
    extra.innerHTML = `<label>Contract<select name="account_id" required>${contracts.map((row) => `<option value="${row.id}">${escapeHtml(row.name)}</option>`).join("") || `<option value="">No contract account</option>`}</select></label><label>Day<input name="earned_on" type="date" /></label><p class="muted">Leave the day empty for today. A past day is recorded without checking the wallet.</p>`;
  }
  if (next.kind === "add-mt5") {
    extra.hidden = false;
    extra.innerHTML = `<label>Name<input name="name" maxlength="160" placeholder="Optional name" /></label><label>Broker<input name="broker" placeholder="Broker" /></label><label>Login<input name="login" inputmode="numeric" autocomplete="off" required /></label><label>Password<input name="mt5_password" type="password" autocomplete="new-password" required /></label><label>Server<input name="server" autocomplete="off" required /></label>`;
  }
  if (next.kind === "withdraw") {
    const days = homeBody?.day_wallets || [];
    const spendableRaw = homeBody?.today_profit || homeBody?.usdt || "0";
    const spendable = money(spendableRaw);
    extra.hidden = false;
    extra.innerHTML = `<p class="muted">Available to withdraw: ${spendable} USDT.</p>${days.length
      ? `<label>Day<select name="earned_on">${days.map((row) => `<option value="${escapeHtml(row.date)}">${escapeHtml(row.date)} · ${escapeHtml(row.pcoin)} PCoin</option>`).join("")}<option value="">Use Available USDT</option></select></label>`
      : `<p class="muted">No open day wallet. This withdrawal uses USDT already in the wallet.</p>`}`;
    next.prefillAmount = Number(String(spendableRaw).replace(/,/g, "")) > 0 ? String(spendableRaw).replace(/,/g, "") : "";
  }
  const amountOnly = !detailsOnly;
  document.querySelector("#amount-label").hidden = !amountOnly;
  document.querySelector("#amount").required = amountOnly;
  const chips = document.querySelector("#chips");
  chips.hidden = next.kind !== "deposit";
  chips.innerHTML = next.kind === "deposit" ? ["50", "100", "500", "1000"].map((value) => `<button class="ghost" type="button" data-chip="${value}">${value}</button>`).join("") : "";
  document.querySelector("#sheet-error").hidden = true;
  document.querySelector("#account-pick").hidden = true;
  document.querySelector("#available-line").hidden = true;
  document.querySelector("#sheet-submit").hidden = false;
  document.querySelector("#sheet-submit").textContent = next.kind === "address" ? "Save address" : String(next.kind).startsWith("add-") ? "Save account" : "Continue";
  form.hidden = false;
  receipt.hidden = true;
  form.reset();
  const amountInput = document.querySelector("#amount");
  if (next.kind === "fund") {
    const open = (homeBody?.contracts || []).filter((row) => {
      const status = String(row.status || "");
      return row.account_id === next.id && !status.includes("returned") && !status.includes("cancelled");
    });
    const current = open.reduce((sum, row) => sum + Number(String(row.principal || "0").replace(/,/g, "")), 0);
    document.querySelector("#sheet-help").textContent = `Initial deposit now: ${money(current)} USDT. Enter the USDT to transfer onto this contract.`;
    amountInput.placeholder = `Initial deposit ${money(current)} USDT`;
  } else {
    amountInput.placeholder = "0.00";
  }
  if (next.kind === "withdraw" || next.kind === "address") {
    document.querySelector("#address").value = homeBody?.payout_address || "";
  }
  if (next.kind === "withdraw" && next.prefillAmount) {
    amountInput.value = next.prefillAmount;
  }
  sheet.hidden = false;
  document.body.style.overflow = "hidden";
  if (String(next.kind).startsWith("add-")) extra.querySelector("input")?.focus();
  else if (next.kind === "address" || next.kind === "withdraw") document.querySelector("#address").focus();
  else if (next.kind !== "convert") document.querySelector("#amount").focus();
}

function selectedMining() {
  return miningAccounts().find((account) => account.id === action?.id) || null;
}

function usdtFromPcoin(amount) {
  const rate = Number(homeBody?.rate_value || 1000);
  const pcoin = Number(amount);
  if (!rate || !Number.isFinite(pcoin) || pcoin <= 0) return "0";
  const units = Math.floor((pcoin / rate) * 1000000);
  const whole = Math.floor(units / 1000000);
  const frac = String(units % 1000000).padStart(6, "0").replace(/0+$/, "");
  return frac ? `${whole}.${frac}` : String(whole);
}

function openConvert(accountId) {
  const accounts = miningAccounts();
  if (!accounts.length) {
    showNotice("This login has no Project Coin account.");
    return;
  }
  const chosen = accounts.find((account) => account.id === accountId);
  action = { kind: "convert", step: chosen ? "amount" : "pick", id: chosen ? chosen.id : "" };
  document.querySelector("#address-label").hidden = true;
  document.querySelector("#address").required = false;
  document.querySelector("#sheet-error").hidden = true;
  form.hidden = false;
  receipt.hidden = true;
  form.reset();
  sheet.hidden = false;
  document.body.style.overflow = "hidden";
  showConvert();
}

function showConvert() {
  const pick = document.querySelector("#account-pick");
  const available = document.querySelector("#available-line");
  const amountLabel = document.querySelector("#amount-label");
  const amount = document.querySelector("#amount");
  const chips = document.querySelector("#chips");
  const submit = document.querySelector("#sheet-submit");
  const account = selectedMining();
  document.querySelector("#sheet-title").textContent = "Convert Project Coin";
  pick.hidden = action.step !== "pick";
  available.hidden = action.step === "pick";
  amountLabel.hidden = action.step !== "amount";
  amount.required = action.step === "amount";
  chips.hidden = action.step !== "amount";
  submit.hidden = action.step === "pick";
  submit.textContent = action.step === "confirm" ? "Confirm conversion" : "Continue";
  if (action.step === "pick") {
    document.querySelector("#sheet-help").textContent = "Choose the Project Coin account to convert from.";
    pick.innerHTML = miningAccounts().map((row) => `
      <button type="button" data-pick="${row.id}">
        <strong>${escapeHtml(row.name)}</strong>
        <span>${escapeHtml(row.balance)} PCoin available</span>
      </button>
    `).join("");
    return;
  }
  if (!account) {
    action.step = "pick";
    showConvert();
    return;
  }
  const change = miningAccounts().length > 1 ? `<button class="text" type="button" id="change-account">Change account</button>` : "";
  if (action.step === "amount") {
    document.querySelector("#sheet-help").textContent = `Minimum ${homeBody?.min_pcoin || "1000"} PCoin. Coin can be converted after it has worked for 24 hours. ${homeBody?.rate || ""}`;
    const ready = homeBody?.convertible || account.balance;
    available.innerHTML = `<span class="label">Ready to convert on ${escapeHtml(account.name)}</span><strong>${escapeHtml(ready)} PCoin</strong><span class="muted">Coin mined in the last 24 hours stays locked. ${escapeHtml(homeBody?.rate || "")}</span>${change}`;
    chips.innerHTML = `<button class="ghost" type="button" data-chip="all">Use all available</button>`;
    amount.placeholder = "PCoin to convert";
    amount.focus();
    return;
  }
  document.querySelector("#sheet-help").textContent = "This moves PCoin from the account into USDT on the wallet.";
  const fee = Number(homeBody?.fee_bps || 0);
  const feeLine = fee ? `<span class="muted">Fee ${fee / 100}% is added to the PCoin used.</span>` : "";
  available.innerHTML = `
    <span class="label">${escapeHtml(account.name)}</span>
    <strong>${escapeHtml(action.amount)} PCoin</strong>
    <span class="muted">You receive ${escapeHtml(action.usdt)} USDT</span>
    ${feeLine}
    <button class="text" type="button" id="change-amount">Change amount</button>
    ${change}
  `;
}

function showReceipt(row) {
  form.hidden = true;
  receipt.hidden = false;
  document.querySelector("#receipt-title").textContent = "Send USDT";
  document.querySelector("#receipt-amount").textContent = `${money(row.amount)} ${coinName(row.currency)}`;
  const address = String(row.address || "").trim();
  document.querySelector("#address-box").hidden = !address;
  document.querySelector("#pay-address").textContent = address;
  const qr = document.querySelector("#pay-qr");
  if (address) {
    qr.hidden = false;
    qr.alt = `QR code for ${address}`;
    qr.src = `https://api.qrserver.com/v1/create-qr-code/?size=220x220&margin=8&data=${encodeURIComponent(address)}`;
  } else {
    qr.hidden = true;
    qr.removeAttribute("src");
    qr.alt = "";
  }
  const link = document.querySelector("#invoice-link");
  if (row.invoice_url) {
    link.hidden = false;
    link.href = row.invoice_url;
  } else {
    link.hidden = true;
    link.removeAttribute("href");
  }
  document.querySelector("#receipt-note").textContent = address
    ? "Scan the QR code or copy the TRC20 address. The USDT is added after the network confirms this payment."
    : "No deposit address came back. Open the payment page, or try the amount again.";
  sheet.hidden = false;
  document.body.style.overflow = "hidden";
}

const loginForm = document.querySelector("#login-form");
const loginButton = document.querySelector("#login-submit");
const loginError = document.querySelector("#login-error");
let signingIn = false;
const rememberedEmail = localStorage.getItem("maestro-phone-email");
if (rememberedEmail) document.querySelector("#login-email").value = rememberedEmail;

function press(button) {
  button.addEventListener("pointerdown", () => button.classList.add("pressed"));
  button.addEventListener("pointerup", () => button.classList.remove("pressed"));
  button.addEventListener("pointercancel", () => button.classList.remove("pressed"));
}
press(loginButton);

function paintTheme() {
  const dark = document.body.classList.contains("gate-dark");
  const theme = document.querySelector('meta[name="theme-color"]');
  if (theme) theme.setAttribute("content", dark ? "#0b1220" : "#e8eef5");
}

document.querySelectorAll(".theme-toggle").forEach((button) => {
  button.addEventListener("click", () => {
    const dark = !document.body.classList.contains("gate-dark");
    document.body.classList.toggle("gate-dark", dark);
    localStorage.setItem("maestro-phone-theme", dark ? "dark" : "light");
    paintTheme();
  });
});
paintTheme();

function showLoginError(text) {
  loginError.hidden = !text;
  loginError.textContent = text || "";
  showNotice(text);
}

loginForm.addEventListener("invalid", (event) => {
  event.preventDefault();
  showLoginError(event.target.validationMessage || "Enter your email and password.");
}, true);

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (signingIn) return;
  signingIn = true;
  const data = new FormData(loginForm);
  const email = String(data.get("email") || "").trim();
  loginButton.disabled = true;
  loginButton.textContent = "Signing in…";
  showLoginError("");
  showNotice("Signing in…");
  try {
    const body = await api("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password: data.get("password") }),
    });
    localStorage.setItem("maestro-phone-email", email);
    if (body.mfa_required) {
      mfaToken = body.mfa_token;
      document.querySelector("#mfa-form").hidden = false;
      showNotice("Enter the authentication code from your authenticator.");
      return;
    }
    signedIn(true);
    document.querySelector("#who").hidden = false;
    document.querySelector("#who").textContent = (body.user && (body.user.full_name || body.user.email)) || email;
    showNotice("Opening your wallet…");
    await load();
    showNotice("");
  } catch (error) {
    if (!home.hidden) showNotice(error.message);
    else showLoginError(error.message);
  } finally {
    signingIn = false;
    loginButton.disabled = false;
    loginButton.textContent = "Enter desk";
  }
});

document.querySelector("#mfa-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = "Checking…";
  showNotice("Checking the code…");
  const data = new FormData(event.currentTarget);
  try {
    await api("/api/v1/auth/mfa", { method: "POST", body: JSON.stringify({ mfa_token: mfaToken, code: data.get("code") }) });
    signedIn(true);
    showNotice("Loading your wallet…");
    await load();
    showNotice("");
  } catch (error) {
    showNotice(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Confirm";
  }
});

document.querySelector("#menu").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button?.dataset.group) return;
  const items = visibleItems(button.dataset.group);
  showView(items[0][0]);
});

document.querySelector("#subnav").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button?.dataset.section) showView(button.dataset.section);
});

document.querySelector("#password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const error = document.querySelector("#password-error");
  const button = document.querySelector("#password-submit");
  const data = new FormData(form);
  error.hidden = true;
  if (data.get("new_password") !== data.get("confirm_password")) {
    error.hidden = false;
    error.textContent = "The new passwords do not match.";
    return;
  }
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    await api("/api/v1/mobile/password", {
      method: "POST",
      body: JSON.stringify({ current_password: data.get("current_password"), new_password: data.get("new_password") }),
    });
    form.reset();
    showNotice("Password changed.");
  } catch (err) {
    error.hidden = false;
    error.textContent = err.message;
  } finally {
    button.disabled = false;
    button.textContent = "Save password";
  }
});

document.querySelector("#authenticator-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const error = document.querySelector("#mfa-error");
  const data = new FormData(form);
  error.hidden = true;
  try {
    await api("/api/v1/setup/authenticator", { method: "POST", body: JSON.stringify({ totp_code: String(data.get("totp_code") || "").trim() }) });
    showNotice("Google Authenticator is on.");
    await loadSettings();
  } catch (err) {
    error.hidden = false;
    error.textContent = err.message;
  }
});

signout.addEventListener("click", async () => {
  generation += 1;
  await api("/api/v1/auth/logout", { method: "POST" }).catch(() => {});
  signedIn(false);
  document.querySelector("#who").hidden = true;
});

function approvalCard(row, kind, title, detail) {
  return `<article class="account"><strong>${escapeHtml(title)}</strong><span class="meta">${escapeHtml(detail)}</span><div class="actions add-actions"><button class="primary" type="button" data-review="${kind}" data-decision="approve" data-id="${row.id}">Approve</button><button class="ghost" type="button" data-review="${kind}" data-decision="reject" data-id="${row.id}">Reject</button></div></article>`;
}

async function loadApprovals() {
  const body = await api("/api/v1/mobile/approvals");
  const fill = (id, rows, card) => {
    document.querySelector(id).innerHTML = rows.length ? rows.map(card).join("") : `<p class="muted">Nothing waiting.</p>`;
  };
  fill("#approval-credits", body.credits || [], (row) => approvalCard(row, "credits", row.full_name || row.email, `${row.amount} PCoin · ${row.source}`));
  fill("#approval-withdrawals", body.withdrawals || [], (row) => approvalCard(row, "withdrawals", row.full_name || row.email, `${money(row.amount)} ${coinName(row.currency)}`));
  fill("#approval-applications", body.applications || [], (row) => approvalCard(row, "applications", row.full_name || row.email, row.kind));
  fill("#approval-capital", body.capital || [], (row) => approvalCard(row, "capital", row.email, `${money(row.amount)} · ${row.fund || row.kind}`));
}

home.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.section) {
    showView(button.dataset.section);
    return;
  }
  if (button.dataset.review) {
    button.disabled = true;
    api(`/api/v1/mobile/approvals/${button.dataset.review}/${button.dataset.id}`, { method: "POST", body: JSON.stringify({ decision: button.dataset.decision }) })
      .then(() => {
        showNotice(button.dataset.decision === "approve" ? "Approved." : "Rejected.");
        return loadApprovals();
      })
      .catch((error) => showNotice(error.message));
    return;
  }
  const kind = button.dataset.open || button.dataset.action;
  if (kind === "deposit") {
    if (homeBody && homeBody.payments_ready === false) {
      showNotice("Deposits are not ready on this wallet yet.");
      return;
    }
    openSheet({ kind, help: "Enter the USDT amount. The next screen shows the TRC20 address to pay." });
  }
  if (kind === "address") openSheet({ kind, help: "This TRC20 address is saved on your login and used for withdrawals." });
  if (kind === "add-contract") openSheet({ kind, help: "Agree to add a contract account. A private key is not stored.", terms: "I agree. Maestro reads public balances only and does not store a private key." });
  if (kind === "add-mt5") openSheet({ kind, help: "Save the MetaTrader login, password, and server. The live terminal is checked from the desk software." });
  if (kind === "add-coin") openSheet({ kind, help: "Add the mining server this Project Coin account will use: IP address, specs, and expire date.", terms: "I agree. Project Coin is mined on this server. It is not Bitcoin." });
  if (kind === "add-pocket") openSheet({ kind, help: "Enter the Pocket Option session from the options window." });
  if (kind === "topup") openSheet({ kind, help: "Pay the system wallet address. Verify it after the payment arrives. A past day is saved without that check." });
  if (kind === "verify-topup") {
    api(`/api/v1/mobile/contracts/topup/${button.dataset.id}/verify`, { method: "POST", body: "{}" })
      .then((body) => { showNotice(body.detail || (body.verified ? "Contract funded." : "Still waiting for the wallet.")); return loadTopups(); })
      .catch((error) => showNotice(error.message));
    return;
  }
  if (kind === "reveal-agent-token") {
    const id = button.dataset.id || "";
    if (!id) return;
    button.disabled = true;
    api(`/api/v1/chain/mining/servers/registered/${id}/reveal-token`, { method: "POST", body: "{}" })
      .then(async (body) => {
        const token = String(body.agent_token || "").trim();
        if (!token) {
          showNotice("No agent token on this server yet.");
          return;
        }
        try {
          if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(token);
        } catch {
          /* ignore */
        }
        showNotice(`Agent token (paste into Windows agent config.json): ${token}`);
      })
      .catch((error) => showNotice(error.message))
      .finally(() => { button.disabled = false; });
    return;
  }
  if (kind === "restart-agent") {
    const id = button.dataset.id || "";
    if (!id) return;
    button.disabled = true;
    api(`/api/v1/chain/mining/servers/registered/${id}/restart-agent`, { method: "POST", body: "{}" })
      .then((body) => showNotice(body.detail || "Restart queued. The agent restarts on its next heartbeat if online."))
      .catch((error) => showNotice(error.message))
      .finally(() => { button.disabled = false; });
    return;
  }
  if (kind === "rent-server") {
    const id = button.dataset.id || "";
    if (rentChoice !== id) {
      rentChoice = id;
      showNotice(`Tap Rent again to pay ${button.dataset.price} USDT from the wallet for ${button.dataset.name}. The server mines for 30 days.`);
      return;
    }
    rentChoice = "";
    api("/api/v1/chain/mining/upgrades", { method: "POST", body: JSON.stringify({ plan_id: id, method: "wallet" }) })
      .then(() => { showNotice(`${button.dataset.name} is running. Mined Project Coin appears on the wallet after 24 hours and can then be converted to USDT.`); return loadServers(); })
      .catch((error) => showNotice(error.message));
    return;
  }
  if (kind === "convert-mined") {
    const amount = button.dataset.amount || "";
    api("/api/v1/mobile/convert", { method: "POST", body: JSON.stringify({ amount }) })
      .then((body) => { showNotice(`Converted ${body.pcoin} PCoin to ${body.usdt} USDT. It is now in the USDT wallet.`); return load(); })
      .catch((error) => showNotice(error.message));
    return;
  }
  if (kind === "withdraw") {
    openSheet({
      kind,
      help: homeBody?.payout_address
        ? "This withdrawal uses your saved TRC20 address and the Available USDT balance."
        : "Enter your TRC20 address. It is saved on your login.",
    });
  }
  if (kind === "convert") openConvert(button.dataset.id || "");
  if (kind === "fund") openSheet({ kind, id: button.dataset.id, help: "Moves USDT from the wallet onto this contract." });
  if (kind === "release") {
    api("/api/v1/mobile/contracts/withdraw", { method: "POST", body: JSON.stringify({ stake_id: button.dataset.id }) })
      .then((body) => { showNotice(`Returned ${body.returned} USDT to the wallet.`); return load(); })
      .catch((error) => showNotice(error.message));
  }
  if (kind === "investment-enable") {
    button.disabled = true;
    api("/api/v1/mobile/investment/enable", { method: "POST", body: "{}" })
      .then(() => { showNotice("Investment is on. Funding deposits earn 10% on working days."); return load(); })
      .catch((error) => showNotice(error.message))
      .finally(() => { button.disabled = false; });
    return;
  }
  if (kind === "investment-disable") {
    button.disabled = true;
    api("/api/v1/mobile/investment/disable", { method: "POST", body: "{}" })
      .then((body) => {
        const hours = Number(body.investment_hours_left || 24);
        showNotice(`Investment is closing. You have ${hours || 24} hours to return funds to the USDT wallet.`);
        return load();
      })
      .catch((error) => showNotice(error.message))
      .finally(() => { button.disabled = false; });
    return;
  }
  if (kind === "investment-return") {
    button.disabled = true;
    api("/api/v1/mobile/investment/return", { method: "POST", body: "{}" })
      .then((body) => {
        const amount = body.returned || body.operational_funds || "0";
        showNotice(`Returned ${money(amount)} USDT from Investment to the USDT wallet.`);
        return load();
      })
      .catch((error) => showNotice(error.message))
      .finally(() => { button.disabled = false; });
    return;
  }
  if (kind === "pay") {
    const row = (homeBody?.transfers || []).find((item) => item.id === button.dataset.id);
    if (row) showReceipt(row);
  }
});

document.querySelector("#chips").addEventListener("click", (event) => {
  const button = event.target.closest("[data-chip]");
  if (!button) return;
  if (button.dataset.chip === "all") {
    const account = selectedMining();
    document.querySelector("#amount").value = homeBody?.convertible || (account ? account.balance : "");
    return;
  }
  document.querySelector("#amount").value = button.dataset.chip;
});

form.addEventListener("click", (event) => {
  const pick = event.target.closest("[data-pick]");
  if (pick && action?.kind === "convert") {
    action.id = pick.dataset.pick;
    action.step = "amount";
    showConvert();
    return;
  }
  if (event.target.closest("#change-account") && action?.kind === "convert") {
    action.step = "pick";
    action.id = "";
    showConvert();
    return;
  }
  if (event.target.closest("#change-amount") && action?.kind === "convert") {
    action.step = "amount";
    showConvert();
  }
});

document.querySelector("#close-sheet").addEventListener("click", closeSheet);
document.querySelector("#done-receipt").addEventListener("click", () => {
  closeSheet();
  load().catch((error) => showNotice(error.message));
});

document.querySelector("#copy-address").addEventListener("click", async () => {
  const text = document.querySelector("#pay-address").textContent.trim();
  if (!text) return;
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    document.querySelector("#copy-address").textContent = "Copied";
  } catch {
    document.querySelector("#copy-address").textContent = "Select the address and copy it";
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = document.querySelector("#sheet-error");
  error.hidden = true;
  const data = new FormData(form);
  const amount = String(data.get("amount") || "").trim().replace(/,/g, "");
  const adding = String(action?.kind || "").startsWith("add-");
  if (!adding && action?.kind !== "address" && (!amount || Number(amount) <= 0)) {
    error.hidden = false;
    error.textContent = "Enter an amount greater than 0.";
    return;
  }
  const submit = document.querySelector("#sheet-submit");
  submit.disabled = true;
  try {
    if (adding) {
      const kinds = { "add-contract": "contract", "add-coin": "project_coin", "add-mt5": "mt5", "add-pocket": "pocket" };
      const kind = kinds[action.kind] || "mt5";
      const saved = await api("/api/v1/mobile/accounts", {
        method: "POST",
        body: JSON.stringify({
          kind,
          name: String(data.get("name") || "").trim(),
          broker: String(data.get("broker") || "").trim(),
          login: String(data.get("login") || "").trim(),
          password: String(data.get("mt5_password") || ""),
          server: String(data.get("server") || "").trim(),
          accepted_terms: data.get("terms") === "on",
          pocket_session_id: String(data.get("pocket_session_id") || "").trim(),
          server_ip: String(data.get("server_ip") || "").trim(),
          server_specs: String(data.get("server_specs") || "").trim(),
          server_expires_at: String(data.get("server_expires_at") || "").trim(),
        }),
      });
      if (kind === "project_coin" && saved.server) {
        const token = saved.server.agent_token ? ` Agent token: ${saved.server.agent_token}` : "";
        showNotice(`${saved.name} added. Server ${saved.server.ip_address} expires ${formatServerDate(saved.server.expires_at)}.${token} Download the Windows agent at /m/agent/`);
      } else {
        showNotice(`${saved.name} added.`);
      }
      closeSheet();
      if (kind === "project_coin") showView("coin");
      else showView("accounts");
    } else if (action.kind === "deposit") {
      const body = await api("/api/v1/mobile/deposit", { method: "POST", body: JSON.stringify({ amount }) });
      showReceipt(body);
      showNotice("");
    } else if (action.kind === "topup") {
      const body = await api("/api/v1/mobile/contracts/topup", { method: "POST", body: JSON.stringify({ account_id: String(data.get("account_id") || ""), amount, earned_on: String(data.get("earned_on") || "") }) });
      if (body.address) showReceipt(body);
      else showNotice(body.backdated ? "Back-dated top-up recorded without a wallet check." : "Contract top-up saved.");
      if (!body.address) closeSheet();
    } else if (action.kind === "address") {
      const saved = await api("/api/v1/mobile/payout-address", { method: "POST", body: JSON.stringify({ address: String(data.get("address") || "").trim() }) });
      showNotice("Wallet address saved.");
      closeSheet();
      homeBody = { ...(homeBody || {}), payout_address: saved.address };
    } else if (action.kind === "withdraw") {
      const available = Number(String(homeBody?.today_profit || homeBody?.usdt || "0").replace(/,/g, ""));
      if (Number(amount) - available > 0.0000001) {
        error.hidden = false;
        error.textContent = `Only ${money(homeBody?.today_profit || homeBody?.usdt || "0")} USDT is available to withdraw.`;
        submit.disabled = false;
        return;
      }
      const body = await api("/api/v1/mobile/withdraw", { method: "POST", body: JSON.stringify({ amount, address: String(data.get("address") || "").trim(), currency: "usdttrc20", earned_on: String(data.get("earned_on") || "") }) });
      showNotice(body.message || `Your withdrawal of ${money(body.amount || amount)} USDT was submitted and is being processed.`);
      closeSheet();
      await load();
    } else if (action.kind === "convert" && action.step === "amount") {
      const account = selectedMining();
      const available = Number(String(account?.balance || "0").replace(/,/g, ""));
      const minimum = Number(homeBody?.min_pcoin || 0);
      if (minimum && Number(amount) < minimum) {
        error.hidden = false;
        error.textContent = `The minimum is ${homeBody.min_pcoin} PCoin.`;
        return;
      }
      if (Number.isFinite(available) && Number(amount) > available) {
        error.hidden = false;
        error.textContent = `Available on ${account?.name || "this account"} is ${account?.balance || "0"} PCoin.`;
        return;
      }
      action.amount = amount;
      action.usdt = usdtFromPcoin(amount);
      if (action.usdt === "0") {
        error.hidden = false;
        error.textContent = "That amount is too small to convert.";
        return;
      }
      action.step = "confirm";
      showConvert();
      return;
    } else if (action.kind === "convert") {
      const body = await api("/api/v1/mobile/convert", { method: "POST", body: JSON.stringify({ amount }) });
      const account = selectedMining();
      showNotice(`Converted ${body.pcoin} PCoin from ${account?.name || "Project Coin"} to ${body.usdt} USDT. It is now in the USDT wallet.`);
      closeSheet();
    } else if (action.kind === "fund") {
      const body = await api("/api/v1/mobile/contracts/fund", { method: "POST", body: JSON.stringify({ account_id: action.id, amount }) });
      showNotice(`Transferred ${body.position.principal} USDT to the contract.`);
      closeSheet();
    }
    await load();
  } catch (err) {
    error.hidden = false;
    error.textContent = err.message;
  } finally {
    submit.disabled = false;
    document.querySelector("#copy-address").textContent = "Copy address";
  }
});

load().catch(() => {});
