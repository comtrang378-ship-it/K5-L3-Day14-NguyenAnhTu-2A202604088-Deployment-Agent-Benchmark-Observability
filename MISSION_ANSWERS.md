# Day 14 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found

| # | Location | Anti-pattern | Impact |
|---|---|---|---|
| 1 | `01-localhost-vs-production/develop/app.py`, `OPENAI_API_KEY` and `DATABASE_URL` | Sensitive-looking values are hardcoded in source (the current values are examples). | Real credentials could be exposed if committed; rotate any real key that has been exposed. |
| 2 | `develop/app.py`, `DEBUG` and `MAX_TOKENS` | Configuration is fixed in source and does not use environment variables. | Settings cannot be safely varied between local, staging, and production. |
| 3 | `develop/app.py`, `/ask` handler | Uses `print()` and prints the API key. | Logs are difficult to query, and a real key would be leaked. |
| 4 | `develop/app.py` | No health or readiness endpoint. | A platform cannot check whether the process is alive or ready. |
| 5 | `develop/app.py`, `uvicorn.run()` | Binds to fixed `localhost:8000` and enables `reload=True`. | It is inaccessible outside the process, ignores platform-provided ports, and reload is unsuitable for production. |

### Exercise 1.2: Runtime checks

The Develop app returned HTTP 200 for `POST /ask?question=Hello` when `PYTHONUTF8=1` was set. Without UTF-8 mode, printing the Vietnamese mock response in the Windows `cp1258` terminal raised `UnicodeEncodeError` and returned HTTP 500. `GET /health` returned 404, and sending JSON to Develop's `/ask` returned 422 because it expects `question` in the query string.

Production returned HTTP 200 for `GET /`, `/health`, `/ready`, and `/metrics`, and for `POST /ask` with a valid JSON body. Sending no JSON body to Production's `/ask` returned HTTP 500 because the handler calls `request.json()` without handling an empty body.

Tests ran on Windows with Python 3.12.10. Port 8000 was already in use, so the apps were tested on ports 18080 and 18081. Develop was started through Uvicorn on port 18080 because its script fixes its port; Production used `PORT=18081`.

### Exercise 1.3: Develop and Production comparison

| Feature | Develop | Production | Why important |
|---|---|---|---|
| Secrets | Example key/URL are in source. | `config.py` reads keys from environment; Production fails fast if `AGENT_API_KEY` is absent. The key is not yet used to protect `/ask`. | Keeps secrets out of source and makes their configuration environment-specific. |
| Configuration | `DEBUG` and `MAX_TOKENS` are hardcoded. | Centralized settings read environment variables with defaults. `config.py` does not load `.env` files itself. | Supports consistent, environment-specific configuration. |
| `/ask` contract | `POST /ask?question=Hello`. | `POST /ask` with JSON `{"question":"Hello"}`. | Clients must use the correct contract; the two apps are not interchangeable. |
| Logging | `print()` and prints the key. | Uses `logging` and does not print the key, though nested JSON messages can make some log lines invalid JSON. | Structured logs are easier to process and should not expose secrets. |
| Health/readiness | No health endpoint. | `/health`, `/ready`, and `/metrics` are present; `/metrics` returns JSON metadata, not Prometheus format. | Orchestrators need health and readiness signals. |
| Host/port | Fixed `localhost:8000`. | Binds to `0.0.0.0` and reads `PORT`. | Allows external traffic and platform-assigned ports. |
| Reload | Always enabled. | Enabled only in debug mode. | Prevents unintended reloads in production. |
| Shutdown | No lifecycle hook. | FastAPI lifespan handles startup/shutdown; there is no custom cleanup for external resources. | Provides a place to close resources gracefully. |

## Part 2: Docker

### Exercise 2.1: Dockerfile questions

1. **Base image:** `python:3.11`, the full Python image.
2. **Working directory:** `/app`.
3. **Why copy `requirements.txt` first:** Docker caches each build layer. Dependencies are reinstalled only when the requirements file changes; editing application source does not invalidate the dependency-install layer. Keep this before `COPY . .` (or other frequently changing source copies).
4. **`CMD` vs `ENTRYPOINT`:** `CMD` supplies the default command or arguments and is replaced by a command passed to `docker run`. `ENTRYPOINT` defines the executable to run; arguments supplied to `docker run` are normally passed to it. They can also be combined, with `CMD` providing default arguments to `ENTRYPOINT`.

### Exercise 2.2: Build and run

Built from the repository root:

```text
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
```

Container checks (HTTP status and observed response):

| Request | Result |
|---|---|
| `GET /health` | HTTP 200 |
| `POST /ask?question=What%20is%20Docker%3F` | HTTP 200; `{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}` |

The Develop endpoint expects `question` in the query string; a JSON body is not its request contract.

