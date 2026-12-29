# syntax=docker/dockerfile:1.7
ARG PREVIOUS
ARG CURRENT
FROM ${PREVIOUS} AS previous
FROM ${CURRENT}
# Keep the last build's code-split chunks available to open browser tabs.
# Record just the new assets, to avoid accumulating every historical release.
RUN --mount=type=bind,from=previous,source=/usr/share/nginx,target=/previous,ro \
    set -eu; cd /usr/share/nginx/html/assets; \
    ls -1 > /usr/share/nginx/arena-assets.txt; \
    if test -f /previous/arena-assets.txt; then cat /previous/arena-assets.txt; else ls -1 /previous/html/assets; fi | \
    while IFS= read -r name; do \
        echo "$name" | grep -Eq '^[^.][^/]*[-.][a-zA-Z0-9_-]{8}\.[a-z0-9]+$'; \
        old="/previous/html/assets/$name"; test -f "$old"; test ! -L "$old"; \
        if test -f "$name"; then cmp -s "$old" "$name"; else cp "$old" "$name"; chmod 644 "$name"; fi; \
    done
