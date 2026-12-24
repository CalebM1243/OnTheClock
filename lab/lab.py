import base64, json, os, re, subprocess as sp, sys, time, urllib.request, urllib.error
os.makedirs("out/tls", exist_ok=True)
def sh(*a, **k): 
    r = sp.run(a, capture_output=True, text=True, timeout=k.get("t", 300)); 
    if r.returncode: print("!!", a[:5], r.stderr[-400:], flush=True)
    return r.stdout
open("out/tls/c.cnf", "w").write("""[req]
distinguished_name=dn
x509_extensions=v3
prompt=no
[dn]
CN=lab
[v3]
subjectAltName=DNS:localhost,IP:127.0.0.1
basicConstraints=critical,CA:TRUE
extendedKeyUsage=serverAuth
""")
sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "90", "-keyout", "out/tls/key.pem", "-out", "out/tls/cert.pem", "-config", "out/tls/c.cnf")
devs = json.loads(sh("xcrun", "simctl", "list", "devices", "available", "-j"))["devices"]
pick = [(rt, d) for rt, l in sorted(devs.items()) for d in l if re.fullmatch(r"iPhone 1[67]( Pro)?", d["name"])]
rt, dev = next((x for x in pick if os.environ.get("IOS", "none") in x[0]), pick[-1]); U = dev["udid"]; print("DEVICE", rt, dev["name"], flush=True)
sh("xcrun", "simctl", "boot", U); sh("xcrun", "simctl", "bootstatus", U, "-b", t=600)
sh("xcrun", "simctl", "keychain", U, "add-root-cert", "out/tls/cert.pem")
srv = sp.Popen([sys.executable, "lab/server.py"])
app = sp.Popen(["appium", "--log", "out/appium.log", "--log-level", "error:info"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
W = "http://127.0.0.1:4723"
for i in range(120):
    try: urllib.request.urlopen(W + "/status", timeout=5); print("appium up", i * 2, flush=True); break
    except Exception: time.sleep(2)
def call(m, p, b=None, t=600):
    r = urllib.request.Request(W + p, method=m, data=None if b is None else json.dumps(b).encode(), headers={"Content-Type": "application/json"})
    try: return json.load(urllib.request.urlopen(r, timeout=t))["value"]
    except urllib.error.HTTPError as e: 
        v = json.loads(e.read())["value"]; raise RuntimeError(v.get("error", "") + ": " + v.get("message", "")[:200])
S = None
for i in range(3):
    try:
        S = "/session/" + call("POST", "/session", {"capabilities": {"alwaysMatch": {"platformName": "iOS", "appium:automationName": "XCUITest", "appium:udid": U, "appium:bundleId": "com.apple.mobilesafari", "appium:noReset": True, "appium:wdaLaunchTimeout": 600000, "appium:newCommandTimeout": 600}}}, 900)["sessionId"]; break
    except Exception as e: print("session", e, flush=True)
if not S: print(open("out/appium.log").read()[-5000:]); sys.exit(1)
print("SESSION UP", flush=True)
n = 0
def shot(name, src=True):
    global n; n += 1
    sh("xcrun", "simctl", "io", U, "screenshot", f"out/{n:02d}-{name}.png")
    f = f"out/{n:02d}-{name}"
    sh("sips", "-Z", "560", "-s", "format", "jpeg", "-s", "formatOptions", "45", f + ".png", "--out", f + ".jpg")
    try: print("IMG", f"{n:02d}-{name}", base64.b64encode(open(f + ".jpg", "rb").read()).decode(), flush=True)
    except OSError as e: print(e)
    if src:
        try: open(f"out/{n:02d}-{name}.xml", "w").write(call("GET", S + "/source"))
        except Exception as e: print("source", e)
def find(label, wait=6, exact=False):
    end = time.time() + wait
    q = f"label == '{label}'" if exact else f"label CONTAINS[c] '{label}' OR name CONTAINS[c] '{label}'"
    while True:
        try: return list(call("POST", S + "/element", {"using": "-ios predicate string", "value": f"({q}) AND visible == 1"}).values())[0]
        except Exception:
            if time.time() > end: return None
            time.sleep(1)
def tap(label, wait=6, exact=False):
    e = find(label, wait, exact); print("tap", label, "ok" if e else "NOT FOUND", flush=True)
    if not e and label not in ("Continue", "Not Now", "Done"):
        try:
            x = call("GET", S + "/source"); print("   LABELS", sorted(set(re.findall(r'<XCUIElementType(?:Button|Cell|Link|Icon|TextField)[^>]*?label="([^"]+)"', x)))[:70], flush=True)
        except Exception as z: print("   ", z)
    if e:
        try: call("POST", S + f"/element/{e}/click", {})
        except Exception as x: print("  ", x)
    return bool(e)
def mobile(cmd, **a):
    try: return call("POST", S + "/execute/sync", {"script": "mobile: " + cmd, "args": [a]})
    except Exception as e: print(cmd, e, flush=True)
def seen(): return open("out/server.log").read().count('"probe"')
def go(url):
    for k in range(4):
        b = seen(); sh("xcrun", "simctl", "openurl", U, url)
        for i in range(30):
            time.sleep(1)
            if seen() > b: return
        shot(f"no-page-{k}"); tap("Continue", 1) or tap("Open", 1)
def mark(t): print("==", t, flush=True); open("out/server.log", "a").write(json.dumps({"STEP": t}) + "\n")
def rec(fn): 
    try: fn()
    except Exception as e: print("STEP FAILED", repr(e), flush=True)
def signin_safari():
    mark("sign in, in Safari"); go("https://localhost:8443/app/league/")
    for t in ("Continue", "Not Now", "Done"): 
        if find(t, 1, True): tap(t, 1, True)
    shot("safari"); tap("LAB SIGN IN"); time.sleep(3); shot("google-safari"); tap("LAB ALLOW"); time.sleep(4); shot("safari-signed-in")
def add():
    mark("add to home screen")
    if not find("Share", 2, True): tap("More", 3) or tap("MoreMenuButton", 2); time.sleep(1); shot("more-menu")
    tap("Share", 4); time.sleep(2); shot("share-sheet")
    for i in range(5):
        if find("Add to Home Screen", 2): break
        if i == 1: tap("More", 2, True) or tap("View More", 2)
        mobile("swipe", direction="up"); time.sleep(1)
    tap("Add to Home Screen"); time.sleep(3); shot("add-sheet"); tap("Add", 5, True); time.sleep(3); shot("home")
def openapp():
    for k in range(4):
        if find("OnTheClock", 3, True): return tap("OnTheClock", 2, True)
        mobile("swipe", direction="left"); time.sleep(2)
    shot("no-icon"); return False
def app_open():
    mark("first open from the home screen"); mobile("pressButton", name="home"); time.sleep(2)
    openapp()
    for i in range(3): shot(f"launch{i}", False)
    time.sleep(5); shot("app-first-open")
def app_signin():
    mark("forget the session in the app"); tap("LAB FORGET"); time.sleep(4); shot("app-signed-out")
    mark("sign in, in the app"); tap("LAB SIGN IN"); time.sleep(5); shot("google-in-app"); tap("LAB ALLOW"); time.sleep(6); shot("app-after-signin")
def app_reopen():
    mark("close and open again"); sh("xcrun", "simctl", "terminate", U, "com.apple.webapp"); mobile("pressButton", name="home"); time.sleep(2); openapp(); time.sleep(6); shot("app-reopen")
def back():
    mark("board, then swipe back"); tap("LAB BOARD"); time.sleep(4); shot("board")
    w = call("GET", S + "/window/rect"); mobile("dragFromToForDuration", duration=0.1, fromX=1, fromY=w["height"] // 2, toX=w["width"] - 40, toY=w["height"] // 2); time.sleep(3); shot("after-swipe")
def land():
    mark("landscape"); call("POST", S + "/orientation", {"orientation": "LANDSCAPE"}); time.sleep(3); shot("landscape", False); call("POST", S + "/orientation", {"orientation": "PORTRAIT"}); time.sleep(2)
def offline():
    mark("no server"); srv.kill(); time.sleep(1); tap("LAB BOARD", 3); time.sleep(6); shot("offline-link")
    sh("xcrun", "simctl", "terminate", U, "com.apple.webapp"); mobile("pressButton", name="home"); time.sleep(2); openapp(); time.sleep(8); shot("offline-open")
for f in (signin_safari, add, app_open, app_signin, app_reopen, back, land, offline): rec(f)
app.kill(); srv.kill()
import shutil; shutil.rmtree("out/tls")
print(open("out/server.log").read())
