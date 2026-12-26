# Admin login

There is one admin. The password is stored as an Argon2id hash. Docker reads that hash from `secrets/admin_password_hash` because Compose interpolates `$` in env files. Tests may pass `ADMIN_PASSWORD_HASH` directly. The plaintext password is not kept in the repository.

Until DNS and HTTPS exist, admin is reached only through an SSH tunnel to the loopback port. The public listener serves the public site and `/api/v1/` read endpoints. It returns 404 for `/admin` and `/api/v1/admin`. After sign-in, the loopback admin can create and edit calendar events, add titles and studios, map them to a ticker, and write MelodicVoice stories. A story stays a draft until admin publishes it. The public site reads published stories from `GET /api/v1/melodicvoice` and `GET /api/v1/melodicvoice/{id}`.

Example tunnel, after the stack is on the server:

```bash
ssh -L 8080:127.0.0.1:8080 <user>@<host>
```

Then open http://127.0.0.1:8080.

## Session cookie

- `HttpOnly`
- `SameSite=Strict`
- `Secure` when `COOKIE_SECURE=true`, after HTTPS
- path `/`

## CSRF

State-changing admin requests, including login, send `X-CSRF-Token`. The token must match the `mvs_csrf` cookie.

## Rate limit

Failed logins are limited per client address: 5 failures in 15 minutes, then HTTP 429. nginx also applies `limit_req` on the admin login path.

## Out of scope here

Multiple admin users. Publishing admin on the public IP. TLS certificates.
