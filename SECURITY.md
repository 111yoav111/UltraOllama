# Security

UltraOllama lets your own devices reach your models from the internet, and
lets other machines take part in running them, so it is built to fail closed.
This file describes the threat model and what is (and isn't) protected. It
merges OllamaGate's and OllamaPower's security notes (their last versions are
in [`docs/ollamagate/SECURITY.md`](docs/ollamagate/SECURITY.md) and
[`docs/ollamapower/SECURITY.md`](docs/ollamapower/SECURITY.md)) and adds what
the merge changed.

## Threat model

UltraOllama has three doors:

| Door | Who may reach it | What it guards |
|---|---|---|
| **The gate** (`gate.port`, 8443) | anyone who can reach the port: the internet, a tailnet or a tunnel | paired devices (phones, laptops, browsers) |
| **The hub's front door** (`127.0.0.1:11434`) | processes on the hub PC only | this PC's own clients, as Ollama's port did |
| **The control plane** (9000) and **the helpers' relays** (9001) | the LAN (`control.allowed_networks`), and Tailscale helpers when `control.remote_helpers = "tailscale"` | helper PCs that lend their GPU or RAM |

**Attackers:**

- anyone on the internet who can reach the gate, including someone who knows
  the address, scans for Ollama, or sniffs the network;
- anyone on the same network as the hub or a helper - another device on the
  LAN, a guest on the Wi-Fi, a compromised IoT gadget - who can connect to
  open ports, sniff traffic or sit in the middle of a connection;
- with remote helpers on, anyone on your tailnet;
- a paired device that tries to do more than it was allowed (other models,
  split mode, more tokens, other devices' sessions).

**Assets:** the hub, the helpers and the host machines themselves (no remote
code execution), the prompts and responses of every client, the models and
GPU time, and the credentials: device tokens, client certificates, the
cluster token, helpers' own tokens, pairing codes and the hub's key.

Out of scope: an attacker who already runs code as the owner on the hub or a
helper, and the security of the devices you pair.

## What's protected

### The gate

- **No anonymous access.** Every route except `/healthz` (and `/pair*` while the
  owner has a pairing window open) requires a device token.
  Requests to `/api/*` and `/v1/*` without a valid token get a generic `401`
  (no hint whether the path exists); unknown paths return `404`. There is no
  `Server` header, no OpenAPI/docs route, and no trailing-slash redirects.
- **Tokens.** 256-bit random (`secrets`), prefixed `og_dev_` so leaks are easy to
  spot. Only the SHA-256 hash is stored, and comparison is constant time. Tokens
  are never written to logs or the audit log.
- **Revocation is immediate.** A device's requests are tracked from the moment
  they are authenticated - including while the request body is still uploading -
  and revoking, suspending, rotating (without grace) or expiring a device aborts
  them. The credential is re-checked after the body arrives, before anything is
  sent upstream. A killed stream is cut even if the client has stopped reading.
- **Ollama stays local.** The upstream must be loopback (or the hub, in the same
  process). `doctor` and the startup check warn if Ollama's port answers on any
  non-loopback interface.
- **Header hygiene.** Only `Content-Type` and `Accept` are forwarded upstream
  (never `Authorization`, cookies, `X-Forwarded-*` or any `X-OllamaGate-*`
  header); only `Content-Type` comes back. Query strings are dropped. A test
  checks that a device's token, cookie and CSRF header reach neither Ollama nor
  llama-server.
- **Endpoint allowlist.** Only known inference endpoints are forwarded (exact
  method + path; model names reject `.`/`..` segments); model management is
  denied (`403`) unless granted per device. Granting it means full Ollama
  admin for that device: it can pull, copy, push or delete *any* model, whatever
  its model allowlist says. Only `insecure` (plain-HTTP) registries are refused,
  since they would let a device make Ollama connect into your LAN.
- **Resource limits.** Request headers must arrive within 15 s and bodies within
  120 s; bodies are capped at 20 MB; at most 512 connections in total and 32 per
  IP (IPv6 per /64); a TLS handshake must finish within 10 s; each device gets a
  small number of concurrent requests (default 2; model lists and info have
  their own pool and skip the queue). Upstream connect/read timeouts are
  enforced, and the upstream connection pool is bounded.
- **Clean shutdown.** Active streams are terminated as soon as shutdown starts.
- **TLS.** TLS 1.2 minimum with forward-secret AEAD ciphers only; plain HTTP is
  refused on any non-loopback interface. Self-signed keys are written `0600`.
- **Client IPs.** `X-Forwarded-For` / `CF-Connecting-IP` are ignored unless the
  direct peer is a configured trusted proxy (all `X-Forwarded-For` headers are
  considered, walking from the right).
- **Security headers.** `nosniff`, `X-Frame-Options: DENY`, a `default-src 'none'`
  CSP, `no-referrer`, `no-store`, and HSTS when TLS is on.
- **Audit log.** Bounded ring buffer; long fields (paths, user agents) are
  truncated. Metadata only.
- **Pairing.** Closed by default; while closed every `/pair*` route is an
  ordinary `404`. A window lasts 5 minutes, pairs exactly one device and is
  closed once its attempt budgets are used up (see below). Code: 8 Crockford base32 characters
  (40 bits, safe given the attempt cap and TTL). QR and link: separate 128-bit
  secrets carried in the URL **fragment**, so they never reach server logs or
  `Referer` headers; the page removes them from the address bar. Only SHA-256
  hashes of the secrets are kept, compared in constant time. Claims are
  rate-limited per client (10/min; IPv6 clients per /64), must be same-origin
  JSON (no cross-site form posts), and every open/fail/success/expiry is
  audited with IP and user agent. Device names are NFKC-normalised and
  stripped of control, bidi and combining characters.
- **Attempt budgets.** 5 wrong *codes* disable the code; the unguessable QR/link
  secrets have a separate, larger budget (50 wrong guesses). This deviates
  slightly from "5 attempts destroy the window" on purpose: otherwise anyone who
  notices a window is open could kill it with five junk requests. The window is
  destroyed once every method is used up.
- **Certificate fingerprint.** Pairing links carry `fp=<sha256>` for API clients
  that check the TLS certificate themselves and can pin it. The pairing page
  shows the fingerprint the *server reports* after a successful claim, which a
  man-in-the-middle would simply relay, so the page cannot detect one. On an
  untrusted network, compare the fingerprint in the browser's certificate viewer
  with the one on the server's screen.
- **Terminal safety.** Paths, user agents and other client-supplied text are
  stored with control characters escaped and escaped again on output, so no
  one can inject terminal escape sequences into the owner's CLI.
- **Audit log flooding.** Events that unauthenticated clients can trigger
  (failed logins, rate-limit hits, helpers' failed logins) are capped at 10 per
  client and 100 per event type per minute; the rest are only counted, so real
  events aren't flushed out.
- **Runtime settings** are limited to a small allowlist (public URL, pairing
  TTL/attempts, and the concurrency / model-management defaults for devices
  paired from then on - existing devices keep their own limits), are
  validated like the config file, audited, and never written to disk.
  `gate.public_url` must be `https://host[:port]` (plain `http` only for
  loopback) with no path, query, fragment or credentials, since it is embedded
  in pairing links and QR codes.
- **Per-device limits.** Token quotas (day/month), requests per minute and
  concurrency are enforced before anything goes upstream (`429` +
  `Retry-After`); `num_ctx` (when requested), `num_predict` / `max_tokens`
  (always, and never more than the tokens left in a quota) and `keep_alive`
  are clamped server-side; models outside a device's allowlist are refused and
  hidden from listings (`/api/tags`, `/api/ps`, `/v1/models`; failing closed).
  Because Ollama's Go JSON decoder matches keys case-insensitively, request
  keys at the levels it decodes into structs must be plain lowercase - so
  `"MODEL"` or `"ſtream"` can't smuggle a second value past the checks, and
  the body sent upstream is always re-serialised from what was checked, so
  duplicate keys can't either. `NaN`/`Infinity` are refused.
  Token usage comes from Ollama's own counts; interrupted streams, and requests
  abandoned before Ollama answered, are charged an estimate so quotas can't be
  dodged by disconnecting early. A global priority queue (with a wait limit)
  keeps one device from monopolising the pool.
- **Browser chat (`/app`).** A browser that pairs gets an `HttpOnly`, `Secure`,
  `SameSite=Strict`, `__Host-` session cookie holding its device token. Cookie-authenticated
  requests must also carry a CSRF header (an HMAC of the token under a
  per-process key), which cross-site pages can neither read nor forge; there is
  no CORS. `/app` and its assets require a valid session (`401` otherwise;
  `/app` itself explains how to pair again), have a strict CSP with no external
  resources, and render model output (and the pool view) as text only.
  Revoking the device ends the session.
- **Network modes.** In `tailscale` mode the gate binds only to the Tailscale
  address (never the LAN or `0.0.0.0`), so a device needs tailnet access *and*
  a device token. In `cloudflare` mode it stays on loopback and trusts only the
  local tunnel for client IPs (so a local process could spoof client IPs - it
  would already be on your machine). Renewed certificates (Tailscale, Let's
  Encrypt) are validated on a scratch context before being loaded into the live
  one, so a half-written or mismatched renewal never breaks TLS. Only
  self-signed certificates are pinned in pairing links (CA-issued ones change
  on renewal).
- **Notifications** are opt-in, carry metadata only (device name in quotes, IP,
  reason), and are asynchronous so they can't slow requests down. Pairing and
  lockdown alerts always go out; bans (which an attacker can mass-produce) are
  summarised once a minute, and dropped messages are reported. Request URLs are
  never logged (the Telegram URL contains the bot token). ntfy topics are readable by
  anyone who knows the name: use a long random one or your own server.
- **mTLS (opt-in, `tls.client_certs`).** At pairing each device also gets a
  client certificate (ECDSA P-256, `clientAuth` only) signed by a CA whose key
  exists only in process memory and is regenerated (with a new name, so
  clients don't offer stale certificates) on every start. The server keeps only
  the certificate's SHA-256; the key is sent once in the pairing response.
  Outside a pairing window the TLS handshake itself requires a certificate from
  that CA, so scanners never reach the HTTP stack; during a window a missing
  certificate is allowed so `/pair` works. Every authentication check (API,
  `/me`, `/app` cookie, ban bypass, the mid-request re-check) then requires the
  certificate that belongs to the token's device. TLS 1.3 only (1.2 sends the
  client certificate in the clear), no session tickets (a resumed session would
  skip the certificate check), and the certificate subject is random, so it
  identifies nothing. A token presented without its certificate gets the
  generic 401 and an `auth_failed reason=no_cert` audit entry (a sign the
  token leaked), but doesn't count toward bans: the caller had the right token.
  The certificate is issued before the device is created, so a failure can't
  leave a token-only device. Revoking the device revokes the certificate.
  The `.p12` uses legacy 3DES/SHA-1 wrapping because iOS and older Android
  can't import the modern format; its password is random (80 bits).
  **Limit:** the key is generated by the server and arrives in the same
  response as the token, so mTLS protects against a token that leaks *later on
  its own* (logs, config files, shoulder-surfing), not against someone who
  captured the pairing response or controls the device.
- **Host paths stay private.** Ollama names model files by absolute path in
  `/api/show` (`FROM /path/to/blob`), in `details.parent_model` of
  `/api/tags`, `/api/ps` and `/api/show`, and in raw Go error messages. Those
  responses are buffered and scrubbed: the `FROM` path becomes the model name,
  `ADAPTER` paths and `parent_model` are blanked, and an error whose message
  contains a path is replaced by a generic `upstream error`. Anything that isn't
  the JSON shape expected is replaced too (fail closed). Errors that arrive
  *inside* a 200 stream are not rewritten (the status line is already sent).
- **GeoIP (opt-in, `[geoip]`).** Countries come from a local `.mmdb` file;
  no address is ever sent to a lookup service. With `allow_countries` /
  `deny_countries`, requests from other countries are refused (`403`) before
  routing, ahead of bans and authentication, so a valid token doesn't get
  through from a blocked country. Non-global addresses (loopback, private,
  CGNAT/Tailscale) are never filtered; a public address the database can't
  place fails an allowlist. A database configured but unreadable stops the
  server from starting rather than silently dropping the rules. GeoIP is coarse:
  VPNs and proxies defeat it, so it narrows the crowd, it isn't authentication.

### `uo setup` and `ultraollama power setup` / `uninstall` (sudo)

UltraOllama itself never runs as root: the hub, the gate and the agent refuse
to, and so do `setup` and `uninstall`. Those two run as the user and call
`sudo --` only for fixed argument lists, never through a shell; the only values
in them are validated port numbers, `127.0.0.1` and this PC's private LAN
networks (at most a /16, never Docker or VM bridges). Every command is shown,
with a plain-language summary, before the user confirms; `--print` only shows
them.

- Ollama's port is set in a drop-in file of UltraOllama's own
  (`/etc/systemd/system/ollama.service.d/ollamapower.conf`, the name it had in
  OllamaPower); the owner's `override.conf` is never edited, and setup refuses
  if anything else already sets `OLLAMA_HOST`. Uninstall deletes that one file.
- Before adding a firewall rule, setup checks (read-only, independent of the
  system language) whether it exists already; such a rule is left alone and
  never removed by uninstall. Only rules really added are recorded, in an
  owner-only file.
- Uninstall refuses a record it didn't write (another port, a network that isn't
  a private LAN, an unknown firewall), so a tampered record can't make it close
  other ports. An uninstall that fails half-way keeps the record, and running it
  again finishes the job.
- Opening port 9000 exposes the control plane only: it drops non-private
  addresses before any handshake and only admits helpers holding the cluster
  token or a token of their own. Ollama's own API stays on loopback.
- `uo setup --remote` edits only `gate.enabled` (and `network.mode`, when the
  owner accepts Tailscale) in `config.toml`, and puts the file back if the
  result doesn't load.

### Remote access to the pool (the gate and the hub in one process)

- **In-process, not over the network.** Under `ultraollama serve` the gate hands
  an authenticated request to the hub's front door inside the process. Nothing
  new listens: the front door stays on loopback, and from outside the gate's
  authentication is the only way in. `hub.host` must stay loopback unless the
  owner passes `--i-know-what-im-doing`, and the gate only runs when the owner
  enables it (`gate.enabled`, off by default).
- **The hub trusts only what the gate set.** The device's identity, priority and
  rights travel in the in-process request scope, which no network client can
  write; HTTP headers can't claim to be a device. Local clients may still set
  their own priority with a header, as before; paired devices get theirs from
  their limits, and `critical` stays reserved for this machine.
- **Split mode is a right.** Split mode occupies every helper's GPU, so a device
  needs `allow_split` (off by default). Without it, the hub serves the device
  from Ollama when Ollama can run the model, refuses (`403`) when only split
  mode can, and never lets the device stop or replace someone else's split
  session. Model classes (`@hub`, `@split`) are decided by the hub, and lists
  and `/api/show` hide what the device may not use. Every rule looks models up
  by the one name Ollama resolves them to (`common/modelname.py`), so another
  spelling (`BIG:70b`, `registry.ollama.ai/library/big:70b`) is the same
  model, not a way around a rule.
- **These rights need one process.** Over a socket the hub can't tell a
  device from this PC's own clients, so when the gate runs in another process
  in front of a hub (`uo serve --no-hub --gate`, `ultraollama gate serve`),
  split rights and model classes don't apply; the gate says so at start.
- **The pool view tells devices nothing about the helpers.** `/app`'s pool view
  comes from a hub route that answers only in-process requests from the gate
  (`404` to anyone else) and lists only what the device may use; helpers appear
  as a count and a total of lent memory, never names, addresses or GPUs. A
  device's `/api/ps` keeps the engine but not the helpers' names, and a "too
  big right now" refusal gives no helper details.
- **Lockdown covers both.** `Ctrl+L` / `ultraollama gate lockdown on` answers
  every gate request, on every path (`/healthz` and `/pair` included), with
  the same `503` before authentication or routing, so it reveals nothing about
  which routes exist or whether pairing is open; it cuts all streams, refuses
  pairing, and pauses lending from every helper (a running split session gives
  its GPUs back). Devices and helpers are kept. (The gate's port still accepts
  connections and completes TLS handshakes.)

### The hub's front door

- **Loopback only.** The Ollama-compatible API listens on `127.0.0.1`; any
  other address is refused unless started with `--i-know-what-im-doing`, and
  then a warning stays in `status`. It has no authentication by design: it
  replaces Ollama's own local port, and remote access is the gate's job.
- **Web pages can't use it.** Requests whose `Host` isn't a local name are
  refused with `403` (DNS rebinding: a page under `evil.example` re-pointed at
  127.0.0.1), using Ollama's own rules (and, like Ollama, only while the front
  door listens on loopback). `Origin` is forwarded, so Ollama's CORS policy
  (`OLLAMA_ORIGINS`) still decides which web origins may call it, and its
  CORS answers are passed back unchanged. Requests served in split mode never
  reach Ollama, so the front door applies Ollama's origin policy itself
  (defaults plus `OLLAMA_ORIGINS` from the hub's environment): other origins
  get `403`, and llama-server's own "allow every origin" headers are never
  passed on.
- **Ollama stays local.** `ollama.url` must be a loopback address and may not
  be the front door's own port. `doctor` flags Ollama's port or the front
  door's port answering on any non-loopback interface, and a non-loopback,
  all-interfaces or malformed `OLLAMA_HOST`.
- **Header hygiene.** Requests reach Ollama with the client's headers except
  hop-by-hop ones, `Host`, `Content-Length`, `Accept-Encoding`, `Expect`,
  cookies and every `X-OllamaPower-*` and `X-OllamaGate-*` header; Ollama needs
  the rest (Origin for its CORS check, Authorization and Content-Encoding for
  its Codex and cloud proxies). Responses come back with Ollama's headers
  except hop-by-hop ones, `Set-Cookie`, `Server` and `Date`. No docs/OpenAPI
  routes, unknown paths `404`.
- **Bounded resources.** Inference bodies are capped (100 MB), the queue is
  capped (256) with a wait timeout, connections are capped (512), upstream
  connect/read timeouts apply, and a client that disconnects stops its
  generation in Ollama. Active streams are cut as soon as shutdown begins.
- **No content in logs.** Request logs hold metadata only; the generation-speed
  tap reads Ollama's final timing object and keeps nothing else.

Out of scope here: any local process running as you can use the front door,
as it could use Ollama directly before.

### Owner-only files and the admin channels

- **Owner-only files.** `.env`, `state.json`, its backup, the logs and the TLS
  keys are `0600` in a `0700` directory, written atomically; symlinked or
  foreign-owned directories are refused. `doctor` checks the permissions: the
  config directory, token, hub key and admin secrets readable by others, or
  any file writable by others, is an error; other files readable by others a
  warning. On Windows the files rely on the user profile's ACL instead;
  `doctor` warns when `ULTRAOLLAMA_CONFIG_DIR` moves them outside it. Every
  server command refuses to run as root unless started with `--allow-root`.
- **Admin channels.** The CLI reaches the running gate and hub only over local
  channels (a `0600` Unix socket in a `0700` directory, or `127.0.0.1` on a
  random port on Windows), each keyed by a 256-bit secret in an owner-only
  file. The secret never crosses the channel: the server sends a fresh
  challenge per connection, every request answers it with an HMAC over a
  single-use nonce, and every reply carries the server's own HMAC. A process
  that grabs a stale port learns nothing and can't forge answers (or feed the
  CLI fake pairing links). The run directories must be real, owner-owned
  directories (no symlinks). A second instance using the same config
  directory is refused. There is no remote admin API. Admin actions are
  audited; device views never include token hashes.
- **Admin GUI.** A page on `127.0.0.1` (port 11433), inside the `uo serve`
  process; no setting puts it on another address. Every API call needs a
  256-bit token made at startup, compared in constant time. The browser gets
  it in the link's `#fragment`, which is never sent to a server, logged or put
  in a Referer, and the page moves it to `sessionStorage` and out of the
  address bar. `uo serve` and `uo gui` open the link through an owner-only
  redirect file in `run/`, so it is never on a browser's command line (which
  other local users can read); the plain link is printed only by
  `uo gui --print`. There are no cookies, so other sites have nothing to
  forge requests with, and no CORS headers. Requests whose Host isn't
  `127.0.0.1:<port>` or `localhost:<port>` get nothing, not even the page, so
  DNS rebinding learns nothing. The page has a strict CSP (`script-src 'self'`,
  nothing from outside, no framing), inserts every remote-controlled string
  (names, user agents, IPs, model names, logs) as text, never as HTML, and
  only JSON bodies up to 64 KiB are read. Calls go to the same audited admin
  services as the CLI. The token changes on every start.
