const messageEl = document.getElementById("message");
const form = document.getElementById("login-form");
const logoutButton = document.getElementById("logout");

async function csrfToken() {
  const response = await fetch("/api/v1/admin/csrf", { credentials: "same-origin" });
  if (!response.ok) {
    throw new Error("csrf");
  }
  const body = await response.json();
  return body.csrf_token;
}

async function refreshSession() {
  const response = await fetch("/api/v1/admin/me", { credentials: "same-origin" });
  const signedIn = response.ok;
  form.hidden = signedIn;
  logoutButton.hidden = !signedIn;
  messageEl.textContent = signedIn ? "Signed in." : "";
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

refreshSession().catch(() => {
  messageEl.textContent = "Admin is unavailable.";
});
