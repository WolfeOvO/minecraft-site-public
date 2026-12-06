# Candidate local static frontend routes.
# Install this only after the candidate root has passed route and browser checks.
# The parent vhost must set:
#   root /www/sites/minecraft-server/current;
# Existing auth_request and download/API includes remain in the parent vhost.

location = /spectrollay { return 301 /spectrollay/; }
location ^~ /spectrollay/ {
    auth_request /__ts/check;
    error_page 401 = @__ts_redirect;
    try_files $uri $uri/ =404;
    add_header Cache-Control "private, no-store, max-age=0" always;
    add_header X-Content-Type-Options "nosniff" always;
}
location = /bbk { return 301 /bbk/; }
location ^~ /bbk/api/ {
    auth_request /__ts/check;
    error_page 401 = @__ts_redirect;
    if ($request_method !~ ^(GET|POST|HEAD)$) { return 405; }
    resolver 1.1.1.1 8.8.8.8 ipv6=off valid=300s;
    set $bbk_upstream api.mcarc.top;
    rewrite ^/bbk/api/(.*)$ /$1 break;
    proxy_pass https://$bbk_upstream;
    proxy_ssl_server_name on;
    proxy_ssl_name api.mcarc.top;
    proxy_set_header Host api.mcarc.top;
    proxy_cache off;
    add_header Cache-Control "private, no-store, max-age=0" always;
}
location ^~ /bbk/ {
    auth_request /__ts/check;
    error_page 401 = @__ts_redirect;
    try_files $uri $uri/ =404;
    add_header Cache-Control "private, no-store, max-age=0" always;
    add_header X-Content-Type-Options "nosniff" always;
}

location = /gamelib/minecraft/spectrollay { return 301 /gamelib/minecraft/spectrollay/; }
location ^~ /gamelib/minecraft/spectrollay/ {
    auth_request /__ts/check;
    error_page 401 = @__ts_redirect;
    rewrite ^/gamelib/minecraft/(spectrollay|bbk)(/.*)?$ /$1$2 break;
    try_files $uri $uri/ =404;
    add_header Cache-Control "private, no-store, max-age=0" always;
}
location = /gamelib/minecraft/bbk { return 301 /gamelib/minecraft/bbk/; }
location ^~ /gamelib/minecraft/bbk/ {
    auth_request /__ts/check;
    error_page 401 = @__ts_redirect;
    try_files /bbk/$1 /bbk/index.html =404;
    add_header Cache-Control "private, no-store, max-age=0" always;
}
