const messageEl = document.getElementById("message");
const form = document.getElementById("login-form");
const logoutButton = document.getElementById("logout");
const calendarPanel = document.getElementById("calendar-panel");
const calendarForm = document.getElementById("calendar-form");
const calendarMessage = document.getElementById("calendar-message");
const calendarList = document.getElementById("calendar-list");
const cancelEdit = document.getElementById("calendar-cancel");
const storyPanel = document.getElementById("story-panel");
const storyForm = document.getElementById("story-form");
const storyMessage = document.getElementById("story-message");
const storyList = document.getElementById("story-list");
const storyCancel = document.getElementById("story-cancel");
const companyPanel = document.getElementById("company-panel");
const companyMessage = document.getElementById("company-message");
const titleForm = document.getElementById("title-form");
const studioForm = document.getElementById("studio-form");
const titleMapForm = document.getElementById("title-map-form");
const studioMapForm = document.getElementById("studio-map-form");
const titleLinkList = document.getElementById("title-link-list");
const studioLinkList = document.getElementById("studio-link-list");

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

function resetStoryForm() {
  document.getElementById("story-id").value = "";
  storyForm.reset();
  storyCancel.hidden = true;
}

function renderStories(items) {
  storyList.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No MelodicVoice stories yet.";
    storyList.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const published = item.published_at ? ` · ${item.published_at}` : "";
    li.textContent = `${item.status} · ${item.title}${published} `;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => {
      document.getElementById("story-id").value = String(item.id);
      document.getElementById("story-title").value = item.title;
      document.getElementById("story-body").value = item.body;
      storyCancel.hidden = false;
      storyMessage.textContent = "Editing stored story.";
    });
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.textContent = item.status === "published" ? "Unpublish" : "Publish";
    toggle.addEventListener("click", async () => {
      storyMessage.textContent = "";
      try {
        const token = await csrfToken();
        const action = item.status === "published" ? "unpublish" : "publish";
        const response = await fetch(`/api/v1/admin/melodicvoice/${item.id}/${action}`, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRF-Token": token },
        });
        if (!response.ok) {
          storyMessage.textContent = "Could not update the story.";
          return;
        }
        await loadStories();
        storyMessage.textContent = action === "publish" ? "Published." : "Unpublished.";
      } catch (_error) {
        storyMessage.textContent = "Admin is unavailable.";
      }
    });
    li.append(edit, toggle);
    storyList.append(li);
  }
}

async function loadStories() {
  const response = await fetch("/api/v1/admin/melodicvoice", { credentials: "same-origin" });
  if (!response.ok) {
    throw new Error("stories");
  }
  const body = await response.json();
  renderStories(body.items || []);
}

function fillSelect(select, items, valueOf, labelOf, emptyLabel) {
  const current = select.value;
  select.replaceChildren();
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = emptyLabel || "None";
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

function renderLinks(listEl, items, emptyText, labelOf, unmapPath) {
  listEl.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = emptyText;
    listEl.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    li.textContent = `${labelOf(item)} `;
    const unmap = document.createElement("button");
    unmap.type = "button";
    unmap.textContent = "Unmap";
    unmap.addEventListener("click", async () => {
      companyMessage.textContent = "";
      try {
        const token = await csrfToken();
        const response = await fetch(`${unmapPath}/${item.id}`, {
          method: "DELETE",
          credentials: "same-origin",
          headers: { "X-CSRF-Token": token },
        });
        if (!response.ok) {
          companyMessage.textContent = "Could not unmap.";
          return;
        }
        await loadCompanies();
        companyMessage.textContent = "Unmapped.";
      } catch (_error) {
        companyMessage.textContent = "Admin is unavailable.";
      }
    });
    li.append(unmap);
    listEl.append(li);
  }
}

async function loadCompanies() {
  const response = await fetch("/api/v1/admin/companies", { credentials: "same-origin" });
  if (!response.ok) {
    throw new Error("companies");
  }
  const body = await response.json();
  fillSelect(
    document.getElementById("map-title-id"),
    body.titles || [],
    (item) => String(item.id),
    (item) => `${item.name_en} · ${item.kind}`,
    "Select a title",
  );
  fillSelect(
    document.getElementById("map-studio-id"),
    body.studios || [],
    (item) => String(item.id),
    (item) => item.name_en,
    "Select a studio",
  );
  fillSelect(
    document.getElementById("map-title-symbol"),
    body.tickers || [],
    (item) => item.symbol,
    (item) => `${item.symbol} · ${item.name_en}`,
    "Select a ticker",
  );
  fillSelect(
    document.getElementById("map-studio-symbol"),
    body.tickers || [],
    (item) => item.symbol,
    (item) => `${item.symbol} · ${item.name_en}`,
    "Select a ticker",
  );
  renderLinks(
    titleLinkList,
    body.title_links || [],
    "No title mappings yet.",
    (item) => `${item.symbol} · ${item.name_en} · ${item.kind}`,
    "/api/v1/admin/title-tickers",
  );
  renderLinks(
    studioLinkList,
    body.studio_links || [],
    "No studio mappings yet.",
    (item) => `${item.symbol} · ${item.name_en}`,
    "/api/v1/admin/studio-tickers",
  );
}