- **Admin TUI.** Runs inside the server process and acts only through the same
  audited admin services as the CLI; it has no network surface. Client-supplied
  text (device and helper names, user agents, paths, model names) is rendered
  as literal text, never as Rich/Textual markup (toasts included), with
  control characters escaped and long values cut *before* escaping. Logs,
  including uvicorn's, go to an in-memory buffer shown on screen, never to the
  terminal under the TUI. Revoke, rotate, suspend, lockdown and quit (also
  Ctrl+Q) ask for confirmation, and the default button is "No". If the TUI
  ever crashes, the servers keep running headless instead of dropping every
  device. Redraws are throttled and limited to the visible tab, so a request
  flood can't starve the proxy through the shared event loop.
- **Service install** always installs a per-user service (systemd user unit,
  LaunchAgent, or the user's Startup folder on Windows). Paths in the systemd
  unit are escaped (`%`, `$`), and control characters are refused.

### The control plane (helpers)

- **Who may connect.** The control port (9000) drops connections from outside
  `control.allowed_networks` (private ranges, loopback and CGNAT/Tailscale by
  default) before sending a single byte; `doctor` warns if public ranges are
  added. At most `max_nodes` handshakes run at once, at most
  `max_pending_per_ip` (4) of them from one IP, and each must finish (RSA
  exchange and hello) within `handshake_timeout` (10 s) of the connection
  being accepted.
- **The hub can't be impersonated.** The hub's RSA key is persistent
  (`hub_key.pem`, owner-only) and agents pin its SHA-256 fingerprint on first
  use (`known_hub`): after a pairing code proved it (below), after the owner
  compared it with what the hub prints, or given up front in a pairing link or
  with `--hub-fingerprint`. A headless agent with no way to ask refuses
  unknown keys. The pin is checked **before any credential is sent**; a
  changed key stops the agent with an alert, and it does not retry.
- **Pairing a helper.** `nodes pair` opens a window (at most one, closed on
  first use or on expiry) with a 10-character code (about 50 bits) and a
  256-bit link secret. As with the gate, `pairing.max_attempts` wrong tries
  disable the code but not the link secret (so junk proofs from the LAN can't
  close it), and ten times as many close the window. A proof that isn't 64 hex
  characters is a wrong try. A full hub or an already paired node id is
  refused before the window is used. **The code never crosses the
  wire, and it authenticates both ends:** the helper sends an HMAC of the
  hub key's fingerprint as *it* sees it and its node id, keyed by the code. A
  machine in the middle shows the helper its own key, so the proof it could
  relay is bound to the wrong fingerprint and the real hub refuses it. The hub
  answers with its own HMAC, which only something that knows the code can
  compute, so a fake hub can't make the helper trust it; only then does the
  helper pin the key. Whoever answers at the hub's address while a window is
  open (a fake hub) receives an HMAC of the code and could try to guess it
  offline - hours to days of GPU time for 50 bits, while the window lasts
  minutes and the code works once, so a guessed code is worth nothing; the
  link secret can't be guessed at all. A helper that is pairing sends no
  stored token: it goes nowhere before the hub's key is pinned.
- **Tokens.** A paired helper gets its own 256-bit token; the hub stores only
  its SHA-256, per node id, in `state.json`. The shared cluster token (for
  helpers that joined the older way) is checked in constant time inside the
  encrypted session, and `control.allow_cluster_token = false` turns it off. It
  never logs in as a helper that has its own token (no taking over a paired
  helper's identity). A wrong token stops the agent (no retry loop).
- **Revoking a helper** deletes its token, disconnects it and refuses its node
  id from then on, even with the cluster token, until it pairs again with a
  new code. A helper that joined with the cluster token could come back under
  a new node id while that token is accepted; revoking one says so, and how to
  close it (rotate the token, or `allow_cluster_token = false`). `ultraollama devices revoke` revokes every role of a device: the
  client in the gate and the helper in the hub.
- **Failed logins are banned.** 5 failures (bad token or pairing proof,
  malformed or oversized handshake, timeout, a handshake abandoned before the
  hello, going over the per-IP handshake limit) from one IP in 10 minutes ban
  it for an hour, doubling on repeat up to a week. Banned IPs are dropped
  before the handshake. A successful login clears that IP's count (not an
  active ban), so a helper that hangs up once to ask its owner about the hub's
  key isn't penalised.
- **Nothing large before authentication.** Frames are capped at 64 KB until
  the credential checks out.
- **Strict protocol.** One module defines every message, its direction and
  field types; anything else drops the connection. Protocol majors must match
  (an outdated helper is shown as incompatible, with the fix; a helper newer
  than its hub says the hub needs updating). Pairing refuses an incompatible
  helper before it uses up the window.
- **Agent reports are untrusted.** Capabilities, telemetry and test results
  are bounded in size and depth and made terminal-safe before the hub stores
  or shows them. Agents can't make the hub run anything.
- **The helper's owner decides.** Lending rules live on the helper and only its
  owner changes them; the hub can pause, kick or revoke a helper but never
  widen what it lends. Unencrypted direct mode needs **both** owners to opt in
  and keeps a warning on screen.
- **Helpers never run models on their own.** They only lend GPU/CPU to the
  hub's engine (split mode). There is no way for the hub to make a helper run
  Ollama or any other program than the pinned, hash-checked `rpc-server`, and
  the hub chooses none of its arguments beyond one of the devices the owner
  lends and, only if the owner allows it (`disk_cache`), the disk cache.
- **One audit log.** Under `ultraollama serve` the hub's helper events
  (paired, connected, disconnected, kicked, revoked, failed logins) are copied
  into the gate's audit log with whitelisted metadata only: the helper's name,
  a reason, its agent version and its address. A test feeds one a token and a
  prompt and checks neither is kept.

### Helpers outside the LAN (experimental, off by default)

With `control.remote_helpers = "tailscale"`:

- the hub checks at start that Tailscale is running (and refuses to start if
  not); `control.allowed_networks` must include Tailscale's ranges;
- a helper connecting from a tailnet address must hold its **own** token (be
  paired); the shared cluster token is accepted from the LAN only;
- any other address outside the LAN ranges is refused, even if the owner added
  it to `allowed_networks`: Tailscale is the only way in from outside;
- a remote helper's split-mode tunnel is always **secure** (TLS 1.3 inside
  WireGuard); setting it to direct is refused, and a direct setting from its
  LAN days is switched back on connect;
