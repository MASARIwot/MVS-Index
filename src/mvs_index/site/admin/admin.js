const messageEl = document.getElementById("message");
const form = document.getElementById("login-form");
const logoutButton = document.getElementById("logout");
const calendarPanel = document.getElementById("calendar-panel");
const calendarForm = document.getElementById("calendar-form");
const calendarMessage = document.getElementById("calendar-message");
const calendarList = document.getElementById("calendar-list");
const cancelEdit = document.getElementById("calendar-cancel");

async function csrfToken() {
  const response = await fetch("/api/v1/admin/csrf", { credentials: "same-origin" });
  if (!response.ok) {
    throw new Error("csrf");
  }
  const body = await response.json();
  return body.csrf_token;
}

function resetCalendarForm() {
  document.getElementById("event-id").value = "";
  calendarForm.reset();
  cancelEdit.hidden = true;
}

function fillSelect(select, items, valueOf, labelOf) {
  const current = select.value;
  select.replaceChildren();
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = "None";
  select.append(empty);
  for (const item of items) {
    const option = document.createElement("option");
    option.value = valueOf(item);
    option.textContent = labelOf(item);
    select.append(option);
  }
  select.value = current;
}

function renderCalendarEvents(items) {
  calendarList.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No calendar events yet.";
    calendarList.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const related = [item.related_title, item.symbol].filter(Boolean).join(" · ");
    const relatedText = related ? ` · ${related}` : "";
    li.textContent = `${item.event_date} · ${item.kind_label || item.kind} · ${item.title_en}${relatedText} `;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => {
      document.getElementById("event-id").value = String(item.id);
      document.getElementById("event-date").value = item.event_date;
      document.getElementById("event-kind").value = item.kind;
      document.getElementById("title-en").value = item.title_en;
      document.getElementById("title-uk").value = item.title_uk || "";
      document.getElementById("event-symbol").value = item.symbol || "";
      document.getElementById("event-title-id").value = item.title_id ? String(item.title_id) : "";
      cancelEdit.hidden = false;
      calendarMessage.textContent = "Editing stored event.";
    });
    li.append(edit);
    calendarList.append(li);
  }
}

async function loadCalendar() {
  const [eventsResponse, optionsResponse] = await Promise.all([
    fetch("/api/v1/admin/calendar", { credentials: "same-origin" }),
    fetch("/api/v1/admin/calendar/options", { credentials: "same-origin" }),
  ]);
  if (!eventsResponse.ok || !optionsResponse.ok) {
    throw new Error("calendar");
  }
  const events = await eventsResponse.json();
  const options = await optionsResponse.json();
  fillSelect(
    document.getElementById("event-symbol"),
    options.tickers || [],
    (item) => item.symbol,
    (item) => `${item.symbol} · ${item.name_en}`,
  );
  fillSelect(
    document.getElementById("event-title-id"),
    options.titles || [],
    (item) => String(item.id),
    (item) => `${item.name_en} · ${item.kind}`,
  );
  renderCalendarEvents(events.items || []);
}

async function refreshSession() {
  const response = await fetch("/api/v1/admin/me", { credentials: "same-origin" });
  const signedIn = response.ok;
  form.hidden = signedIn;
  logoutButton.hidden = !signedIn;
  calendarPanel.hidden = !signedIn;
  messageEl.textContent = signedIn ? "Signed in." : "";
  if (signedIn) {
    await loadCalendar();
  } else {
    resetCalendarForm();
    calendarList.replaceChildren();
    calendarMessage.textContent = "";
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  messageEl.textContent = "";
  try {
    const token = await csrfToken();
    const password = document.getElementById("password").value;
    const response = await fetch("/api/v1/admin/login", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": token,
      },
      body: JSON.stringify({ password }),
    });
    if (response.status === 429) {
      messageEl.textContent = "Too many attempts. Try later.";
      return;
    }
    if (!response.ok) {
      messageEl.textContent = "Sign-in failed.";
      return;
    }
    await refreshSession();
  } catch (_error) {
    messageEl.textContent = "Admin is unavailable.";
  }
});

logoutButton.addEventListener("click", async () => {
  const token = await csrfToken();
  await fetch("/api/v1/admin/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": token },
  });
  await refreshSession();
});

calendarForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  calendarMessage.textContent = "";
  try {
    const token = await csrfToken();
    const eventId = document.getElementById("event-id").value;
    const titleId = document.getElementById("event-title-id").value;
    const payload = {
      event_date: document.getElementById("event-date").value,
      kind: document.getElementById("event-kind").value,
      title_en: document.getElementById("title-en").value,
      title_uk: document.getElementById("title-uk").value || null,
      symbol: document.getElementById("event-symbol").value || null,
      title_id: titleId ? Number(titleId) : null,
    };
    const response = await fetch(
      eventId ? `/api/v1/admin/calendar/${eventId}` : "/api/v1/admin/calendar",
      {
        method: eventId ? "PUT" : "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": token,
        },
        body: JSON.stringify(payload),
      },
    );
    if (!response.ok) {
      calendarMessage.textContent = "Could not save the event.";
      return;
    }
    resetCalendarForm();
    await loadCalendar();
    calendarMessage.textContent = "Saved.";
  } catch (_error) {
    calendarMessage.textContent = "Admin is unavailable.";
  }
});

cancelEdit.addEventListener("click", () => {
  resetCalendarForm();
  calendarMessage.textContent = "";
});

refreshSession().catch(() => {
  messageEl.textContent = "Admin is unavailable.";
});