async function postAdmin(path, payload) {
  const token = await csrfToken();
  return fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": token,
    },
    body: JSON.stringify(payload),
  });
}

async function refreshSession() {
  const response = await fetch("/api/v1/admin/me", { credentials: "same-origin" });
  const signedIn = response.ok;
  form.hidden = signedIn;
  logoutButton.hidden = !signedIn;
  calendarPanel.hidden = !signedIn;
  storyPanel.hidden = !signedIn;
  companyPanel.hidden = !signedIn;
  messageEl.textContent = signedIn ? "Signed in." : "";
  await window.MvsAniListMappings.setSignedIn(signedIn);
  if (window.MvsAdminSources) {
    window.MvsAdminSources.setSignedIn(signedIn);
  }
  if (signedIn) {
    await loadCalendar();
    await loadStories();
    await loadCompanies();
  } else {
    resetCalendarForm();
    resetStoryForm();
    calendarList.replaceChildren();
    storyList.replaceChildren();
    calendarMessage.textContent = "";
    storyMessage.textContent = "";
    titleLinkList.replaceChildren();
    studioLinkList.replaceChildren();
    companyMessage.textContent = "";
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

storyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  storyMessage.textContent = "";
  try {
    const token = await csrfToken();
    const storyId = document.getElementById("story-id").value;
    const payload = {
      title: document.getElementById("story-title").value,
      body: document.getElementById("story-body").value,
    };
    const response = await fetch(
      storyId ? `/api/v1/admin/melodicvoice/${storyId}` : "/api/v1/admin/melodicvoice",
      {
        method: storyId ? "PUT" : "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": token,
        },
        body: JSON.stringify(payload),
      },
    );
    if (!response.ok) {
      storyMessage.textContent = "Could not save the story.";
      return;
    }
    resetStoryForm();
    await loadStories();
    storyMessage.textContent = "Saved.";
  } catch (_error) {
    storyMessage.textContent = "Admin is unavailable.";
  }
});

storyCancel.addEventListener("click", () => {
  resetStoryForm();
  storyMessage.textContent = "";
});

titleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  companyMessage.textContent = "";
  try {
    const response = await postAdmin("/api/v1/admin/titles", {
      kind: document.getElementById("title-kind").value,
      name_en: document.getElementById("catalog-title-en").value,
      name_uk: document.getElementById("catalog-title-uk").value || null,
      external_id: document.getElementById("catalog-title-external").value || null,
    });
    if (!response.ok) {
      companyMessage.textContent = "Could not save the title.";
      return;
    }
    titleForm.reset();
    await loadCompanies();
    companyMessage.textContent = "Title saved.";
  } catch (_error) {
    companyMessage.textContent = "Admin is unavailable.";
  }
});

studioForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  companyMessage.textContent = "";
  try {
    const response = await postAdmin("/api/v1/admin/studios", {
      name_en: document.getElementById("studio-en").value,
      name_uk: document.getElementById("studio-uk").value || null,
    });
    if (!response.ok) {
      companyMessage.textContent = "Could not save the studio.";
      return;
    }
    studioForm.reset();
    await loadCompanies();
    companyMessage.textContent = "Studio saved.";
  } catch (_error) {
    companyMessage.textContent = "Admin is unavailable.";
  }
});

titleMapForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  companyMessage.textContent = "";
  try {
    const titleId = document.getElementById("map-title-id").value;
    const response = await postAdmin("/api/v1/admin/title-tickers", {
      title_id: titleId ? Number(titleId) : null,
      symbol: document.getElementById("map-title-symbol").value,
    });
    if (!response.ok) {
      companyMessage.textContent = "Could not map the title.";
      return;
    }
    titleMapForm.reset();
    await loadCompanies();
    companyMessage.textContent = "Title mapped.";
  } catch (_error) {
    companyMessage.textContent = "Admin is unavailable.";
  }
});

studioMapForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  companyMessage.textContent = "";
  try {
    const studioId = document.getElementById("map-studio-id").value;
    const response = await postAdmin("/api/v1/admin/studio-tickers", {
      studio_id: studioId ? Number(studioId) : null,
      symbol: document.getElementById("map-studio-symbol").value,
    });
    if (!response.ok) {
      companyMessage.textContent = "Could not map the studio.";
      return;
    }
    studioMapForm.reset();
    await loadCompanies();
    companyMessage.textContent = "Studio mapped.";
  } catch (_error) {
    companyMessage.textContent = "Admin is unavailable.";
  }
});

refreshSession().catch(() => {
  messageEl.textContent = "Admin is unavailable.";
});