- remote helpers get layers only when the model doesn't fit without them, and
  automatic split mode still needs a benchmark showing it faster than Ollama.

Anyone on your tailnet can reach the control port, as anyone on your LAN can:
they still need a pairing code or a token, and they are banned like anyone
else after failed tries. A helper outside your home sees the weights and the
activations of its layers, like any helper: lend only to and from PCs you
trust.

### Split mode

- **Pinned, verified llama.cpp.** Every machine runs one pinned release. Each
  archive's size and SHA-256 are stored in UltraOllama (llama.cpp publishes no
  checksums); a download that doesn't match is deleted and never unpacked or
  run. Unpacking refuses absolute paths, `..`, links pointing outside the
  install directory and device files. The build number is checked before use;
  a helper with another build is shown as incompatible.
- **`rpc-server` only on loopback.** llama.cpp RPC has no authentication or
  encryption and executes whatever its client asks, so it is always started
  with `-H 127.0.0.1` on a random port and only while the hub uses it.
- **The helper's relay.** The agent forwards to `rpc-server` through a relay
  that listens only on the interface the hub connects from and only during a
  session, accepts at most 8 connections, and drops any connection that
  doesn't come from the hub's address **on the raw socket, before reading a
  byte or doing any TLS work**. The limit counts each connection from accept
  (TLS handshake included) until it is closed.
