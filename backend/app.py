"""
CloudTask Backend API
Flask REST API for the CloudTask Kubernetes demo project.
Reads all config from environment variables (injected by Kubernetes ConfigMap + Secret).
"""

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

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cloudtask")

# ── App ───────────────────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# ── Config (injected by Kubernetes ConfigMap + Secret) ────────────────────────
DB_HOST      = os.environ.get("DB_HOST",      "localhost")
DB_PORT      = int(os.environ.get("DB_PORT",  "5432"))
DB_NAME      = os.environ.get("DB_NAME",      "cloudtask")
DB_USER      = os.environ.get("DB_USER",      "postgres")
DB_PASS      = os.environ.get("DB_PASS",      "password123")
REDIS_HOST   = os.environ.get("REDIS_HOST",   "localhost")
REDIS_PORT   = int(os.environ.get("REDIS_PORT", "6379"))
APP_VERSION  = os.environ.get("APP_VERSION",  "1.0.0")
NAMESPACE    = os.environ.get("NAMESPACE",    "default")
POD_NAME     = os.environ.get("POD_NAME",     socket.gethostname())  # set via Downward API
CLUSTER_NAME = os.environ.get("CLUSTER_NAME", "Minikube")

CACHE_TTL    = 30  # seconds

# ── Redis Client ──────────────────────────────────────────────────────────────
try:
    cache = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0,
                        decode_responses=True, socket_connect_timeout=2)
    cache.ping()
    logger.info("Redis connected at %s:%d", REDIS_HOST, REDIS_PORT)
except Exception as e:
    logger.warning("Redis unavailable (%s) — caching disabled", e)
    cache = None


# ── DB Helpers ────────────────────────────────────────────────────────────────
def get_db():
    """Return a per-request psycopg2 connection (stored in Flask g)."""
    if "db" not in g:
        g.db = psycopg2.connect(
            host=DB_HOST, port=DB_PORT,
            dbname=DB_NAME, user=DB_USER, password=DB_PASS,
            cursor_factory=psycopg2.extras.RealDictCursor,
            connect_timeout=5,
        )
        g.db.autocommit = False
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tasks table if it doesn't exist (idempotent)."""
    sql = """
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
    CREATE INDEX IF NOT EXISTS idx_tasks_done     ON tasks (done);
    CREATE INDEX IF NOT EXISTS idx_tasks_priority ON tasks (priority);
    """
    conn = psycopg2.connect(
        host=DB_HOST, port=DB_PORT,
        dbname=DB_NAME, user=DB_USER, password=DB_PASS,
        connect_timeout=5,
    )
    with conn:
        with conn.cursor() as cur:
            cur.execute(sql)
    conn.close()
    logger.info("Database initialised")


# ── Cache Helpers ─────────────────────────────────────────────────────────────
def cache_get(key):
    if not cache:
        return None
    try:
        val = cache.get(key)
        return json.loads(val) if val else None
    except Exception:
        return None


def cache_set(key, value, ttl=CACHE_TTL):
    if not cache:
        return
    try:
        cache.setex(key, ttl, json.dumps(value, default=str))
    except Exception:
        pass


def cache_del(*keys):
    if not cache:
        return
    try:
        cache.delete(*keys)
    except Exception:
        pass


# ── Request Logging ───────────────────────────────────────────────────────────
@app.before_request
def log_request():
    logger.info("%s %s — pod=%s", request.method, request.path, POD_NAME)


# ═════════════════════════════════════════════════════════════════════════════
# ROUTES
# ═════════════════════════════════════════════════════════════════════════════

# ── Health & Info ─────────────────────────────────────────────────────────────
@app.route("/api/health")
def health():
    """
    Liveness probe endpoint.
    Returns 200 if the app is alive.
    """
    return jsonify({"status": "ok", "pod": POD_NAME}), 200


@app.route("/api/ready")
def ready():
    """
    Readiness probe endpoint.
    Returns 200 only when DB is reachable (pod is ready to serve traffic).
    """
    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute("SELECT 1")
        return jsonify({"status": "ready", "pod": POD_NAME}), 200
    except Exception as e:
        logger.error("Readiness check failed: %s", e)
        return jsonify({"status": "not_ready", "error": str(e)}), 503


@app.route("/api/info")
def info():
    """
    Returns runtime info about the pod.
    Shown in the UI footer — great for demonstrating K8s load balancing.
    When you scale to multiple replicas, refreshing shows different pod names.
    """
    redis_ok = False
    if cache:
        try:
            cache.ping()
            redis_ok = True
        except Exception:
            pass

    return jsonify({
        "pod_name":   POD_NAME,
        "namespace":  NAMESPACE,
        "cluster":    CLUSTER_NAME,
        "version":    APP_VERSION,
        "redis":      "connected" if redis_ok else "unavailable",
        "db_host":    DB_HOST,
        "timestamp":  datetime.utcnow().isoformat() + "Z",
    })


