const store = document.querySelector(".storefront");
for (const color of ["primary", "accent", "background"]) {
  const value = store.dataset[color];
  if (/^#[\da-f]{6}$/i.test(value)) store.style.setProperty(`--cafe-${color}`, value);
}
const formatNumber = new Intl.NumberFormat("fa-IR");
for (const price of store.querySelectorAll("[data-menu-price]")) {
  price.textContent = `${formatNumber.format(price.dataset.menuPrice)} تومان`;
}

const form = document.getElementById("order-form");
if (form) setupOrder();

function setupOrder() {
  const key = `cafe-cart:${store.dataset.cafe}:${store.dataset.table || "pickup"}`;
  const list = document.getElementById("cart-items");
  const empty = document.getElementById("cart-empty");
  const feedback = document.getElementById("order-feedback");
  const submit = form.querySelector("button[type=submit]");
  const cart = new Map();
  let busy = false;

  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || "[]");
    if (Array.isArray(saved)) {
      for (const item of saved.slice(0, 100)) {
        if (item && /^\d+$/.test(item.id) && typeof item.name === "string" &&
            Number.isInteger(item.quantity) && item.quantity > 0 && item.quantity <= 100) {
          cart.set(item.id, item);
        }
      }
    }
  } catch {
    // Ordering still works when the browser blocks storage.
  }

  function element(tag, text) {
    const result = document.createElement(tag);
    result.textContent = text;
    return result;
  }

  function notify(text, ok = false) {
    feedback.textContent = text;
    feedback.className = `alert ${ok ? "alert-success" : "alert-error"}`;
    feedback.hidden = false;
  }

  function updateCart(id, name, change) {
    const quantity = (cart.get(id)?.quantity || 0) + change;
    if (busy || quantity > 100 || (!cart.has(id) && cart.size >= 100)) return;
    if (quantity <= 0) cart.delete(id);
    else cart.set(id, { id, name, quantity });
    renderCart();
  }

  function renderCart() {
    list.replaceChildren();
    empty.hidden = cart.size > 0;
    submit.disabled = busy || !cart.size;
    for (const item of cart.values()) {
      const line = element("li", "");
      const decrease = element("button", "−");
      decrease.className = "button button-secondary";
      decrease.type = "button";
      decrease.disabled = busy;
      decrease.setAttribute("aria-label", `کاهش تعداد ${item.name}`);
      decrease.addEventListener("click", () => updateCart(item.id, item.name, -1));
      line.append(element("span", `${item.name} × ${formatNumber.format(item.quantity)}`), decrease);
      list.append(line);
    }
    try {
      sessionStorage.setItem(key, JSON.stringify([...cart.values()]));
    } catch {
      // The in-memory cart remains usable.
    }
  }

  for (const button of store.querySelectorAll("button[data-item]")) {
    button.addEventListener("click", () => updateCart(button.dataset.item, button.dataset.name, 1));
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !cart.size) return;
    busy = true;
    renderCart();
    feedback.hidden = true;
    const payload = {
      delivery_method: "pickup",
      guest_phone: form.elements.guest_phone.value.trim(),
      guest_name: form.elements.guest_name.value.trim(),
      items: [...cart.values()].map(({ id, quantity }) => ({ menu_item_id: id, quantity })),
    };
    if (store.dataset.table) payload.table_id = store.dataset.table;
    try {
      const result = await fetch(form.dataset.orderUrl, {
        method: "POST", credentials: "same-origin",
        headers: {
          Accept: "application/json", "Content-Type": "application/json",
          "X-CSRFToken": form.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify(payload),
      });
      const order = await result.json();
      if (!result.ok) {
        const phoneError = Array.isArray(order.guest_phone) ? order.guest_phone[0] : null;
        notify(phoneError || "سفارش ثبت نشد. موجودی یا وضعیت میز را دوباره بررسی کنید.");
      } else {
        notify(`سفارش شمارهٔ ${formatNumber.format(order.id)} ثبت شد.`, true);
        cart.clear();
        form.reset();
      }
    } catch {
      notify("ارتباط برقرار نشد. وضعیت سفارش را با کافه بررسی کنید.");
    } finally {
      busy = false;
      renderCart();
    }
  });
  renderCart();
}