### Exercise 2.3: Multi-stage build and measured image sizes

The builder stage installs `gcc` and `libpq-dev`, then installs Python requirements. The runtime stage starts from a clean slim Python base, copies the installed packages and application files, and runs as the non-root `appuser`. Build tools and builder-stage layers are not shipped in the final image, reducing its size and attack surface.

To pin the Debian release and avoid the floating `python:3.11-slim` tag resolving to binaries that would not execute in this Docker environment, both stages in `02-docker/production/Dockerfile` use `python:3.11-slim-bookworm`.

Measured with `docker images` after building the two images on 2026-11-26:

| Image | `docker images` size | Exact image bytes |
|---|---:|---:|
| `my-agent:develop` | 1.67GB | 1,667,779,915 |
| `my-agent:advanced` | 248MB | 247,882,751 |

Reduction: `(1,667,779,915 - 247,882,751) / 1,667,779,915 × 100` = **85.14% smaller**.

The Production image's `/health` endpoint returned HTTP 200. A valid JSON `POST /ask` also returned HTTP 200.

### Exercise 2.4: Compose stack and Nginx test

```text
Client
  │ HTTP :80
  ▼
Nginx :80 ──reverse proxy──► agent :8000 (one container, two Uvicorn workers)
                                  │
                                  ├── Redis :6379  (REDIS_URL; persistent redis_data volume)
                                  └── Qdrant :6333 (QDRANT_URL; persistent qdrant_data volume)

All services communicate on the internal Compose bridge network.
Redis and Qdrant wait for healthy checks before the agent starts.
Only Nginx publishes host ports (80 and 443); the Nginx config currently listens on port 80.
```

Compose starts four services: `agent`, `redis`, `qdrant`, and `nginx`. The application receives Redis and Qdrant URLs through environment variables, but this sample `main.py` does not yet use those services.

Started with `docker compose -p cp2-docker -f 02-docker/production/docker-compose.yml up -d --build`. All four containers started; agent, Redis, and Qdrant reported healthy.

Tested through Nginx:

| Request | Result |
|---|---|
| `GET http://localhost/health` | HTTP 200 |
| `POST http://localhost/ask` with `{"question":"What is Docker?"}` | HTTP 200 with a JSON answer |

The Compose file references `02-docker/production/.env.local`. An empty local file was used for this test; it is ignored by Git and contains no secrets. A fresh checkout needs an empty file there before Compose can start.

## Part 4: API Security

### Exercise 4.1: API key authentication

`04-api-gateway/develop/app.py` protects `POST /ask` with the `verify_api_key` dependency. It compares the `X-API-Key` header with `AGENT_API_KEY`. Missing key returns 401, a wrong key returns 403, and the configured key returns 200. The key can be rotated by changing the environment variable and restarting the app; update clients to use the new key and never commit or log it. The startup output was changed to avoid printing the key.

### Exercise 4.2: JWT authentication

I obtained a JWT by posting `{"username":"student","password":"demo123"}` to `/auth/token`. The token is signed with `JWT_SECRET`, contains the user's subject and role, and expires after 60 minutes. The `/ask` dependency validates the bearer token before processing. The test token and signing secret were not recorded here.

### Exercise 4.3: Rate limiting and HTTP test results

The limiter stores timestamps in a deque per username and removes entries older than 60 seconds. This is a sliding-window log (not a fixed-window counter). `student` is limited to 10 requests/minute; `teacher`/admin gets 100/minute, not an unlimited bypass. State is in memory, so a multi-process or multi-instance deployment needs a shared store such as Redis.

The following `curl -i` responses were captured locally. The token is omitted; the authenticated 200 used a freshly obtained student token. Request 11 in the same 60-second window returned 429.

The Develop API-key test also returned 401 when the header was missing, 403 for `X-API-Key: wrong-key`, and 200 for the configured key. Its startup message no longer prints the configured key.

**No bearer token — 401:**

```text
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 09:42:24 GMT
server: uvicorn
www-authenticate: Bearer
content-length: 76
content-type: application/json
vary: Origin
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
```

**Valid bearer token — 200:**

```text
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:42:24 GMT
server: uvicorn
content-length: 187
content-type: application/json
vary: Origin
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":0.999982}}
```

**Request 11 — 429:**

