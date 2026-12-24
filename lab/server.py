"""A stand-in for our server (https://localhost:8443) and for Google (https://127.0.0.1:9443).
Same cookies as the real sign-in: __Host-, Secure, HttpOnly, SameSite=Lax."""
import http.server, json, os, re, ssl, sys, threading, time, urllib.parse as u
ROOT = os.path.abspath("clients/dist/dashboard")
LOG = open("out/server.log", "a", buffering=1)
TYPES = {".html": "text/html", ".js": "text/javascript", ".png": "image/png", ".webmanifest": "application/manifest+json", ".json": "application/json", ".css": "text/css"}
PROBE = """
(function(){
 var s=navigator.standalone===true;
 var ls=null;try{ls=localStorage.getItem('lab');if(!s&&!ls)localStorage.setItem('lab','from-safari')}catch(e){}
 if(!s&&document.cookie.indexOf('lab_js=')<0)document.cookie='lab_js=from-safari; path=/app/; max-age=86400; Secure; SameSite=Strict';
 fetch('/probe',{method:'POST',body:JSON.stringify({page:location.pathname+location.search+location.hash,standalone:s,localStorage:ls,jsCookie:document.cookie,w:innerWidth,h:innerHeight,
  hist:history.length})});
 addEventListener('DOMContentLoaded',function(){var d=document.createElement('div');
 d.style.cssText='position:fixed;left:0;right:0;top:45%;z-index:99999;background:#fff;color:#000;font:20px system-ui;padding:8px';
 d.innerHTML='<p>LAB '+(s?'APP':'SAFARI')+'</p><p><a id="labsign" href="/auth/google/start?next=/app/league/">LAB SIGN IN</a></p><p><a href="/lab/forget">LAB FORGET</a></p><p><a href="/app/board/">LAB BOARD</a></p>';
 document.body.append(d)});
})();
"""
def cookies(h):
    return dict(p.strip().split("=", 1) for p in (h.headers.get("Cookie") or "").split(";") if "=" in p)
def note(**k):
    k["t"] = round(time.time(), 1); LOG.write(json.dumps(k) + "\n")
def setc(name, value, age):
    return f"{name}={value}; Max-Age={age}; Path=/; Secure; HttpOnly; SameSite=Lax"
class App(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def send(self, code, body=b"", kind="text/html", extra=()):
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/probe": note(probe=json.loads(body), serverSaw=sorted(cookies(self)))
        self.send(204)
    def do_GET(self):
        p = u.urlsplit(self.path); q = dict(u.parse_qsl(p.query)); c = cookies(self)
        if not p.path.startswith("/app/assets"): note(get=self.path[:90], cookies=sorted(c), mode=self.headers.get("Sec-Fetch-Mode"))
        if p.path == "/auth/google/start":
            return self.send(302, extra=[("Location", "https://127.0.0.1:9443/consent?state=abc"), ("Set-Cookie", setc("__Host-otc_signin", "bind", 600))])
        if p.path == "/auth/google/callback":
            ok = c.get("__Host-otc_signin") == "bind"; note(CALLBACK="binding cookie present" if ok else "BINDING COOKIE MISSING")
            if not ok: return self.send(400, b"<h1>Sign-in didn't finish</h1>")
            return self.send(303, extra=[("Location", "/app/league/?signed=1"), ("Set-Cookie", setc("__Host-otc_session", "s" + str(int(time.time())), 15552000))])
        if p.path == "/lab/forget": return self.send(303, extra=[("Location", "/app/league/?forgot=1"), ("Set-Cookie", setc("__Host-otc_session", "", 0))])
        if p.path == "/auth/me": return self.send(200, json.dumps({"signedIn": "__Host-otc_session" in c, "google": True, "email": None}).encode(), "application/json")
        if p.path == "/probe.js": return self.send(200, PROBE.encode(), "text/javascript")
        if p.path.startswith("/app/"):
            f = os.path.normpath(ROOT + p.path[4:]); f = f + "/index.html" if os.path.isdir(f) else f
            if f.startswith(ROOT) and os.path.isfile(f):
                b = open(f, "rb").read(); ext = os.path.splitext(f)[1]
                if ext == ".html": b = b.replace(b"<head>", b'<head><script src="/probe.js"></script>', 1)
                return self.send(200, b, TYPES.get(ext, "application/octet-stream"), [("Cache-Control", "no-cache")])
        self.send(401 if p.path.startswith("/api") else 404, b"{}", "application/json")
class Google(App):
    def do_GET(self):
        p = u.urlsplit(self.path); note(google=self.path[:60], cookies=sorted(cookies(self)))
        if p.path == "/consent": return self.send(200, b'<meta name=viewport content="width=device-width"><h1>STAND-IN GOOGLE</h1><p style="font-size:30px"><a href="/ok">LAB ALLOW</a>', extra=[("Set-Cookie", "gsession=1; Path=/; Secure; Max-Age=9999")])
        if p.path == "/ok": return self.send(302, extra=[("Location", "https://localhost:8443/auth/google/callback?state=abc&code=x")])
        self.send(404)
def run(port, handler):
    s = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain("out/tls/cert.pem", "out/tls/key.pem")
    s.socket = ctx.wrap_socket(s.socket, server_side=True, do_handshake_on_connect=False); s.serve_forever()
threading.Thread(target=run, args=(9443, Google), daemon=True).start()
run(8443, App)
