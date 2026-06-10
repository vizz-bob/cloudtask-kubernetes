# ── Build the frontend ────────────────────────────────────────────────────────
FROM nginx:1.25-alpine

# Copy site files
COPY index.html /usr/share/nginx/html/index.html

# Custom nginx config (gzip, security headers, SPA routing)
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Entrypoint: inject API_URL from environment into the HTML at container start
# This replaces the placeholder so the UI calls the correct backend URL in K8s.
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

EXPOSE 80

ENTRYPOINT ["/docker-entrypoint.sh"]