- **The helper's owner keeps control.** The agent checks every `rpc_start`
  itself against its own rules (paused, GPU allow-list, CPU lending, direct
  mode, VRAM cap) instead of trusting the hub. Pausing or changing the rules
  ends a running session at once. `rpc-server` has no memory limit of its own,
  so the cap is enforced by the hub's layer placement (`--tensor-split`); a
  compromised hub could ignore it, as it could ask for anything the owner
  lends.
- **`llama-server` only on the hub's loopback, with a key.** It listens on
  `127.0.0.1` on a random port. It allows every web origin, so it is started
  with a random API key (passed in its environment, not on the command line)
  that only the front door sends; a web page that finds the port gets `401`.
- **Untrusted helper answers.** Ports, memory figures and device names in
  `rpc_ready` are type- and range-checked; the hub connects to the address it
  sees for the helper's control connection, never to an address the helper
  names.
- **Model files are only read.** The hub reads Ollama's GGUF blob (header
  parsed by a bounded, dependency-free reader) and llama-server loads it
  read-only. Request content is translated in memory and never logged.

### Split-mode tunnel

- **Encrypted by default.** Split-mode traffic (model weights, activations,
  RPC commands) travels inside **TLS 1.3 only**, with mutual authentication.
- **Per-session pinned certificates, no CA.** For every split session (and
  every tunnel test) the hub and the helper each generate a fresh EC P-256
  key and a self-signed certificate. Only the certificates are exchanged,
  inside `rpc_start`/`rpc_ready` on the control channel, which is itself
  encrypted and authenticated (the helper's credential + the pinned hub key).
  Private keys never leave the machine that made them and are never written
  anywhere but a short-lived owner-only temp file while `ssl` loads them. Each
  side trusts exactly the other's certificate for that session; after the
  handshake the certificate's SHA-256 and the TLS version are checked again. A
  certificate from an earlier session, or from anyone else, is refused.
- **Direct mode needs both owners.** The hub's owner (`nodes tunnel <helper>
  direct`) *and* the helper's owner (`allow_direct`). If only one opted in,
  secure is used; the helper itself refuses a direct-mode request its owner
  didn't allow. Nothing ever falls back to plaintext on its own. While direct
  mode is in effect, the TUI and `status` show a warning. Remote helpers can't
  use it.
- **The hub's local relay serves only llama-server's user.** `llama-server`
  speaks plain TCP to a relay on the hub's `127.0.0.1`, which carries it into
  the tunnel. On Linux the relay checks (via `/proc/net/tcp`) that each
  connection comes from a process of the user running the hub and refuses
  anyone else, so other local users can't reach a helper's `rpc-server`
  through it. It relays at most 16 connections at once.
- **Overhead is measured, not guessed.** `nodes tunnel-test` measures the real
  path in both modes so the owner can decide; see `docs/BENCHMARKS.md`.

### The planner

- **No client can choose the engine.** Benchmarks steer their own requests
  with `X-OllamaPower-Engine` / `-Helpers` / `-Ctx` headers, which are
  honoured only together with `X-OllamaPower-Bench` carrying a random secret
  the hub makes at every start (compared in constant time). Without it they
  are ignored, and like every `X-OllamaPower-*` header they never reach
  Ollama. The gate drops them anyway.
- **Benchmarks use a synthetic prompt** (fixed English text with a random
  first line), never anything a client sent; only timings are stored.
- **Answers are never faked.** If llama-server dies mid-answer, the stream
  ends with an error object, never with a `done` object that would make a
  cut-off answer look complete. A failure before the first token is retried
  on Ollama instead, so the client gets a real answer.
- **Decisions can't go stale silently.** A split decision is tied to the
  model digest, context, llama.cpp build and the exact helpers with their
  tunnel modes; if a helper's tunnel mode changes (e.g. to direct), the old
  decision no longer applies.
- **Availability, honestly:** an automatic benchmark unloads Ollama's models
  while it runs (only when the hub has been idle for `planner.idle_seconds`,
  and it stops as soon as a request arrives). Turn it off with
  `planner.auto_benchmark = false`.

### Lending controls

- **The schedule and auto-yield are decided on the helper**, from its own
  clock and its own GPU readings; the hub is only told the result
  (`lending`, `paused` or `yielding`, with a reason) and can't override it.
  The agent refuses `rpc_start` whenever it isn't lending.
- **Pause is instant:** any split session using the helper ends at once.
  Schedule ends and auto-yield are graceful: the hub gets up to 45 s to finish
  its current answers and release the helper, then the agent stops
  `rpc-server` by itself anyway.
- **Auto-yield looks at nothing new:** only the GPU load percentage the hub
  already sees in the heartbeats. No process names or lists are read or
  reported; the hub learns "yielding" and which GPU was busy.
- **Lend and borrow** (opt-in, `limits.lend_bonus`) only ever *raises* a
  linked device's daily token quota, by a capped share of the tokens its own
  helper generated for *other* devices. The ledger behind it keeps counts per
  helper and requesting device id, in memory only, never content.

### One ban list

The gate and the control plane share one ban list (`[bans]`): 5 failures in 10
minutes ban an address for an hour, doubling on repeat up to a week, and a
full table keeps every active ban. Only *distinct* wrong bearer tokens /
pairing codes count at the gate: anonymous requests don't (any website can
make its visitors send those, which would turn bans into a weapon), and
neither does a device retrying its old token after a restart. Banned clients
are refused before any routing, `/healthz` included - unless the request
carries a valid device credential, so paired devices behind the same NAT as
an attacker keep working. Loopback is never auto-banned at the gate (the
control plane counts loopback failures too). IPv6 addresses are grouped per
/64.

### Control-plane encryption

- **Encrypted control plane.** Every packet after the handshake is one
  AES-256-GCM frame with a fresh random 96-bit nonce (tested for uniqueness);
  tampered or truncated frames, and frames from another session, fail
  authentication and drop the connection. The helper picks a random 256-bit
  secret and sends it to the hub with RSA-2048 OAEP-SHA256; the session key
  is derived from it with HKDF-SHA256, salted with a fresh random nonce from
  each side (control protocol 2).
- **No replay, reordering or reflection.** Each frame is bound (as GCM
  associated data) to its sender's role and a per-direction counter, so a
  frame re-sent, reordered or bounced back to its sender is rejected. Frames
  are encrypted under the connection's write lock, so concurrent senders can't
  put them on the wire out of order. Because the hub's nonce goes into every
  session key, a whole recorded session replayed to the hub later gets a
  different key and fails on its first frame (counted as a failed login).
  Protocol-1 helpers, which don't use the nonce, are only ever told to
  update, never admitted.
- **Nothing large before authentication.** Until the credential is checked the
  hub reads one plaintext handshake blob of at most 10 KB, then encrypted
  frames of at most 64 KB whose decompressed payload is also capped at 64 KB.
- **Safe deserialisation.** Payloads are msgpack dicts (never pickle);
  extension types stay inert data. Decompressed payloads are capped (64 KB
  before authentication, 16 MB on the control channel after it, 64 MB for any
  packet), so a small zstd "bomb" can't exhaust memory, and every size field
  is bounded before anything is allocated.
- **Token auth.** Helpers prove membership with a 256-bit token from
  `secrets`, sent only inside the encrypted session and compared in constant
  time. Empty or short tokens are refused.

### Supply chain

Dependencies are pinned with hashes (`requirements.lock`,
`requirements-dev.lock`) and audited with `pip-audit` in CI; the CI actions are
pinned by commit SHA. llama.cpp is pinned and hash-checked (above). No network
call leaves the machine unless the owner turns it on (notifications, the
llama.cpp download); GeoIP is an offline database.

## Known limitations

- **All gate state is in memory by design:** a restart unpairs every device
  and resets usage counters, bans and the audit log (and invalidates client
  certificates). Helpers' credentials persist (as hashes) so they rejoin.
- A self-signed certificate makes browsers warn; pin the fingerprint in API
  clients or use Tailscale / a real certificate.
- **Trust on first use for cluster-token helpers.** If someone already
  impersonates the hub at the moment a helper connects for the very first
  time *and* the owner confirms without comparing fingerprints, the helper
  trusts the wrong hub. Pair helpers with a code or link instead (the code
  proves the key), compare the fingerprint, or pass it with
  `--hub-fingerprint`.
- **No forward secrecy on the control plane.** Session keys come from a secret
  wrapped with the hub's long-term RSA key, so someone who recorded control
  traffic *and* later steals `hub_key.pem` can decrypt it, tokens included.
  Keep `hub_key.pem` owner-only; if it leaks, make a new key and token and
  pair the helpers again. (Split-mode TLS 1.3 uses ephemeral keys and is not
  affected.)
- **Per-IP handshake limits are per address.** A LAN host that can use many
  IPv6 addresses gets that many allowances; the global `max_nodes` cap on
  unfinished handshakes still applies.
- **Direct mode is unencrypted by design.** When both owners opt in, model
  weights, activations (which reveal prompts and answers to someone who can
  decode them) and RPC commands cross the LAN in plain TCP. Anyone who can
  sniff the LAN, or spoof the hub's IP, could read it or reach `rpc-server`
  through the relay while a session runs. Use it only on a wired LAN you
  trust; secure mode has none of these problems.
- **Other local users** on the hub (macOS, Windows) could connect to the hub's
  local tunnel relay while a session runs and so reach a helper's
  `rpc-server`; the owner check is Linux-only for now. On a helper they can
  connect to `rpc-server` on its loopback port while a session runs (it has no
  authentication). On the hub they can reach `llama-server`'s port, but not use
  it without the key; `/health` is open. Don't run the hub or lend a machine
  shared with people you don't trust.
- **A helper sees what it computes:** the weights of its layers and their
  activations. Pair only helpers you trust, on the LAN or over Tailscale.
- **Network-test throughput** runs over the encrypted control channel, so it
  understates a fast link; `nodes tunnel-test` measures the split-mode path.
- Token quotas are only as exact as Ollama's own counts; interrupted streams
  are estimated (about one token per streamed chunk). They bound output in
  advance (`num_predict`) but charge input afterwards, and a device's
  concurrent requests each see the same remaining quota, so a device can end
  up somewhat over its quota.
- `max_num_ctx` caps a context size the client *asks for*; requests that
  don't ask get the model's own default (setting it on every request would
  force model reloads).
- In `cloudflare` mode every connection comes from the local tunnel, so the
  per-IP connection cap can't apply; rate limits and bans still use the
  client IP the tunnel reports.
- The browser chat keeps conversations only in the page (lost on reload);
  nothing is stored server-side.
- `ultraollama gate devices rotate` prints the new token on the owner's
  terminal; it must be delivered to the device out of band.
- The admin channels and the admin GUI write runtime files (`run/`,
  `gate-run/`) that are removed on shutdown. They exist only because CLI commands need to reach the
  running servers.
- Anyone who can act as your OS user can administer UltraOllama (by design).
- On Windows, POSIX file modes don't apply; keys, tokens and admin secrets rely
  on the per-user profile ACLs, so keep the config directory in your profile
  (the default `%APPDATA%`).

## Supported versions

UltraOllama is pre-1.0: security fixes land on `main` only, so stay on the
latest version (`pipx upgrade ultraollama`) on every PC.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. Report it
privately through GitHub's
[private vulnerability reporting](https://github.com/111yoav111/UltraOllama/security/advisories/new)
(the repository's *Security* tab, then *Report a vulnerability*).

Helpful details: the UltraOllama version or commit, your OS and network mode,
the steps to reproduce, and what an attacker gains. Please leave out real
device tokens, client certificates, pairing secrets, helper tokens and
prompts. This is a spare-time project, so responses are best effort; once a
fix is out the advisory is published, with credit if you want it.