```text
HTTP/1.1 429 Too Many Requests
date: Thu, 26 Nov 2026 09:42:26 GMT
server: uvicorn
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
retry-after: 59
content-length: 98
content-type: application/json
vary: Origin
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

### Exercise 4.4: Cost guard

The demo tracks estimated token usage per user and globally. It prices input at `$0.00015/1K` tokens and output at `$0.0006/1K`, warns at 80% of the per-user daily budget, returns 402 when that budget is reached, and returns 503 when the global daily budget is reached. The demo limits are `$1/day` per user and `$10/day` globally. Daily records now roll over in UTC, and the `/ask` response reports remaining budget rather than amount spent.

The guard and rate limiter address different risks: rate limiting bounds request volume over a short window, while the cost guard tracks weighted spend over a day. Both are needed because a small number of expensive requests can exceed a budget without exceeding a request-rate limit, and many cheap requests can still overload the service.

This repository's Part 4 example stores usage in process memory, so counters reset on restart and are not shared across replicas. It checks accumulated spend before the next LLM call and records the current call afterward; a production implementation should reserve an estimated cost before calling the provider and persist usage atomically in Redis or a database. The monthly Redis example in `CODE_LAB.md` is a different exercise variant; the tested `04-api-gateway/production/cost_guard.py` uses daily in-memory budgets.

A focused runtime check with a `$0.001` per-user budget recorded `$0.0012` of usage and then raised HTTP 402. A `$0.0001` global budget raised HTTP 503 after `$0.00012` of usage; simulating a new UTC day reset global spend to `$0`.

## Part 5: Scaling & Reliability

### Exercise 5.1: Health and readiness

Liveness (`GET /health`) indicates whether the process is running; a failed liveness probe can trigger a restart. Readiness (`GET /ready`) indicates whether the app should receive traffic; a failed readiness probe should remove it from routing without necessarily restarting it.

The Develop app reports process uptime and an optional memory check on `/health`; `/ready` returns 503 while startup/shutdown has `_is_ready == False`. In the Production app, `/ready` also pings Redis when Redis mode is active. The local Develop checks returned HTTP 200 for both endpoints.

### Exercise 5.2: Graceful shutdown

With one request in flight (the mock takes about 3 seconds), I triggered Uvicorn's shutdown path after 0.5 seconds. The request completed with HTTP 200, Uvicorn finished shutdown, and `_in_flight_requests` returned to 0. This test triggered `server.should_exit`; it verified request draining but did not send an OS SIGTERM or Docker stop.

### Exercise 5.3: Stateless design

The Production app stores session history under `session:<session_id>` in Redis with a 3600-second TTL. This lets any agent instance read shared conversation state; a Python dictionary is local to one process and would not work across replicas. The app falls back to in-memory storage if Redis is unavailable, so verify `storage: "redis"` before treating an instance as stateless.

### Exercises 5.4–5.5: Scaled stack test

The requested Compose build did not complete in this environment. The first attempt failed while starting BuildKit with a Docker Engine EOF. A retry failed during `apt-get install` with `Read-only file system`, after which the Engine became unavailable (`dockerDesktopLinuxEngine` pipe missing). I removed the builder's unused `gcc`/`libpq-dev` install (the image requirements are FastAPI, Uvicorn, and Redis) and pinned both stages to `python:3.11-slim-bookworm`, but the stack could not be rebuilt or verified after that change.

Running `python test_stateless.py` without the stack returned `WinError 10061` because nothing was listening on port 8080. No multi-instance or Redis-preservation result is claimed yet. With Docker Engine available, rerun from the repository root:

```text
docker compose -p k5-day14-scaling -f 05-scaling-reliability/production/docker-compose.yml up -d --build --scale agent=3
cd 05-scaling-reliability/production
python test_stateless.py
docker compose -p k5-day14-scaling -f docker-compose.yml down
```

The Compose file requires `05-scaling-reliability/production/.env.local`; the empty local file used here is ignored by Git and contains no secrets.

## Part 6: Final Project

Implemented the Part 6 agent in `06-lab-complete/` with environment-based configuration, API-key authentication, Redis-backed sliding-window rate limiting and daily cost tracking, JSON request logs, separate liveness/readiness endpoints, FastAPI lifespan cleanup, a non-root multi-stage Docker image, Compose services, and Railway configuration.

`/health` always reports process liveness without contacting Redis; `/ready` pings Redis and returns 503 when it is unavailable. Rate limiting caps request volume and persists across agent restarts in Redis; the cost guard separately tracks estimated daily USD spend and returns 402 at the configured budget. Both are needed because high request volume and high spend are distinct risks.

The full `python check_production_ready.py` run built the image successfully at **245 MB**. It passed all 40 checks that could run, including Redis persistence across an agent restart, authentication, 429/402 responses, JSON logs, `/health` while Redis is down, and Docker stop (exit code 0 in 1.0 second). The checker reports **11/12**, not 12/12: its in-flight OS `SIGTERM` test is skipped on Windows. The available WSL distribution is only `docker-desktop`, not a general Linux development distribution, so that one checker test could not be run here.

**📋 Checklist Deliverable** (copied from the full checker output):

```text
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ⚠️  Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 11/12 tiêu chí đạt · 40/40 checks passed
```
