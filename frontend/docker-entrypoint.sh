#!/bin/sh
# Inject the API_URL from the Kubernetes ConfigMap into index.html at runtime.
# This means you never need to rebuild the image when the API URL changes.

API_URL="${API_URL:-http://localhost:5000}"

# Write a small JS config block into the HTML before the closing </head>
sed -i "s|window._API_URL = undefined|window._API_URL = '${API_URL}'|g" \
    /usr/share/nginx/html/index.html

# Replace the default placeholder in the script section
sed -i "s|window._API_URL || 'http://localhost:5000'|window._API_URL || '${API_URL}'|g" \
    /usr/share/nginx/html/index.html

echo "CloudTask frontend starting — API_URL=${API_URL}"

# Start nginx in the foreground
exec nginx -g "daemon off;"
