# CloudTask — Learn By Doing Guide
## Phase 2 (Backend) + Phase 3 (Frontend) — File-by-File Explanation

This guide explains every single file, line by line, in simple English.
After reading each section, close this file and try to type the file yourself from memory.
Then compare. That's the fastest way to learn.

---

# HOW TO PRACTICE

1. Open a new empty folder called `cloudtask-practice`
2. Read one section below
3. Close this guide
4. Type the file yourself (don't copy-paste!)
5. Open the real file and compare
6. Repeat

---

# PHASE 2 — THE BACKEND

The backend is a Python Flask web API. It receives requests from the browser,
reads/writes from PostgreSQL, and uses Redis for caching.

---

## FILE 1: `backend/requirements.txt`

This file tells Python which libraries to install.

```
flask==3.0.3
flask-cors==4.0.1
psycopg2-binary==2.9.9
redis==5.0.4
gunicorn==22.0.0
```

**What each line means:**

| Library | What it does |
|---------|-------------|
| `flask` | The web framework — handles HTTP routes like GET, POST, DELETE |
| `flask-cors` | Allows the browser (different port) to talk to the API — without this you get a CORS error |
| `psycopg2-binary` | Python driver to connect to PostgreSQL database |
| `redis` | Python driver to connect to Redis cache |
| `gunicorn` | Production web server — replaces Flask's built-in dev server in containers |

**Why pin versions (==)?**  
So the same versions always install everywhere — your Mac, Docker container, Kubernetes. Without pinning, a future update could break your app.

---

## FILE 2: `backend/init_db.py`

This is a one-time script to create the database table and seed 10 sample tasks.
You run it once after PostgreSQL starts.

```python
import os
import psycopg2
```
`os` is built-in Python — lets you read environment variables.
`psycopg2` is the PostgreSQL driver we installed above.

```python
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "cloudtask")
DB_USER = os.environ.get("DB_USER", "postgres")
DB_PASS = os.environ.get("DB_PASS", "password123")
```
**KEY CONCEPT:** We NEVER hardcode values. We read them from environment variables.
- In Docker Compose → env vars come from the `environment:` section
- In Kubernetes → env vars come from ConfigMaps and Secrets
- The second argument `("localhost")` is the default if the env var is not set

```python
conn = psycopg2.connect(
    host=DB_HOST, port=DB_PORT,
    dbname=DB_NAME, user=DB_USER, password=DB_PASS,
)
conn.autocommit = True
cur = conn.cursor()
```
Opens a connection to PostgreSQL.
`autocommit = True` means every SQL statement runs immediately — no need to call `.commit()`.
`cur` is the cursor — the object you use to execute SQL.

```python
cur.execute("""
CREATE TABLE IF NOT EXISTS tasks (
    id          SERIAL PRIMARY KEY,
    title       TEXT        NOT NULL,
    description TEXT        DEFAULT '',
    priority    VARCHAR(10) DEFAULT 'medium'
                    CHECK (priority IN ('low', 'medium', 'high')),
    category    VARCHAR(20) DEFAULT 'general',
    done        BOOLEAN     DEFAULT FALSE,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);
""")
```
**What each column stores:**
- `id` — auto-incrementing number (1, 2, 3...) — the primary key
- `title` — the task name — cannot be empty (NOT NULL)
- `description` — optional extra text
- `priority` — must be 'low', 'medium', or 'high' (the CHECK constraint enforces this)
- `category` — devops, backend, frontend, etc.
- `done` — TRUE/FALSE — is the task finished?
- `created_at` / `updated_at` — timestamps — PostgreSQL fills these automatically with NOW()
- `IF NOT EXISTS` — means you can run this script multiple times safely — it won't fail if the table exists

The seed data (10 sample tasks) is just a Python list of tuples fed into INSERT statements.

---

## FILE 3: `backend/app.py`

This is the main backend file — the Flask REST API.
It has 8 routes. Let's understand the structure first, then each section.

### Structure overview:
```
1. Imports
2. Logging setup
3. Flask app creation
4. Config from env vars
5. Redis connection
6. Database helper functions
7. Cache helper functions
8. Routes (GET, POST, PUT, DELETE)
9. Error handlers
10. Main block
```

### SECTION 1 — Imports

```python
import os
import json
import logging
import socket
from datetime import datetime

import psycopg2
import psycopg2.extras
import redis
from flask import Flask, request, jsonify, g
from flask_cors import CORS
```

- `os` — read environment variables
- `json` — convert Python dict ↔ JSON string (for Redis caching)
- `logging` — print structured log messages
- `socket` — get the computer's hostname (used as pod name fallback)
- `datetime` — get current time for `updated_at`
- `psycopg2` — PostgreSQL driver
- `psycopg2.extras` — provides `RealDictCursor` which returns rows as dicts instead of tuples
- `redis` — Redis driver
- `Flask` — the web framework class
- `request` — the incoming HTTP request (body, headers, query params)
- `jsonify` — convert a Python dict to an HTTP JSON response
- `g` — Flask's "request-local storage" — stores data for the duration of one request
- `CORS` — the CORS helper from flask-cors

### SECTION 2 — Logging

```python
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cloudtask")
```
Sets up logging so every message includes a timestamp, level (INFO/ERROR), and name.
You use it like: `logger.info("something happened")`

### SECTION 3 — App + CORS

```python
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})
```
- `Flask(__name__)` — creates the Flask app
- `CORS(...)` — allows any browser (`"*"`) to call any `/api/` route
  - Without this, Chrome blocks requests from `http://localhost:3000` to `http://localhost:5001`

### SECTION 4 — Config

```python
DB_HOST      = os.environ.get("DB_HOST",      "localhost")
DB_PORT      = int(os.environ.get("DB_PORT",  "5432"))
DB_NAME      = os.environ.get("DB_NAME",      "cloudtask")
DB_USER      = os.environ.get("DB_USER",      "postgres")
DB_PASS      = os.environ.get("DB_PASS",      "password123")
REDIS_HOST   = os.environ.get("REDIS_HOST",   "localhost")
REDIS_PORT   = int(os.environ.get("REDIS_PORT", "6379"))
APP_VERSION  = os.environ.get("APP_VERSION",  "1.0.0")
NAMESPACE    = os.environ.get("NAMESPACE",    "default")
POD_NAME     = os.environ.get("POD_NAME",     socket.gethostname())
CLUSTER_NAME = os.environ.get("CLUSTER_NAME", "Minikube")

CACHE_TTL = 30  # seconds
```

**WHY THIS IS THE MOST IMPORTANT PART:**
These variables come from outside the app.
- In Docker Compose: set in `environment:` block
- In Kubernetes: `DB_HOST` and others come from a **ConfigMap**; `DB_PASS` comes from a **Secret**
- `POD_NAME` is special — it comes from the **Downward API** (Kubernetes injects the pod's own name)

This is what makes the app "cloud-native" — it works anywhere without code changes.

### SECTION 5 — Redis Connection

```python
try:
    cache = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0,
                        decode_responses=True, socket_connect_timeout=2)
    cache.ping()
    logger.info("Redis connected at %s:%d", REDIS_HOST, REDIS_PORT)
except Exception as e:
    logger.warning("Redis unavailable (%s) — caching disabled", e)
    cache = None
```
- Tries to connect to Redis at startup
- `cache.ping()` — sends a test command to confirm the connection works
- If it fails, `cache = None` — the app keeps working WITHOUT caching (graceful degradation)
- `decode_responses=True` — returns strings instead of bytes

### SECTION 6 — Database Helpers

```python
def get_db():
    if "db" not in g:
        g.db = psycopg2.connect(
            host=DB_HOST, port=DB_PORT,
            dbname=DB_NAME, user=DB_USER, password=DB_PASS,
            cursor_factory=psycopg2.extras.RealDictCursor,
            connect_timeout=5,
        )
        g.db.autocommit = False
    return g.db
```
**KEY CONCEPT: `g` (Flask's request-local storage)**
- `g` lives for exactly ONE request — it's created fresh for each incoming HTTP request and destroyed when the response is sent
- `if "db" not in g` — only connect to the database once per request (not once per query)
- `RealDictCursor` — makes rows come back as `{"id": 1, "title": "...""}` instead of `(1, "...")`
- `autocommit = False` — changes are NOT saved until you call `db.commit()`

```python
@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()
```
After every request finishes, Flask calls this function automatically.
It closes the database connection so we don't leak connections.

### SECTION 7 — Cache Helpers

```python
def cache_get(key):
    if not cache:
        return None
    try:
        val = cache.get(key)
        return json.loads(val) if val else None
    except Exception:
        return None
```
- Gets a value from Redis by key
- Redis stores strings, so `json.loads()` converts the JSON string back to a Python dict/list
- If Redis is down (`cache = None`), returns None safely

```python
def cache_set(key, value, ttl=CACHE_TTL):
    if not cache:
        return
    try:
        cache.setex(key, ttl, json.dumps(value, default=str))
    except Exception:
        pass
```
- Saves a value to Redis with a TTL (time to live)
- `setex` = SET with EXpiry — automatically deletes the key after `ttl` seconds (30s)
- `json.dumps()` converts the Python dict/list to a JSON string for storage
- `default=str` — handles datetime objects (converts them to strings)

```python
def cache_del(*keys):
    if not cache:
        return
    try:
        cache.delete(*keys)
    except Exception:
        pass
```
Deletes one or more keys from Redis.
Called after POST/PUT/DELETE so the cached list doesn't show stale data.

### SECTION 8 — Routes

#### Route 1: GET /api/health (Liveness Probe)
```python
@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "pod": POD_NAME}), 200
```
- Kubernetes calls this to check: "Is the app alive?"
- Always returns 200 if Flask is running
- If this returns anything other than 2xx, Kubernetes restarts the pod

#### Route 2: GET /api/ready (Readiness Probe)
```python
@app.route("/api/ready")
def ready():
    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute("SELECT 1")
        return jsonify({"status": "ready", "pod": POD_NAME}), 200
    except Exception as e:
        return jsonify({"status": "not_ready", "error": str(e)}), 503
```
- Kubernetes calls this to check: "Is the app ready to receive traffic?"
- This one is stricter — it tests the database connection
- Returns 503 if DB is down → Kubernetes stops sending traffic to this pod
- **Why two probes?** Health = app is alive. Ready = app can actually serve requests.

#### Route 3: GET /api/info
```python
@app.route("/api/info")
def info():
    return jsonify({
        "pod_name":  POD_NAME,
        "namespace": NAMESPACE,
        "cluster":   CLUSTER_NAME,
        "version":   APP_VERSION,
        "redis":     "connected" if redis_ok else "unavailable",
        ...
    })
```
- The frontend footer reads this to show which pod is serving the request
- When you have 2 replicas, refreshing shows different pod names — proves load balancing works!

#### Route 4: GET /api/tasks (with Redis caching)
```python
@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    # Only cache the unfiltered list
    if not priority_filter and not done_filter:
        cached = cache_get("tasks:all")
        if cached is not None:
            return jsonify(cached)    # ← returns instantly from Redis

    # ... fetch from PostgreSQL ...

    if not priority_filter and not done_filter:
        cache_set("tasks:all", tasks)   # ← store in Redis for next time

    return jsonify(tasks)
```
**Cache pattern — Read-Through:**
1. Check Redis first (fast, in-memory)
2. If found → return immediately (never touched the database!)
3. If not found → query PostgreSQL, then save result to Redis
4. Next request → hits Redis, not PostgreSQL
5. After 30 seconds → Redis expires the key → next request refreshes from PostgreSQL

#### Routes 5-7: POST, PUT, DELETE
All follow the same pattern:
1. Read JSON from request body
2. Validate input
3. Run SQL (INSERT / UPDATE / DELETE)
4. `db.commit()` — save the change
5. `cache_del("tasks:all")` — clear the cache so it gets refreshed
6. Return the result as JSON

#### Why `cache_del` after every mutation?
If you add a task but the cache still has the old list, the frontend would show the old list for 30 seconds. By deleting the cache key after every change, we force the next GET to re-fetch from the database.

### SECTION 9 — Error Handlers
```python
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404
```
Instead of Flask's default HTML error pages, we return JSON — which is what APIs should do.

### SECTION 10 — Main Block
```python
if __name__ == "__main__":
    try:
        init_db()
    except Exception as e:
        logger.error("DB init failed: %s — continuing anyway", e)
    app.run(host="0.0.0.0", port=5000, debug=False)
```
- `if __name__ == "__main__"` — only runs when you execute `python app.py` directly
  - In Docker/Kubernetes, gunicorn starts the app instead, so this block is skipped
- `host="0.0.0.0"` — listen on ALL network interfaces (not just localhost)
  - Required so Docker containers can receive traffic from outside

---

## FILE 4: `backend/Dockerfile`

```dockerfile
# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --user --no-cache-dir -r requirements.txt
```
**Two-stage build — Stage 1 (builder):**
- `FROM python:3.11-slim AS builder` — starts from a minimal Python image, named "builder"
- `WORKDIR /app` — all following commands run inside /app
- `COPY requirements.txt .` — copies just requirements.txt first (not all code)
  - **Why?** Docker caches layers. If requirements.txt hasn't changed, it reuses the installed packages. Only if requirements.txt changes does it reinstall — much faster builds!
- `pip install --user` — installs to `/root/.local` instead of system Python

```dockerfile
# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim

RUN useradd -m -u 1001 appuser
WORKDIR /app

COPY --from=builder /root/.local /home/appuser/.local
COPY --chown=appuser:appuser . .

USER appuser
ENV PATH=/home/appuser/.local/bin:$PATH
EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2",
     "--timeout", "30", "--access-logfile", "-", "--error-logfile", "-",
     "app:app"]
```
**Stage 2 (runtime) — starts completely fresh:**
- `FROM python:3.11-slim` — clean base image (no builder tools)
- `useradd -m -u 1001 appuser` — creates a non-root user
  - **Why non-root?** Security best practice — if someone exploits the app, they only get user-level access, not root
- `COPY --from=builder /root/.local /home/appuser/.local` — copies ONLY the installed packages from Stage 1 (not pip itself, not build tools)
- `COPY --chown=appuser:appuser . .` — copies all app code, owned by appuser
- `USER appuser` — from now on, everything runs as the non-root user
- `EXPOSE 5000` — documentation — tells Docker which port the app listens on
- `CMD ["gunicorn", ...]` — the command that runs when the container starts
  - `--workers 2` — 2 worker processes per pod (2 pods × 2 workers = 4 concurrent handlers)
  - `--access-logfile -` and `--error-logfile -` — log to stdout (Kubernetes captures stdout logs)
  - `app:app` — "from the file app.py, use the Flask app called app"

---

# PHASE 3 — THE FRONTEND

The frontend is a single HTML file. It has 3 parts:
1. CSS (styles — how it looks)
2. HTML (structure — what's on the page)
3. JavaScript (logic — how it works)

---

## FILE 5: `frontend/nginx.conf`

```nginx
server {
    listen 80;
    server_name _;

    root  /usr/share/nginx/html;
    index index.html;
```
- `listen 80` — serve HTTP on port 80
- `server_name _` — match any hostname (wildcard)
- `root` — where to find the files (`/usr/share/nginx/html` is Nginx's default directory)

```nginx
    gzip on;
    gzip_types text/plain text/css application/javascript application/json;
    gzip_min_length 1024;
```
Compresses responses before sending to the browser. Smaller files = faster loads.

```nginx
    add_header X-Frame-Options        "SAMEORIGIN"   always;
    add_header X-Content-Type-Options "nosniff"      always;
    add_header Referrer-Policy        "no-referrer"  always;
```
Security headers — tells the browser:
- `X-Frame-Options: SAMEORIGIN` — don't allow this page to be put in an iframe on another site (prevents clickjacking)
- `X-Content-Type-Options: nosniff` — don't guess the content type (prevents MIME-type attacks)

```nginx
    location / {
        try_files $uri $uri/ /index.html;
    }
```
**SPA routing — the most important nginx rule:**
- `try_files $uri $uri/` — first look for the exact file, then a folder
- `/index.html` — if not found, serve index.html instead
- **Why?** A Single-Page App has only ONE html file. If someone refreshes at `/tasks/5`, nginx would look for a file called `tasks/5` — which doesn't exist. This rule serves `index.html` instead and lets JavaScript handle the routing.

```nginx
    location /nginx-health {
        access_log off;
        return 200 "healthy\n";
        add_header Content-Type text/plain;
    }
```
A health endpoint for Kubernetes liveness probes.
`access_log off` — don't log health check requests (they'd spam the logs).

```nginx
    location ~* \.(css|js|png|jpg|svg|ico|woff2?)$ {
        expires 7d;
        add_header Cache-Control "public, immutable";
    }
```
Static assets are cached in the browser for 7 days. `immutable` = browser never re-requests even on reload.

---

## FILE 6: `frontend/Dockerfile`

```dockerfile
FROM nginx:1.25-alpine

COPY index.html /usr/share/nginx/html/index.html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

EXPOSE 80
ENTRYPOINT ["/docker-entrypoint.sh"]
```
- `FROM nginx:1.25-alpine` — Alpine Linux is tiny (~5MB). Nginx is the web server.
- `COPY index.html ...` — copies the HTML file to the directory Nginx serves from
- `COPY nginx.conf ...` — replaces Nginx's default config with ours
- `docker-entrypoint.sh` — runs when the container starts (before Nginx starts)

**Note:** The entrypoint script was originally used to inject `API_URL` from an env var into the HTML. We later replaced that approach with JavaScript detection (`window.location.hostname`). But the Dockerfile still references it because the :03 image was built this way.

---

## FILE 7: `frontend/index.html` — JavaScript Section

The HTML and CSS are mostly standard. The JavaScript is where all the logic lives.

### API URL Detection — THE MOST IMPORTANT PART
```javascript
const isKubernetes = window.location.hostname !== 'localhost';
const API = isKubernetes
  ? window.location.origin + '/api'
  : 'http://localhost:5001/api';
```
**Why this matters:**
- In Docker Compose: frontend runs at `http://localhost:3000`, backend at `http://localhost:5001`
  - `isKubernetes = false` → API = `http://localhost:5001/api`
- In Kubernetes: frontend runs at `http://cloudtask.local`, backend is at same host via Ingress
  - `isKubernetes = true` → API = `http://cloudtask.local/api`
  - The Ingress routes `/api` to the backend service, `/` to the frontend service

### State Variables
```javascript
let allTasks  = [];   // all tasks from the API
let filter    = 'all'; // current sidebar filter
let editingId = null;  // null = new task, number = editing existing task
```

### Boot Function
```javascript
async function boot() {
    document.getElementById('apiUrl').textContent = API;
    await Promise.all([fetchTasks(), fetchInfo()]);
}
```
- Runs on page load
- `Promise.all([...])` — fetches tasks AND pod info simultaneously (parallel, not sequential)
- Faster than doing them one after the other

### fetchTasks
```javascript
async function fetchTasks() {
    try {
        const res  = await fetch(`${API}/tasks`);
        const data = await res.json();
        allTasks   = data;
        renderTasks();
        updateStats();
        updateCounts();
    } catch (e) {
        // Show error message if API is unreachable
    }
}
```
- `fetch(url)` — browser's built-in HTTP client
- `await res.json()` — parses the JSON response body
- Stores all tasks in `allTasks` (in-memory state)
- Then updates the DOM (no page reload needed)

### renderTasks — How filtering works
```javascript
function renderTasks() {
    let tasks = allTasks;                           // start with all tasks

    if (filter === 'active') tasks = tasks.filter(t => !t.done);
    if (filter === 'high')   tasks = tasks.filter(t => t.priority === 'high');

    const search = document.getElementById('searchInput').value.toLowerCase();
    if (search) tasks = tasks.filter(t =>
        t.title.toLowerCase().includes(search) || ...
    );

    // Build HTML string and inject it
    list.innerHTML = tasks.map(t => `<div class="task-card">...</div>`).join('');
}
```
**KEY PATTERN: Client-side filtering**
All tasks are loaded once into `allTasks`. Filtering doesn't make new API calls — it just filters the in-memory array and re-renders the HTML. This makes filtering feel instant.

### toggleTask (mark complete/incomplete)
```javascript
async function toggleTask(id) {
    const task = allTasks.find(t => t.id === id);
    const res  = await fetch(`${API}/tasks/${id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ done: !task.done })   // flip the current value
    });
    const upd = await res.json();
    const idx = allTasks.findIndex(t => t.id === id);
    allTasks[idx] = upd;    // replace in-memory copy with server's response
    renderTasks();
}
```
- Sends a PUT request with just `{ done: true/false }`
- The backend merges this with the existing task data (partial update)
- Updates the in-memory array with the server's response (important — server may have modified fields)
- Re-renders the task list

### saveTask — handles both Create and Edit
```javascript
async function saveTask() {
    const payload = { title, description, priority, category };

    if (editingId) {
        // PUT to update existing task
        await fetch(`${API}/tasks/${editingId}`, {
            method: 'PUT', body: JSON.stringify(payload)
        });
    } else {
        // POST to create new task
        const newT = await fetch(`${API}/tasks`, {
            method: 'POST', body: JSON.stringify(payload)
        });
        allTasks.unshift(newT);  // add to front of list
    }
}
```
`editingId = null` means "new task" → use POST.
`editingId = 5` means "editing task 5" → use PUT.

### showToast
```javascript
function showToast(msg, type = 'info') {
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    document.getElementById('toasts').appendChild(el);
    setTimeout(() => el.remove(), 3000);  // disappears after 3 seconds
}
```
Creates a floating notification. Automatically removes itself after 3 seconds.

### escHtml — Security
```javascript
function escHtml(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
```
**CRITICAL SECURITY FUNCTION**
If a task title contained `<script>alert('hacked')</script>`, displaying it raw would execute JavaScript.
`escHtml` converts `<` to `&lt;` so it displays as text, not code. This is called XSS (Cross-Site Scripting) prevention.

---

# THE BIG PICTURE — How all files connect

```
BROWSER
  │
  │  opens http://cloudtask.local
  ▼
INGRESS (nginx-ingress Kubernetes)
  │
  ├─ path: /       ──► frontend-service (port 80) ──► frontend Pod (nginx)
  │                                                        └─ serves index.html
  │
  └─ path: /api    ──► backend-service  (port 80) ──► backend Pod (gunicorn)
                                                          ├─ reads config from ConfigMap
                                                          ├─ reads DB pass from Secret
                                                          ├─ connects to postgres-service
                                                          └─ connects to redis-service
```

**The flow of a task creation:**
1. User fills form in browser → clicks Save
2. Browser sends `POST /api/tasks` with JSON body to `cloudtask.local`
3. Ingress sees `/api` → routes to backend-service
4. Load balancer picks one of the 2 backend pods
5. Flask receives the request
6. `create_task()` runs: validates input, INSERTs into PostgreSQL, commits, deletes Redis cache
7. Returns `201 Created` with the new task as JSON
8. Browser adds task to `allTasks` array and re-renders the list
9. Toast notification appears: "✅ Task created!"

---

# PRACTICE TASKS

After reading this guide, try these:

**Level 1 — Read and Type:**
- Type `requirements.txt` from memory (easiest — just 5 lines)
- Type `init_db.py` without looking

**Level 2 — Understand:**
- Why does `get_tasks()` check the cache before querying PostgreSQL?
- What happens if Redis is down? (hint: look at `cache = None`)
- What is `g` in Flask and why do we store the DB connection there?

**Level 3 — Modify:**
- Add a new field called `due_date` to the tasks table
- Add a new route `GET /api/tasks/stats` that returns counts by category
- Add a new filter in the sidebar for "Database" category

**Level 4 — Rebuild from scratch:**
- Create a new folder `cloudtask-v2`
- Write every file from scratch without looking
- Run it with `docker compose up`
- If it works, you've mastered it!

---

*Files for reference: `/Volumes/traininig/New_App_Training_Jun_2026/cloudtask/`*
