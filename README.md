# ⚡ CloudTask — Kubernetes Full-Stack Demo

A production-grade task management application built to demonstrate real-world Kubernetes skills.
Runs a Python/Flask REST API, PostgreSQL database, Redis cache, and a JavaScript SPA — all inside a Kubernetes cluster.

![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?style=for-the-badge&logo=flask&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?style=for-the-badge&logo=redis&logoColor=white)
![Nginx](https://img.shields.io/badge/Nginx-009639?style=for-the-badge&logo=nginx&logoColor=white)

---

## Architecture

```
BROWSER
  │
  │  http://cloudtask.local
  ▼
INGRESS (nginx-ingress)
  ├── path: /       ──► frontend-service ──► nginx pods (serve index.html)
  └── path: /api    ──► backend-service  ──► Flask pods (REST API)
                                               ├── PostgreSQL (persistent storage)
                                               └── Redis (caching, 30s TTL)
```

---

## Kubernetes Concepts Demonstrated

| Concept | What it does in this project |
|---------|------------------------------|
| **Deployment** | Ensures 2 backend + 2 frontend pods always run |
| **Service** | Stable DNS names (backend-service, postgres-service) |
| **Ingress** | Routes cloudtask.local — /api → backend, / → frontend |
| **ConfigMap** | Injects DB_HOST, REDIS_HOST, APP_VERSION as env vars |
| **Secret** | Stores DB password (base64) — never hardcoded |
| **PersistentVolume + PVC** | PostgreSQL data survives pod restarts |
| **HPA** | Auto-scales backend 2→5 pods when CPU > 50% |
| **RBAC** | Backend ServiceAccount can only read ConfigMaps |
| **ResourceQuota** | Limits total CPU/memory for the namespace |
| **Liveness Probe** | Restarts pod if /api/health fails |
| **Readiness Probe** | Stops traffic if /api/ready returns 503 (DB down) |
| **Rolling Update** | Zero-downtime deploy — tested with UI change |
| **Rollback** | `kubectl rollout undo` — instant revert |

---

## Tech Stack

**Backend**
- Python 3.11, Flask 3.0, Gunicorn
- PostgreSQL 15 (psycopg2)
- Redis 7 (30-second read-through cache)
- Two-stage Docker build, non-root user

**Frontend**
- Single-file SPA (HTML + CSS + JavaScript)
- Dark theme, responsive layout
- Nginx 1.25 Alpine, gzip compression, security headers

**Infrastructure**
- Kubernetes (Minikube for local, works on EKS/GKE/AKS)
- Docker Hub images: `vizzbob/cloudtask-backend` and `vizzbob/cloudtask-frontend`

---

## Project Structure

```
cloudtask/
├── backend/
│   ├── app.py              # Flask REST API — 8 routes + Redis caching
│   ├── init_db.py          # Creates schema + seeds 10 sample tasks
│   ├── requirements.txt    # Pinned Python dependencies
│   └── Dockerfile          # Two-stage build (builder → runtime)
│
├── frontend/
│   ├── index.html          # Full SPA — HTML + CSS + JavaScript
│   ├── nginx.conf          # Gzip, security headers, SPA routing
│   └── Dockerfile          # nginx:1.25-alpine
│
├── k8s/
│   ├── namespace.yaml
│   ├── configmap.yaml
│   ├── secret.yaml
│   ├── rbac.yaml
│   ├── resourcequota.yaml
│   ├── pv.yaml
│   ├── pvc.yaml
│   ├── postgres-deployment.yaml
│   ├── redis-deployment.yaml
│   ├── backend-deployment.yaml
│   ├── frontend-deployment.yaml
│   ├── ingress.yaml
│   └── hpa.yaml
│
└── docker-compose.yml      # Local dev without Kubernetes
```

---

## Quick Start

### Option 1 — Docker Compose (local dev, no Kubernetes needed)

```bash
git clone https://github.com/vizzbob/cloudtask-kubernetes.git
cd cloudtask-kubernetes

docker compose up -d
docker compose exec backend python init_db.py

# App running at:
# Frontend: http://localhost:3000
# Backend:  http://localhost:5001/api/tasks
```

### Option 2 — Kubernetes (Minikube)

**Prerequisites:** Docker Desktop, Minikube, kubectl

```bash
# Start cluster
minikube start --cpus=4 --memory=4096
minikube addons enable ingress
minikube addons enable metrics-server

# Deploy everything
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/

# Seed the database (wait ~30s for pods to start)
kubectl wait --for=condition=ready pod -l app=backend -n cloudtask --timeout=120s
kubectl exec -n cloudtask deploy/backend -- python init_db.py

# Expose via tunnel (keep running in a separate terminal)
sudo minikube tunnel

# Add to /etc/hosts
echo "127.0.0.1 cloudtask.local" | sudo tee -a /etc/hosts

# Open http://cloudtask.local
```

---

## API Endpoints

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/api/health` | Liveness probe — always 200 |
| GET | `/api/ready` | Readiness probe — checks DB |
| GET | `/api/info` | Pod name, namespace, version, Redis status |
| GET | `/api/tasks` | All tasks (Redis cached, 30s TTL) |
| GET | `/api/tasks/:id` | Single task |
| POST | `/api/tasks` | Create task |
| PUT | `/api/tasks/:id` | Update task (partial) |
| DELETE | `/api/tasks/:id` | Delete task |
| GET | `/api/stats` | Count stats (cached, 15s TTL) |

---

## Demo: HPA Auto-Scaling

```bash
# Watch HPA in one terminal
while true; do clear; kubectl get hpa -n cloudtask; sleep 3; done

# Generate load in another terminal
kubectl run load-generator --image=busybox -n cloudtask --restart=Never \
  --overrides='{"spec":{"containers":[{"name":"load","image":"busybox",
  "resources":{"requests":{"cpu":"100m"},"limits":{"cpu":"200m"}},
  "command":["sh","-c","while true; do wget -q -O- http://backend-service/api/tasks; done"]}]}}' 

# Watch replicas go from 2 → 3 → 4 → 5 as CPU rises above 50%
```

## Demo: Zero-Downtime Rolling Update

```bash
# Deploy a new image version
kubectl set image deployment/backend backend=vizzbob/cloudtask-backend:02 -n cloudtask

# Watch pods update one by one (zero downtime)
kubectl rollout status deployment/backend -n cloudtask

# Rollback if needed
kubectl rollout undo deployment/backend -n cloudtask
```

---

## Key Design Decisions

**No hardcoded config** — All values (DB host, passwords, version) come from environment variables. ConfigMaps inject non-sensitive config; Secrets inject passwords. The same Docker image runs in dev and production.

**Redis cache with invalidation** — GET /api/tasks checks Redis first (30s TTL). POST/PUT/DELETE calls `cache_del` immediately so the next read is always fresh.

**Two-stage Docker build** — Stage 1 installs packages (needs build tools). Stage 2 starts fresh and copies only the installed packages. Result: no gcc/pip in production, ~50MB smaller image, smaller attack surface.

**Non-root container** — Backend runs as `appuser` (UID 1001). If someone exploits a vulnerability, they get a restricted user — not root.

**JS environment detection** — Frontend detects Kubernetes vs local by checking `window.location.hostname`. No ConfigMap injection needed.

---

## Author

**Swetha B Singh** — [GitHub](https://github.com/vizzbob)

Built this project to demonstrate production-grade Kubernetes skills including auto-scaling, rolling updates, caching, and security best practices.
