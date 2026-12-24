"""Print nginx's config for a zipper in a container, from the environment.

Up to two listeners, each only if its scoop is on. 8899 (dashboard) is the operator's: the dashboard and every terminal under
/t/<port>/. It is behind basic auth, because in a container it is reachable from
the other zippers on the Docker network and from everyone on the tailnet, and the
terminal is a shell. Without ZIPPER_TERM_CRED it listens on loopback only and
says so. The extension's endpoints stay open, because a browser extension cannot
answer an auth prompt: the readings it posts, the Canvas panel's worklist and
cross-off, and /ext/ (the signed add-on and its update manifest).

8898 (peers) is for other zippers: POST /api/msg, and nothing else is proxied. It sets
X-Real-IP, which is how a message proves its sender; 8899 refuses /api/msg so that
header can only ever be nginx's.
"""
import os, subprocess, sys

sys.path.insert(0, '/zipper/code')
from zipper import scoops
DASHBOARD = scoops.is_enabled('dashboard')
PEERS = scoops.is_enabled('peers')
web = os.environ.get('ZIPPER_PORT') or '8800'
cred = os.environ.get('ZIPPER_TERM_CRED', '')
if not cred:
    try:
        from zipper.core import _env_file
        cred = _env_file().get('ZIPPER_TERM_CRED', '')
    except Exception:
        pass

listen = '8899'
auth = ''
ttyd_auth = ''

# `scoops.dashboard.public_url` (https://host:8443): where a plain-HTTP visit is sent.
# tailscale serve forwards its HTTPS here as plain HTTP with X-Forwarded-Proto: https,
# and the container's port is also reachable on the tailnet directly, unencrypted. A
# request with neither that header nor a loopback source came in that second way.
# Loopback is the box itself: tests/shot.py, sandboxes, health checks.
from zipper import settings
public = (settings.get('scoops.dashboard.public_url') or '').rstrip('/')
plain = ''
if public.startswith('https://'):
    plain = '''
    if ($zipper_plain) { return 302 %s$request_uri; }''' % public
if ':' in cred:
    user, pw = cred.split(':', 1)
    h = subprocess.run(['openssl', 'passwd', '-apr1', pw], capture_output=True,
                       text=True, check=True).stdout.strip()
    with open('/etc/nginx/zipper.htpasswd', 'w') as fh:
        fh.write('%s:%s\n' % (user, h))
    # Either a session cookie from /login (zipper/web/login.py) or basic credentials.
    # A browser without either is redirected to the form rather than challenged:
    # the basic-auth dialog is invisible to password managers.
    # ttyd asks for the same credential itself. A browser signed in by cookie has
    # no basic credentials to answer with, so nginx -- which has already let the
    # request through -- answers for it.
    import base64
    ttyd_auth = ('proxy_set_header Authorization "Basic %s";'
                 % base64.b64encode(cred.encode('utf-8')).decode('ascii'))
    auth = ('satisfy any; '
            'auth_basic "zipper"; auth_basic_user_file /etc/nginx/zipper.htpasswd; '
            'auth_request /_zipper_auth; error_page 401 = @zipper_login;')
else:
    listen = '127.0.0.1:8899'
    print('zipper: ZIPPER_TERM_CRED is unset -- the dashboard is loopback-only',
          file=sys.stderr)

DASH = '''
map $http_upgrade $zipper_upgrade { default upgrade; '' close; }
map "$http_x_forwarded_proto $remote_addr" $zipper_plain {
    default 1;
    "~^https "        0;
    "~ 127\\.0\\.0\\.1$" 0;
}
server {
    listen %(listen)s;
    # Redirects stay relative. nginx would otherwise write its own scheme and port
    # into them (http://host:8899/login), and the browser came in through
    # tailscale serve's https on another port, where 8899 doesn't answer.
    absolute_redirect off;%(plain)s
    %(auth)s
    location ~ ^/t/(88[0-9][0-9])(/.*)?$ {
        proxy_pass http://127.0.0.1:$1$request_uri;
        %(ttyd_auth)s
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $zipper_upgrade;
        proxy_set_header Host $host;
        proxy_buffering off;
        proxy_read_timeout 1d;
    }
    location ~ ^/s/(886[0-9])/([A-Za-z0-9_-]+)$ {
        proxy_pass http://127.0.0.1:$1/$2;
    }
    location = /api/msg { return 404; }   # peers only, on 8898, where X-Real-IP is nginx's
    location = /_zipper_auth {
        internal;
        # The check runs as a subrequest of the real one and is held to this
        # location's body limit, though the body is never sent: without it every
        # upload over 1m (desk screenshots) fails here with a 500.
        client_max_body_size 64m;
        proxy_pass http://127.0.0.1:%(web)s/auth/check;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
    }
    location @zipper_login {
        return 302 /login?next=$request_uri;
    }
    location ~ ^/(login|logout)$ {
        auth_basic off;
        auth_request off;
        proxy_set_header X-Real-IP "";
        proxy_pass http://127.0.0.1:%(web)s;
    }
    location ~ ^/(api/canvasfiles$|api/sitetime$) {
        # The extension's pushes; a course file can be tens of megabytes.
        client_max_body_size 52m;
        auth_basic off;
        auth_request off;
        proxy_set_header X-Real-IP "";
        proxy_pass http://127.0.0.1:%(web)s;
    }
    location = /api/desk/upload {
        # A pasted screenshot is several megabytes; nginx's default is 1m, and
        # the desk caps uploads at 20m itself (desk.UPLOAD_MAX).
        client_max_body_size 21m;
        proxy_pass http://127.0.0.1:%(web)s;
    }
    location ~ ^/(api/inputs/|api/canvas|api/hours|api/worklist$|api/done$|ext/|bookmarklet) {
        auth_basic off;
        auth_request off;
        proxy_set_header X-Real-IP "";   # only 8898 may say who sent a message
        proxy_pass http://127.0.0.1:%(web)s;
    }
    location / {
        proxy_pass http://127.0.0.1:%(web)s;
        proxy_http_version 1.1;
        proxy_set_header Connection '';
        proxy_buffering off;
        proxy_read_timeout 1h;
    }
}
''' % {'listen': listen, 'auth': auth, 'web': web, 'plain': plain, 'ttyd_auth': ttyd_auth}
PEER = '''
server {
    listen 8898;
    location = /api/msg {
        client_max_body_size 64m;
        proxy_set_header X-Real-IP $remote_addr;   # the sender check (scoops/peers)
        proxy_pass http://127.0.0.1:%(web)s;
    }
    location / { return 404; }
}
''' % {'web': web}
# Only what is switched on listens. With neither scoop, the supervisor does not
# start nginx at all and this file is never read.
print((DASH if DASHBOARD else '') + (PEER if PEERS else ''))
