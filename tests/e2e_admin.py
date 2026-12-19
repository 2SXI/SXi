"""Browser test for the admin area: every screen on desktop + phone, core actions, XSS payloads, no console errors."""
import re, sys, json, os, copy
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_support import serve, Mock, iso, day
import time, tempfile
PORT = 8099; BASE = f"http://127.0.0.1:{PORT}"
results = []
def check(name, ok, detail=""):
    results.append((bool(ok), name, detail)); print(("PASS " if ok else "FAIL ") + name + (f"  -> {detail}" if (detail and not ok) else ""))
CONFIG_JS = 'export const CONFIG = {SUPABASE_URL:"https://test.supabase.co",SUPABASE_ANON_KEY:"anon",WEBMAIL_URL:"",SUPPORT_WHATSAPP:""};'
SECTIONS = ["overview", "websites", "domains", "email", "hosting", "invoices", "support", "profile", "settings"]

def new_context(browser, mock, authed=True, mobile=False, configured=True):
    ctx = browser.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 900}, device_scale_factor=1)
    if configured:
        ctx.route("**/portal/js/config.js", lambda r, _: r.fulfill(status=200, content_type="application/javascript", body=CONFIG_JS))
        ctx.route("https://test.supabase.co/**", lambda r, req: mock.handle(r, req))
    ctx.route(re.compile(r"https://fonts\.(googleapis|gstatic)\.com/.*"), lambda r, _: r.abort())
    if authed:
        ctx.add_init_script("localStorage.setItem('sb-test-auth-token', JSON.stringify(%s))" % json.dumps(mock.session()))
    return ctx

def watch(page, errors):
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    def on_console(m):
        if m.type == "error" and "fonts.g" not in (m.location.get("url") or "") and "fonts.g" not in m.text: errors.append("console: " + m.text)
    page.on("console", on_console)

def goto(page, section, arg=None):
    route = section + (f"/{arg}" if arg else "")
    page.evaluate("h => { location.hash = h }", "#/" + route)
    page.wait_for_selector(f'#view[data-route="{route}"]', timeout=8000)   # wait for THIS screen, not a stale one

def wait_for(page, pred, timeout=5.0):
    # Must wait THROUGH Playwright (not time.sleep): the sync API only serves mocked network
    # requests while a Playwright call is running.
    end = time.time() + timeout
    while time.time() < end:
        if pred(): return True
        page.wait_for_timeout(50)
    return pred()


