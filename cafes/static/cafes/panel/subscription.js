const byId = (id) => document.getElementById(id);
const panel = byId("subscription-panel");
const { statusUrl, checkoutsUrl, loginUrl } = panel.dataset;
const csrfToken = byId("panel-csrf").elements.csrfmiddlewaretoken.value;

const number = new Intl.NumberFormat("fa-IR");
const date = new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
  timeZone: "Asia/Tehran", year: "numeric", month: "long", day: "numeric",
});
const money = (amount) => `${number.format(amount)} تومان`;
const formatDate = (value) => value ? date.format(new Date(value)) : "—";
const statusLabels = {
  initiating: "در حال ایجاد", pending: "در انتظار پرداخت", paid: "پرداخت‌شده", failed: "ناموفق",
};
const subscriptionLabels = { active: "فعال", expired: "منقضی‌شده", suspended: "تعلیق‌شده" };

let overview;
let pending;
let nextHistoryPage;
let selectedPlan;
let busy = false;

class RequestError extends Error {
  constructor(status) {
    super(`Request failed: ${status}`);
    this.status = status;
  }
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function alertPanel(message, type = "error") {
  const alert = byId("panel-alert");
  alert.className = `alert alert-${type}`;
  alert.textContent = message;
  alert.hidden = !message;
}

async function request(url, options = {}) {
  const headers = { Accept: "application/json" };
  if (options.method === "POST") {
    headers["X-CSRFToken"] = csrfToken;
    if (options.body) headers["Content-Type"] = "application/json";
  }
  const response = await fetch(url, { ...options, headers, credentials: "same-origin", cache: "no-store" });
  if (response.status === 401) {
    const next = window.location.pathname + window.location.search;
    window.location.assign(`${loginUrl}?next=${encodeURIComponent(next)}`);
  }
  if (!response.ok) throw new RequestError(response.status);
  return response.json();
}

function sandboxPaymentUrl(value) {
  if (!value) return null;
  const url = new URL(value);
  if (url.origin !== "https://sandbox.zarinpal.com" || url.username || url.password ||
      !url.pathname.startsWith("/pg/StartPay/")) {
    return null;
  }
  return url.href;
}

function errorMessage(error, action) {
  if (error.status === 403) return "دسترسی به این اشتراک ممکن نیست. دوباره با حساب مالک وارد شوید.";
  if (error.status === 409) {
    return action === "verify"
      ? "تأیید پرداخت در جریان است. کمی بعد دوباره بررسی کنید."
      : "یک پرداخت در جریان است. آن را از بخش وضعیت پرداخت پیگیری کنید.";
  }
  if (error.status === 503) return "سندباکس زرین‌پال موقتاً در دسترس نیست. کمی بعد دوباره تلاش کنید.";
  if (error.status === 404) return "این اشتراک یا پلن دیگر در دسترس نیست.";
  if (error.status === 400 && action === "verify") return "زرین‌پال پرداخت را تأیید نکرد. می‌توانید دوباره تلاش کنید.";
  if (error.status === 400) return "درخواست پرداخت تأیید نشد. پلن را دوباره بررسی کنید.";
  return "ارتباط با سرویس برقرار نشد. دوباره تلاش کنید.";
}

function renderOverview() {
  const remaining = overview.expires_at && new Date(overview.expires_at) - Date.now();
  const statusPill = byId("subscription-status");
  statusPill.textContent = subscriptionLabels[overview.status] || "غیرفعال";
  statusPill.dataset.state = overview.is_active ? "active" : "inactive";
  byId("current-plan").textContent = overview.current_plan?.plan_name || "—";
  byId("subscription-expiry").textContent = formatDate(overview.expires_at);
  byId("remaining-time").textContent = remaining > 0
    ? `${number.format(Math.ceil(remaining / 86400000))} روز باقی‌مانده`
    : "";
  byId("plan-start-note").textContent = remaining > 0
    ? "دورهٔ جدید از پایان اعتبار فعلی شروع می‌شود."
    : "دورهٔ جدید پس از تأیید پرداخت شروع می‌شود.";

  const scheduled = overview.scheduled_plans.map((term) => {
    const line = node("li");
    line.append(node("strong", term.plan_name), node(
      "span", `از ${formatDate(term.starts_at)} تا ${formatDate(term.ends_at)}`, "muted",
    ));
    return line;
  });
  byId("scheduled-list").replaceChildren(...scheduled);
  byId("scheduled-section").hidden = scheduled.length === 0;
  renderPlans();
}

function renderPlans() {
  const container = byId("plan-list");
  if (!overview) return;
  const cards = overview.available_plans.map((plan) => {
    const current = overview.current_plan?.plan === plan.slug;
    const card = node("article", undefined, "plan-card");
    card.dataset.current = String(current);
    const heading = node("div", undefined, "plan-name");
    heading.append(node("h3", plan.name));
    if (current) heading.append(node("span", "پلن فعلی", "badge badge-current"));
    const details = node("div");
    const price = node("p", number.format(plan.price_toman), "plan-price");
    price.append(node("small", " تومان"));
    details.append(price, node("p", `${number.format(plan.duration_days)} روز اعتبار`, "plan-duration"));
    const features = node("details", undefined, "plan-features");
    features.append(node("summary", "امکانات پلن"));
    const rules = node("ul");
    for (const [label, value] of [
      ["آیتم منو", plan.max_menu_items], ["میز", plan.max_tables], ["کارمند یا مدیر", plan.max_staff],
    ]) {
      rules.append(node("li", `${label} · ${value == null ? "نامحدود" : number.format(value)}`));
    }
    rules.append(node("li", `ثبت سفارش · ${plan.allows_ordering ? "فعال" : "غیرفعال"}`));
    rules.append(node("li", `پرداخت سفارش · ${plan.allows_online_payments ? "فعال" : "غیرفعال"}`));
    features.append(rules);
    const action = node(
      "button", current ? "تمدید این پلن" : overview.current_plan ? "انتخاب پلن دیگر" : "انتخاب پلن",
      `button ${current ? "button-primary" : "button-secondary"}`,
    );
    action.type = "button";
    action.setAttribute("aria-label", `${action.textContent}، ${plan.name}`);
    action.disabled = busy || !!pending;
    action.addEventListener("click", () => openCheckoutDialog(plan));
    card.append(heading, details, features, action);
    return card;
  });
  container.replaceChildren(...(cards.length ? cards : [node("p", "پلن قابل خریدی وجود ندارد.", "muted")]));
  container.setAttribute("aria-busy", "false");
}

function renderHistory(page, append = false) {
  const checkouts = page.results;
  const rows = checkouts.map((checkout) => {
    const row = node("tr");
    const state = Object.hasOwn(statusLabels, checkout.status) ? checkout.status : "unknown";
    row.append(
      node("td", checkout.plan_name),
      node("td", formatDate(checkout.created_at)),
      node("td", money(checkout.price_toman)),
    );
    const statusCell = node("td");
    statusCell.append(node("span", statusLabels[state] || "—", `badge badge-${state}`));
    const reference = node("td", checkout.gateway_reference || "—");
    reference.dir = "auto";
    row.append(statusCell, reference);
    return row;
  });
  if (append) {
    byId("history-rows").append(...rows);
  } else {
    byId("history-rows").replaceChildren(...rows);
    byId("history-empty").textContent = "هنوز پرداختی برای این اشتراک ثبت نشده است.";
    byId("history-empty").hidden = checkouts.length > 0;
    byId("history-content").hidden = checkouts.length === 0;
    pending = checkouts.find(({ status }) => status === "pending" || status === "initiating");
    renderPending();
    renderPlans();
  }

  const next = page.next && new URL(page.next, window.location.origin);
  const checkoutPath = new URL(checkoutsUrl, window.location.origin).pathname;
  nextHistoryPage = next?.origin === window.location.origin && next.pathname === checkoutPath ? next.href : null;
  byId("more-history").hidden = !nextHistoryPage;
}

function renderPending() {
  byId("pending-section").hidden = !pending;
  if (!pending) return;
  byId("pending-title").textContent = statusLabels[pending.status];
  byId("pending-description").textContent = `${pending.plan_name} · ${money(pending.price_toman)}`;
  const resume = byId("resume-payment");
  const verify = byId("verify-payment");
  const paymentLink = sandboxPaymentUrl(pending.payment_url);
  resume.hidden = !paymentLink;
  if (paymentLink) {
    resume.href = paymentLink;
  } else {
    resume.removeAttribute("href");
  }
  verify.hidden = !paymentLink;
  verify.disabled = busy;
}

async function loadDashboard() {
  byId("retry-loading").hidden = true;
  const results = await Promise.allSettled([
    request(statusUrl).then((data) => { overview = data; renderOverview(); }),
    request(checkoutsUrl).then((page) => renderHistory(page)),
  ]);
  if (results.some(({ status }) => status === "rejected")) {
    alertPanel("دریافت اطلاعات کامل نشد. دوباره تلاش کنید.");
    byId("retry-loading").hidden = false;
    byId("plan-list").setAttribute("aria-busy", "false");
    if (!overview) byId("plan-list").replaceChildren();
    return false;
  }
  return true;
}

function openCheckoutDialog(plan) {
  selectedPlan = plan;
  byId("dialog-plan").textContent = `${plan.name} · ${money(plan.price_toman)} · ${number.format(plan.duration_days)} روز`;
  const startsAfter = overview.expires_at && new Date(overview.expires_at) > new Date();
  byId("dialog-start").textContent = startsAfter
    ? `آغاز دوره از ${formatDate(overview.expires_at)}`
    : "آغاز دوره پس از تأیید پرداخت";
  byId("dialog-error").hidden = true;
  byId("checkout-dialog").showModal();
}

byId("start-checkout").addEventListener("click", async () => {
  if (busy || !selectedPlan) return;
  busy = true;
  const confirmButton = byId("start-checkout");
  const cancelButton = byId("cancel-checkout");
  const errorBox = byId("dialog-error");
  confirmButton.disabled = true;
  cancelButton.disabled = true;
  errorBox.hidden = true;
  try {
    const checkout = await request(checkoutsUrl, { method: "POST", body: JSON.stringify({ plan: selectedPlan.slug }) });
    const url = sandboxPaymentUrl(checkout.payment_url);
    if (!url) throw new RequestError(503);
    window.location.assign(url);
  } catch (error) {
    errorBox.textContent = errorMessage(error, "start");
    errorBox.hidden = false;
    busy = false;
    confirmButton.disabled = false;
    cancelButton.disabled = false;
    if (error.status === 409) await loadDashboard();
  }
});

byId("checkout-dialog").addEventListener("cancel", (event) => {
  if (busy) event.preventDefault();
});

byId("verify-payment").addEventListener("click", async () => {
  if (busy || !pending) return;
  const url = `${checkoutsUrl}${encodeURIComponent(pending.id)}/verify/`;
  busy = true;
  renderPending();
  alertPanel("");
  try {
    await request(url, { method: "POST" });
    alertPanel("پرداخت تأیید شد و دورهٔ اشتراک ثبت شد.", "success");
  } catch (error) {
    alertPanel(errorMessage(error, "verify"), error.status === 409 || error.status === 503 ? "warning" : "error");
  } finally {
    busy = false;
    await loadDashboard();
    renderPending();
  }
});

byId("more-history").addEventListener("click", async (event) => {
  if (!nextHistoryPage) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    renderHistory(await request(nextHistoryPage), true);
  } catch (error) {
    alertPanel(errorMessage(error, "list"));
  } finally {
    button.disabled = false;
  }
});

byId("retry-loading").addEventListener("click", async () => {
  alertPanel("");
  await loadDashboard();
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    busy = false;
    byId("start-checkout").disabled = false;
    byId("cancel-checkout").disabled = false;
    byId("checkout-dialog").close();
    loadDashboard();
  }
});

loadDashboard();