# ── Tasks CRUD ────────────────────────────────────────────────────────────────
@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    """
    Get all tasks.
    Results are cached in Redis for CACHE_TTL seconds.
    Supports ?priority=high&done=false query filters.
    """
    priority_filter = request.args.get("priority")
    done_filter     = request.args.get("done")

    # Only cache unfiltered full list
    if not priority_filter and not done_filter:
        cached = cache_get("tasks:all")
        if cached is not None:
            logger.info("Cache HIT tasks:all — pod=%s", POD_NAME)
            return jsonify(cached)

    db = get_db()
    with db.cursor() as cur:
        conditions = []
        params     = []
        if priority_filter:
            conditions.append("priority = %s")
            params.append(priority_filter)
        if done_filter is not None:
            conditions.append("done = %s")
            params.append(done_filter.lower() == "true")

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        cur.execute(
            f"SELECT * FROM tasks {where} ORDER BY created_at DESC",
            params
        )
        tasks = [dict(row) for row in cur.fetchall()]

    if not priority_filter and not done_filter:
        cache_set("tasks:all", tasks)

    return jsonify(tasks)


@app.route("/api/tasks/<int:task_id>", methods=["GET"])
def get_task(task_id):
    """Get a single task by ID."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
        task = cur.fetchone()
    if not task:
        return jsonify({"error": "Task not found"}), 404
    return jsonify(dict(task))


@app.route("/api/tasks", methods=["POST"])
def create_task():
    """
    Create a new task.
    Body: { title, description, priority, category }
    """
    data = request.get_json(silent=True) or {}

    title       = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    priority    = data.get("priority", "medium")
    category    = data.get("category", "general")

    if not title:
        return jsonify({"error": "title is required"}), 400
    if priority not in ("low", "medium", "high"):
        return jsonify({"error": "priority must be low, medium, or high"}), 400

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO tasks (title, description, priority, category)
               VALUES (%s, %s, %s, %s)
               RETURNING *""",
            (title, description, priority, category)
        )
        task = dict(cur.fetchone())
    db.commit()

    cache_del("tasks:all")
    logger.info("Task created id=%d title=%r pod=%s", task["id"], title, POD_NAME)
    return jsonify(task), 201


@app.route("/api/tasks/<int:task_id>", methods=["PUT"])
def update_task(task_id):
    """
    Update an existing task.
    Any subset of: { title, description, priority, category, done }
    """
    data = request.get_json(silent=True) or {}

    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "Task not found"}), 404

        fields = {
            "title":       data.get("title",       existing["title"]),
            "description": data.get("description", existing["description"]),
            "priority":    data.get("priority",    existing["priority"]),
            "category":    data.get("category",    existing["category"]),
            "done":        data.get("done",         existing["done"]),
            "updated_at":  datetime.utcnow(),
        }

        cur.execute(
            """UPDATE tasks
               SET title=%s, description=%s, priority=%s,
                   category=%s, done=%s, updated_at=%s
               WHERE id=%s
               RETURNING *""",
            (fields["title"], fields["description"], fields["priority"],
             fields["category"], fields["done"], fields["updated_at"],
             task_id)
        )
        updated = dict(cur.fetchone())

    db.commit()
    cache_del("tasks:all")
    logger.info("Task updated id=%d done=%s pod=%s", task_id, updated["done"], POD_NAME)
    return jsonify(updated)


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    """Delete a task by ID."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute("DELETE FROM tasks WHERE id = %s RETURNING id", (task_id,))
        deleted = cur.fetchone()
        if not deleted:
            return jsonify({"error": "Task not found"}), 404
    db.commit()
    cache_del("tasks:all")
    logger.info("Task deleted id=%d pod=%s", task_id, POD_NAME)
    return jsonify({"deleted": task_id}), 200


@app.route("/api/stats", methods=["GET"])
def get_stats():
    """
    Returns task statistics for the dashboard.
    Cached separately from the task list.
    """
    cached = cache_get("tasks:stats")
    if cached:
        return jsonify(cached)

    db = get_db()
    with db.cursor() as cur:
        cur.execute("""
            SELECT
                COUNT(*)                                    AS total,
                COUNT(*) FILTER (WHERE done = TRUE)        AS completed,
                COUNT(*) FILTER (WHERE done = FALSE)       AS active,
                COUNT(*) FILTER (WHERE priority = 'high'
                                   AND done = FALSE)       AS high_priority
            FROM tasks
        """)
        row   = cur.fetchone()
        stats = dict(row)

    cache_set("tasks:stats", stats, ttl=15)
    return jsonify(stats)


# ── Error Handlers ────────────────────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(500)
def server_error(e):
    logger.error("Internal server error: %s", e)
    return jsonify({"error": "Internal server error"}), 500


# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logger.info("Starting CloudTask API v%s on pod %s", APP_VERSION, POD_NAME)
    try:
        init_db()
    except Exception as e:
        logger.error("DB init failed: %s — continuing anyway", e)
    app.run(host="0.0.0.0", port=5000, debug=False)