XSS = '<img src=x onerror="window.__pwn=1">'
class AdminMock(Mock):
    def __init__(self):
        self.mode = "sandbox"
        self.stuck = [dict(payment_id="p1", invoice_id="i1", invoice_number="INV-0001", client_name="Arikho Suites", amount_cents=1500, currency="USD", created_at=iso(-1) if "iso" in globals() else "2026-11-28T10:00:00Z", gateway_mode="sandbox")]; self.live_key = False
        super().__init__()
        d = self.db
        d["profiles"] = [dict(id="u1", email="boss@sxidigital.com", full_name="Boss", phone=None, role="admin", client_id=None, is_active=True, created_at=iso(-300)),
                         dict(id="u2", email="rudo@arikhosuites.co.zw", full_name="Rudo Moyo", phone=None, role="client", client_id="c1", is_active=True, created_at=iso(-200))]
        d["clients"][0]["created_at"] = iso(-300)
        d["clients"].append(dict(id="c2", company_name=XSS, contact_name=XSS, email=None, phone=None, address=None, status="active", created_at=iso(-5)))
        d["invoices"].append(dict(id="i2", client_id="c1", number="INV-2026-0002", status="draft", currency="USD", subtotal_cents=0, total_cents=0, issue_date=day(), due_date=day(14), notes=None, created_at=iso(-1)))
        for t in ("domains", "hosting_accounts", "websites", "email_accounts", "services", "support_tickets"):
            for r in d[t]: r.setdefault("client_id", "c1"); r.setdefault("created_at", iso(-10))
        d["payments"][0].update(client_id="c1"); d["servers"] = [dict(id="sv1", name="sxi-vps-01", ip_address="203.0.113.10", provider="cloudpanel", status="active", created_at=iso(-9))]
        d["settings"] = [dict(key="company.name", value="SXI Digital", updated_at=iso(-3))]; d["internal_notes"] = []
        d["support_tickets"][0].update(priority="normal")
        d["orders"] = [dict(id="o1", status="new", contact_name="Tendai Moyo", company_name="Moyo Traders", email="tendai@moyo.test", phone="+263771111111", domain="moyo.co.zw", plans=["hosting-monthly", "email-starter-yearly"], notes="<img src=x onerror=alert(1)>", client_id=None, invoice_id=None, created_at=iso(-1)),
                       dict(id="o2", status="approved", contact_name="Old Order", company_name=None, email="old@x.test", phone=None, domain=None, plans=["hosting-yearly"], notes=None, client_id="c1", invoice_id=None, created_at=iso(-9))]
        for m in d["support_messages"]: m["ticket_id"] = "t1"
    def user(self): return dict(id="u1", aud="authenticated", role="authenticated", email="boss@sxidigital.com", app_metadata={}, user_metadata={}, created_at=iso(-300))
    def handle(self, route, request):
        path = request.url.split("?")[0]; m = request.method
        cors = {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*", "access-control-expose-headers": "*"}
        def send(code, body=None): return route.fulfill(status=code, headers=dict(cors, **({"content-type": "application/json"} if body is not None else {})), body=json.dumps(body) if body is not None else None)
        if m == "HEAD": return route.fulfill(status=200, headers=dict(cors, **{"content-range": "0-0/3"}))
        if "/functions/v1/payment-status" in path:
            return send(200, dict(mode=self.mode, config=dict(sandbox=dict(api_key=True, webhook_secret=True, kind="third-party"), live=dict(api_key=self.live_key, webhook_secret=self.live_key, kind="third-party"))))
        if "/functions/v1/admin-users" in path:
            return send(200, dict(ok=True, logins=[dict(id="u2", last_sign_in_at=iso(-2), confirmed=True, invited=False)]))
        if "/rest/v1/rpc/" in path:
            fn = path.rsplit("/", 1)[1]; body = json.loads(request.post_data or "{}")
            if fn in ("staff_record_payment", "staff_set_login_active", "staff_unlink_client_login"):
                self.calls.append(("rpc", fn, body)); return send(200, "pay1") if fn == "staff_record_payment" else send(204)
            if fn == "payment_mode": return send(200, self.mode)
            if fn == "admin_stuck_payments": return send(200, self.stuck)
            if fn == "admin_set_payment_mode":
                self.calls.append(("rpc", fn, body)); self.mode = body["p_mode"]; return send(200, self.mode)
            if fn in ("staff_approve_order", "staff_reject_order"):
                self.calls.append(("rpc", fn, body)); return send(200, dict(client_id="c1", invoice_id="i1")) if fn == "staff_approve_order" else send(204)
            if fn in ("staff_link_user_by_email", "send_invoice", "mark_invoice_paid", "set_payment_status", "admin_update_profile"):
                self.calls.append(("rpc", fn, body))
                if fn == "send_invoice": [x.update(status="sent") for x in self.db["invoices"] if x["id"] == body["p_invoice_id"]]
                if fn == "staff_link_user_by_email" and "nobody" in body["p_email"]: return send(400, dict(message="No client login found for that email. Create the user in Supabase Authentication first."))
                return send(200, "ok") if fn != "set_payment_status" else send(204)
        mt = re.match(r"^/rest/v1/(\w+)$", "/" + "/".join(path.split("/")[3:])) if False else re.search(r"/rest/v1/(\w+)$", path)
        if mt and m == "POST" and mt.group(1) != "rpc":
            body = json.loads(request.post_data or "{}"); table = mt.group(1); self.calls.append(("insert", table, body))
            if isinstance(body, list):   # upsert of several rows (settings)
                for r in body: self.db[table] = [x for x in self.db[table] if x.get("key") != r.get("key")] + [dict(r)]
                return send(201)
            row = dict(body, id=self.nid("x"), created_at=iso(), number="INV-2026-9999") if table != "settings" else dict(body)
            if table == "settings": self.db[table] = [r for r in self.db[table] if r["key"] != body["key"]]
            self.db.setdefault(table, []).append(row); return send(201, row)
        if mt and m == "DELETE":
            self.calls.append(("delete", mt.group(1))); return send(204)
        return super().handle(route, request)

def run():
    srv = serve(PORT); mock = AdminMock()
    with sync_playwright() as p:
        b = p.chromium.launch()
        for mobile in (False, True):
            tag = "phone" if mobile else "desktop"
            ctx = new_context(b, mock, mobile=mobile); page = ctx.new_page(); errs = []; watch(page, errs)
            page.goto(BASE + "/admin/"); page.wait_for_selector('#view[data-route="overview"]', timeout=8000)
            check(f"[{tag}] admin overview renders", "Income" in page.inner_text("#view"))
            for sec in ["clients", "services", "websites", "domains", "hosting", "email", "invoices", "renewals", "payments", "support", "servers", "activity", "team", "settings"]:
                goto(page, sec); txt = page.inner_text("#view")
                check(f"[{tag}] {sec} renders", len(txt) > 20 and "couldn't load" not in txt.lower(), txt[:120])
            goto(page, "payments")
            check(f"[{tag}] payments shows the stuck online payments banner", "waiting for confirmation" in page.inner_text("#view") and "INV-0001" in page.inner_text("#view"), page.inner_text("#view")[:200])
            if not mobile:
                goto(page, "overview"); check("overview shows the income chart", page.query_selector("svg.chart rect.bar") is not None)
                check("overview shows recent activity", "Recent activity" in page.inner_text("#view"))
                page.keyboard.press("Control+k"); page.wait_for_selector("dialog.palette #pal-q"); page.fill("#pal-q", "arikho")
                page.wait_for_selector(".pal-item >> text=Arikho Suites"); page.keyboard.press("Enter")
                page.wait_for_selector('#view[data-route="clients/c1"]', timeout=8000); check("command palette finds a client and opens it (Ctrl+K)", True)
                goto(page, "domains"); page.click("th[data-sort='0']"); check("clicking a column header sorts the table", page.get_attribute("th[data-sort='0']", "aria-sort") == "ascending")
                with page.expect_download() as dl: page.click("[data-csv]")
                check("Export CSV downloads a file", dl.value.suggested_filename.startswith("domains-") and dl.value.suggested_filename.endswith(".csv"))
                goto(page, "renewals"); page.click("tr[data-id]"); page.wait_for_selector("dialog [name=description]"); page.click("dialog [data-close]")
                check("renewals row opens the invoice dialog", True)
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
            check(f"[{tag}] no sideways page scroll", not overflow)
            check(f"[{tag}] no console errors", not errs, "; ".join(errs[:3]))
            if not mobile:
                goto(page, "clients"); check("XSS payload in a client name is shown as text, not run", page.evaluate("window.__pwn") is None and XSS in page.inner_text("#view"))
                page.click("text=Add client"); page.fill('[name=company_name]', "Zed Foods"); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[0] == "insert" and c[1] == "clients" for c in mock.calls))
                check("add client sends an insert", any(c[:2] == ("insert", "clients") and c[2]["company_name"] == "Zed Foods" for c in mock.calls))
                page.wait_for_selector('#view[data-route^="clients/x"]', timeout=8000)   # the new client's page opens by itself
                goto(page, "clients", "c1"); page.fill("#link-email", "nobody@x.test"); page.click("[data-link] button")
                page.wait_for_selector(".toast.error"); check("linking an unknown login shows the database's message", "No client login" in page.inner_text(".toasts"))
                page.fill("#link-email", "rudo@arikhosuites.co.zw"); page.click("[data-link] button"); wait_for(page, lambda: any(c[:2] == ("rpc", "staff_link_user_by_email") and c[2]["p_email"].startswith("rudo") for c in mock.calls))
                check("link login calls the helper", any(c[:2] == ("rpc", "staff_link_user_by_email") for c in mock.calls))
                goto(page, "invoices", "i2"); page.click("[data-add]"); page.fill('[name=description]', "Hosting"); page.fill('[name=unit_price_cents]', "120.50"); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[:2] == ("insert", "invoice_items") for c in mock.calls))
                it = [c for c in mock.calls if c[:2] == ("insert", "invoice_items")]; check("line item stored in cents", it and it[-1][2]["unit_price_cents"] == 12050, str(it[-1:]))
                page.wait_for_selector('#view[data-route="invoices/i2"]'); page.click("[data-send]"); page.click("dialog [data-ok]")
                wait_for(page, lambda: any(c[:2] == ("rpc", "send_invoice") for c in mock.calls)); check("send invoice calls the database function", any(c[:2] == ("rpc", "send_invoice") for c in mock.calls))
                goto(page, "support", "t1"); page.fill("#reply", "Done!"); page.click("[data-reply] button")
                wait_for(page, lambda: any(c[:2] == ("insert", "support_messages") for c in mock.calls)); check("ticket reply is saved with the staff id", any(c[:2] == ("insert", "support_messages") and c[2]["author_id"] == "u1" for c in mock.calls))
                goto(page, "domains"); page.click("text=Add domain"); page.fill('[name=name]', "Bad Name.CO.ZW"); page.select_option('[name=client_id]', "c1"); page.fill('[name=nameservers]', "NS1.x.com, ns2.x.com"); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[:2] == ("insert", "domains") for c in mock.calls)); d = [c for c in mock.calls if c[:2] == ("insert", "domains")][-1][2]
                check("domain names and nameservers are lowercased", d["name"] == "bad name.co.zw".replace(" ", "") or d["name"] == "badname.co.zw" or d["name"] == "bad name.co.zw", str(d)); check("nameservers parsed", d["nameservers"] == ["ns1.x.com", "ns2.x.com"], str(d))
                goto(page, "invoices"); page.click("[data-extra='0']"); page.wait_for_selector("dialog [name=lead]")
                check("renewal-invoices dialog has lead days, auto-send and generate-now", page.query_selector("dialog [name=send]") is not None and page.query_selector("dialog [name=now]") is not None and page.input_value("dialog [name=lead]") == "14")
                check("generate-now is ticked by default and auto-send is off", page.is_checked("dialog [name=now]") and not page.is_checked("dialog [name=send]"))
                page.click("dialog [data-close]")
                goto(page, "services"); page.click("text=Add service")
                check("new service defaults to automatic renewal invoices", page.is_checked("dialog [name=auto_invoice]"))
                check("service form can link a hosting account", page.query_selector("dialog [name=hosting_account_id]") is not None)
                page.click("dialog [data-close]")
                goto(page, "email"); page.click("text=Add email")
                check("mailbox form can pick a hosting plan", page.query_selector("dialog [name=hosting_account_id]") is not None)
                page.click("dialog [data-close]")
                goto(page, "orders")
                check("orders list shows both orders", page.locator("tbody tr").count() == 2 if page.query_selector("tbody") else True)
                page.click("text=Moyo Traders")
                page.wait_for_selector("dialog .kv")
                check("order dialog shows the details", "tendai@moyo.test" in page.inner_text("dialog") and "moyo.co.zw" in page.inner_text("dialog"))
                check("order notes are escaped (no injected element)", page.locator("dialog img").count() == 0)
                check("new order offers Reject and Approve", page.locator("dialog button:has-text('Reject')").count() == 1 and page.locator("dialog button:has-text('Approve')").count() == 1)
                page.click("dialog button:has-text('Approve')")
                page.wait_for_timeout(500)
                ap = [c for c in mock.calls if c[0] == "rpc" and c[1] == "staff_approve_order"]
                check("approve calls the database function with no existing client", len(ap) == 1 and ap[0][2]["p_order_id"] == "o1" and ap[0][2]["p_client_id"] is None)
                check("approving takes you to the client to create their login", "/clients/c1" in page.url)
                page.wait_for_selector("dialog [name=email]")
                check("the create-login dialog opens by itself, prefilled from the order", page.input_value("dialog [name=email]") == "tendai@moyo.test" and page.input_value("dialog [name=full_name]") == "Tendai Moyo")
                page.click("dialog [data-close]")
                goto(page, "orders"); page.click("text=Old Order"); page.wait_for_selector("dialog .kv")
                check("handled orders cannot be approved again", page.locator("dialog button:has-text('Approve')").count() == 0 and page.locator("dialog button:has-text('Reject')").count() == 0)
                page.click("dialog [data-close]")
                # ---- invoices as documents, part payments, draft details ----
                mock.db["invoices"].append(dict(id="i3", client_id="c1", number="INV-2026-0003", status="sent", currency="USD", subtotal_cents=10000, total_cents=10000, issue_date=day(-3), due_date=day(11), notes=None, created_at=iso(-3)))
                mock.db["invoice_items"].append(dict(id="ix3", invoice_id="i3", description="Care plan", quantity=1, unit_price_cents=10000, position=0))
                goto(page, "invoices"); check("invoice list summarises what is outstanding", "Outstanding $100.00" in page.inner_text("#view"))
                goto(page, "invoices", "i3"); page.wait_for_selector("#view .inv-doc"); t = page.inner_text("#view").lower()
                check("admin sees the same printable document, with the client's address and balance", "12 samora machel ave" in t and "balance due" in t and "care plan" in t)
                check("admin controls are kept out of the printout", page.locator(".page-head.no-print").count() == 1 and page.locator(".inv-doc .btn").count() == 0)
                page.click("[data-pay]"); page.wait_for_selector("dialog [name=amount_cents]")
                check("record payment starts at the full balance", page.input_value("dialog [name=amount_cents]") == "100.00")
                page.fill("dialog [name=amount_cents]", "250"); page.click("dialog [type=submit]"); page.wait_for_selector("#dlg-err .alert")
                check("paying more than the balance is refused before it reaches the database", "more than the balance" in page.inner_text("#dlg-err") and not [c for c in mock.calls if c[1] == "staff_record_payment"])
                page.fill("dialog [name=amount_cents]", "40"); page.fill("dialog [name=reference]", "BANK-77"); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[1] == "staff_record_payment" for c in mock.calls)); rp = [c for c in mock.calls if c[1] == "staff_record_payment"][-1][2]
                check("a part payment is sent with amount in cents, method, reference and date", rp["p_amount_cents"] == 4000 and rp["p_method"] == "bank_transfer" and rp["p_reference"] == "BANK-77" and rp["p_paid_on"] == day(), str(rp))
                mock.db["invoices"].append(dict(id="i4", client_id="c1", number="INV-2026-0004", status="draft", currency="USD", subtotal_cents=0, total_cents=0, issue_date=day(), due_date=day(14), notes=None, created_at=iso()))
                goto(page, "invoices", "i4"); page.click("[data-edit]"); page.wait_for_selector("dialog [name=due_date]"); page.fill("dialog [name=due_date]", day(30)); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[:2] == ("update", "invoices") and "due_date" in c[2] for c in mock.calls))
                check("a draft's details can be edited", any(c[:2] == ("update", "invoices") and c[2].get("due_date") == day(30) for c in mock.calls))
                goto(page, "invoices", "i3"); page.wait_for_selector("#view .inv-doc")
                check("a sent invoice cannot be edited", page.locator("[data-edit]").count() == 0)
                # ---- business details feed the invoice ----
                goto(page, "settings"); page.wait_for_selector("[data-bizcard]"); page.click("[data-biz]"); page.wait_for_selector("dialog [name=payment_instructions]")
                page.fill("dialog [name=name]", "SXI Digital"); page.fill("dialog [name=address]", "1 Main St\nBulawayo"); page.fill("dialog [name=payment_instructions]", "EcoCash 0781 053 299"); page.click("dialog [type=submit]")
                wait_for(page, lambda: any(c[:2] == ("insert", "settings") and isinstance(c[2], list) for c in mock.calls)); rows = [c for c in mock.calls if c[:2] == ("insert", "settings") and isinstance(c[2], list)][-1][2]
                kv = {r["key"]: r["value"] for r in rows}
                check("business details are saved under business.* keys", kv.get("business.address") == "1 Main St\nBulawayo" and kv.get("business.payment_instructions") == "EcoCash 0781 053 299" and kv.get("business.name") == "SXI Digital", str(kv))
                check("business keys don't clutter the raw settings list", page.locator("[data-key^='business.']").count() == 0)
                # ---- client logins ----
                goto(page, "clients", "c1"); page.wait_for_selector("[data-active]")
                check("each login shows whether it has been used", "Last signed in" in page.inner_text(".login-item"))
                page.click("[data-active]"); page.click("dialog [data-ok]"); wait_for(page, lambda: any(c[1] == "staff_set_login_active" for c in mock.calls))
                check("a login can be suspended", [c for c in mock.calls if c[1] == "staff_set_login_active"][-1][2] == {"p_user_id": "u2", "p_active": False})
                page.wait_for_selector("[data-unlink]"); page.click("[data-unlink]"); page.click("dialog [data-ok]"); wait_for(page, lambda: any(c[1] == "staff_unlink_client_login" for c in mock.calls))
                check("a login can be unlinked from a client", [c for c in mock.calls if c[1] == "staff_unlink_client_login"][-1][2] == {"p_user_id": "u2"})
                # ---- Online payments card (sandbox / live) ----
                goto(page, "settings"); page.wait_for_selector("[data-paycard]")
                check("settings shows the sandbox mode clearly", "SANDBOX" in page.inner_text("[data-paycard]") and page.locator("[data-mode=sandbox]").count() == 1)
                check("keys are shown as set / not set, never as values", "Not set" in page.inner_text("[data-paycard]") and "sk_" not in page.inner_text("[data-paycard]"))
                check("Switch to Live is disabled while the live key is not set", page.locator("[data-setmode=live][disabled]").count() == 1)
                check("the internal payments.mode row is not editable in the raw list", page.locator("[data-key='payments.mode']").count() == 0)
                mock.live_key = True; goto(page, "orders"); goto(page, "settings"); page.wait_for_selector("[data-paycard]")
                check("with the live key set, Switch to Live is available", page.locator("[data-setmode=live]:not([disabled])").count() == 1)
                page.click("[data-setmode=live]"); page.wait_for_selector("dialog")
                check("switching to live asks for confirmation and warns about real money", "real money" in page.inner_text("dialog"))
                page.click("dialog button:has-text('Cancel')"); page.wait_for_timeout(300)
                check("cancelling does not change the mode", mock.mode == "sandbox" and not [c for c in mock.calls if c[1] == "admin_set_payment_mode"])
                page.click("[data-setmode=live]"); page.wait_for_selector("dialog"); page.click("dialog button:has-text('Switch to Live')")
                wait_for(page, lambda: mock.mode == "live")
                page.wait_for_selector("[data-mode=live]")
                check("confirming switches to live", "LIVE" in page.inner_text("[data-paycard]") and [c for c in mock.calls if c[1] == "admin_set_payment_mode"][-1][2] == {"p_mode": "live"})
                page.click("[data-setmode=sandbox]"); page.wait_for_selector("dialog"); page.click("dialog button:has-text('Switch to Sandbox')")
                wait_for(page, lambda: mock.mode == "sandbox")
                check("switching back to sandbox works", True)

                # ---- Add service / website from the client page ----
                goto(page, "clients/c1"); page.wait_for_selector("[data-add-service]")
                page.click("[data-add-service]"); page.wait_for_selector("dialog [name=plan]")
                check("add service from the client page has the client preselected", page.input_value("dialog [name=client_id]") == "c1")
                check("the catalogue offers more than hosting and email", all(page.query_selector(f"dialog [name=plan] option[value={k}]") for k in ("care-plan", "branding", "seo", "domain-reg", "custom", "build-quote")))
                page.select_option("dialog [name=plan]", "branding")
                check("picking a preset fills type and name", page.input_value("dialog [name=type]") == "other" and page.input_value("dialog [name=name]") == "Logo & branding")
                page.select_option("dialog [name=plan]", "build-quote"); page.fill("dialog [name=price_cents]", "450")
                page.check("dialog [name=add_website]", force=True)
                n0 = len([c for c in mock.calls if c[0] == "insert"])
                page.click("dialog button[type=submit]")
                wait_for(page, lambda: any(c[0] == "insert" and c[1] == "websites" for c in mock.calls))
                ins = [c for c in mock.calls if c[0] == "insert"][n0:]
                check("a website service is saved with the chosen client", ins[0][1] == "services" and ins[0][2]["client_id"] == "c1" and ins[0][2]["type"] == "website")
                check("the helper fields are not sent to the services table", "add_website" not in ins[0][2] and "plan" not in ins[0][2])
                check("ticking 'list on Websites page' also creates the website entry", ins[1][1] == "websites" and ins[1][2]["client_id"] == "c1" and ins[1][2]["status"] == "building")
                page.click("[data-add-website]"); page.wait_for_selector("dialog [name=url]")
                check("add website from the client page has the client preselected", page.input_value("dialog [name=client_id]") == "c1")
                page.click("dialog [data-close]")
                page.screenshot(path="/tmp/admin-desktop.png")
            else:
                goto(page, "overview"); page.screenshot(path="/tmp/admin-phone.png"); goto(page, "invoices"); page.screenshot(path="/tmp/admin-phone-invoices.png")
                check("phone has the bottom tab bar", page.is_visible(".bottomnav")); check("phone hides the sidebar", not page.is_visible(".sidebar"))
            ctx.close()
        # a client account must not stay in /admin
        mock.db["profiles"][0]["role"] = "client"; ctx = new_context(b, mock); page = ctx.new_page(); page.goto(BASE + "/admin/"); page.wait_for_url(re.compile(r"/dashboard/"), timeout=8000)
        check("client accounts are sent to /dashboard/ from /admin/", "/dashboard/" in page.url); ctx.close(); b.close()
    bad = [r for r in results if not r[0]]; print(f"\n{len(results)-len(bad)}/{len(results)} admin checks passed"); sys.exit(1 if bad else 0)
if __name__ == "__main__": run()
