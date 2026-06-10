"""
init_db.py
Run this once after PostgreSQL is up to create the schema and seed sample tasks.
Usage: python init_db.py
"""
import os
import psycopg2

DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "cloudtask")
DB_USER = os.environ.get("DB_USER", "postgres")
DB_PASS = os.environ.get("DB_PASS", "password123")

conn = psycopg2.connect(
    host=DB_HOST, port=DB_PORT,
    dbname=DB_NAME, user=DB_USER, password=DB_PASS,
)
conn.autocommit = True
cur = conn.cursor()

# Create table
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
CREATE INDEX IF NOT EXISTS idx_tasks_done     ON tasks (done);
CREATE INDEX IF NOT EXISTS idx_tasks_priority ON tasks (priority);
""")

# Seed sample tasks
samples = [
    ("Set up Minikube cluster",       "Install and start Minikube with 4 CPUs and 4GB RAM",    "high",   "devops",    False),
    ("Write Flask REST API",          "CRUD endpoints for tasks with Redis caching",            "high",   "backend",   True),
    ("Build frontend UI",             "HTML/CSS/JS dashboard with live stats",                   "medium", "frontend",  True),
    ("Configure Kubernetes Ingress",  "Enable nginx-ingress addon and create Ingress resource",  "high",   "devops",    False),
    ("Add HPA auto-scaling",          "Scale backend from 1 to 5 replicas based on CPU usage",  "medium", "devops",    False),
    ("Push images to Docker Hub",     "Tag and push backend:01 and frontend:01",                "medium", "devops",    True),
    ("Create Kubernetes Secrets",     "Store DB password with base64 encoding in a Secret",     "high",   "devops",    False),
    ("Add readiness and liveness probes","httpGet /api/health and /api/ready on port 5000",     "medium", "backend",   False),
    ("Set resource limits",           "requests.cpu=100m, limits.cpu=500m on all containers",   "low",    "devops",    False),
    ("Demo rolling update",           "Change UI colour, build :02, kubectl set image",         "high",   "devops",    False),
]

for title, desc, priority, category, done in samples:
    cur.execute(
        "INSERT INTO tasks (title, description, priority, category, done) VALUES (%s,%s,%s,%s,%s)",
        (title, desc, priority, category, done)
    )

print(f"Database '{DB_NAME}' initialised with {len(samples)} sample tasks.")
cur.close()
conn.close()
