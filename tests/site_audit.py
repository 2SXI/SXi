"""Static + browser audit of the public site: links, anchors, canonical domain, meta, sitemap, new pages."""
import os, re, sys, glob, html as H
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from e2e_support import serve

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DOMAIN = "https://sxidigital.co.zw"
fails = 0
def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok: fails += 1

pages = sorted(glob.glob(os.path.join(ROOT, "*.html")))
PUBLIC = [p for p in pages if os.path.basename(p) not in ("login.html", "reset-password.html")]
ids = {p: set(re.findall(r'\bid="([^"]+)"', open(p, encoding="utf-8").read())) for p in pages}

bad_links, bad_anchors, dead = [], [], []
for p in pages:
    s = open(p, encoding="utf-8").read()
    for m in re.finditer(r'<[^>]*?\b(?:href|src)="([^"]*)"[^>]*>', s):
        u = H.unescape(m.group(1))
        if u == "#":
            if not re.search(r'\bid="', m.group(0)): dead.append((os.path.basename(p), u))   # links wired up by script carry an id
            continue
        if re.match(r'(https?:|mailto:|tel:|data:|javascript:)', u) or u.startswith("//"): continue
        path, _, frag = u.partition("#"); path = path.split("?")[0]
        target = p if path == "" else os.path.normpath(os.path.join(os.path.dirname(p), path))
        if path.startswith("/"): target = os.path.join(ROOT, path.lstrip("/"))
        if os.path.isdir(target): target = os.path.join(target, "index.html")
        if not os.path.exists(target): bad_links.append((os.path.basename(p), u)); continue
        if frag and target.endswith(".html") and frag not in ids.get(target, set(open(target, encoding="utf-8").read() and re.findall(r'\bid="([^"]+)"', open(target, encoding="utf-8").read()))) and frag != "top":
            bad_anchors.append((os.path.basename(p), u))
check("every internal link and asset exists", not bad_links, bad_links)
check("every #anchor points at a real id", not bad_anchors, bad_anchors)
check('no dead href="#" links', not dead, dead)

# canonical / og domain
wrong = []
for p in PUBLIC:
    s = open(p, encoding="utf-8").read()
    if "404.html" in p or p.endswith("order.html"): pass
    for m in re.finditer(r'(?:canonical" href|og:url" content|og:image" content|twitter:image" content)="([^"]+)"', s):
        if not m.group(1).startswith(DOMAIN + "/"): wrong.append((os.path.basename(p), m.group(1)))
check(f"canonical and social URLs all use {DOMAIN}", not wrong, wrong)
check("no page still references the old .com domain in URLs", not [p for p in pages if re.search(r'https://sxidigital\.com', open(p, encoding="utf-8").read())])

# meta basics
for p in PUBLIC:
    s = open(p, encoding="utf-8").read(); n = os.path.basename(p)
    check(f"{n}: title, description, one h1, viewport", s.count("<title>") == 1 and 'name="description"' in s and len(re.findall(r"<h1", s)) == 1 and 'name="viewport"' in s)
for n in ("login.html", "reset-password.html"):
    check(f"{n} is noindex", 'content="noindex' in open(os.path.join(ROOT, n), encoding="utf-8").read())
check("order and 404 pages are noindex", all('content="noindex' in open(os.path.join(ROOT, n), encoding="utf-8").read() for n in ("order.html", "404.html")))

# sitemap + robots
sm = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
locs = re.findall(r"<loc>([^<]+)</loc>", sm)
missing = [l for l in locs if not os.path.exists(os.path.join(ROOT, (urlparse(l).path.lstrip("/") or "index.html")))]
check("sitemap lists real pages only", locs and not missing, missing)
check("sitemap excludes private, redirected and noindex pages", not any(x in sm for x in ("login", "admin", "dashboard", "order.html", "404", "testimonials")))
rb = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read()
check("robots.txt blocks the portal and points to the sitemap", "Disallow: /admin/" in rb and "Disallow: /dashboard/" in rb and f"Sitemap: {DOMAIN}/sitemap.xml" in rb)

# footer
for p in PUBLIC:
    s = open(p, encoding="utf-8").read()
    if os.path.basename(p) == "404.html": continue
    check(f"{os.path.basename(p)}: footer links to Privacy and Terms", 'href="privacy.html"' in s and 'href="terms.html"' in s)

srv = serve(8098); BASE = "http://127.0.0.1:8098"
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for label, vp in (("desktop", dict(width=1280, height=900)), ("phone", dict(width=390, height=800))):
        ctx = b.new_context(viewport=vp)
        ctx.route(re.compile(r"https://fonts\..*"), lambda r: r.fulfill(status=200, body=""))
        for n in ("privacy.html", "terms.html", "404.html", "index.html", "services.html"):
            page = ctx.new_page(); errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(f"{BASE}/{n}"); page.wait_for_selector("footer")
            check(f"[{label}] {n} renders without errors", not errs, errs)
            check(f"[{label}] {n} has no sideways scroll", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
            if n in ("privacy.html", "terms.html"):
                check(f"[{label}] {n} has a heading and several sections", page.locator("h1").count() == 1 and page.locator(".legal h2").count() >= 6)
            if n == "404.html":
                check(f"[{label}] 404 offers ways back", page.locator(".notfound a").count() == 3)
            page.close()
        page = ctx.new_page(); page.goto(f"{BASE}/index.html"); page.wait_for_selector("footer")
        check(f"[{label}] footer legal links work", page.locator("footer .footer-legal a").count() == 2)
        page.click("footer .footer-legal a[href='privacy.html']"); page.wait_for_url(re.compile("privacy.html"))
        check(f"[{label}] Privacy link opens the policy", "Privacy Policy" in page.inner_text("h1"))
        ctx.close()
    b.close()
print(f"\n{'FAILED' if fails else 'ok'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
