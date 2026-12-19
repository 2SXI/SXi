# SXI Digital: website and client portal

One folder you can host anywhere that serves static files. No Node server, no build step.

```
(repo root)  ← upload this folder's contents to your web root
  index.html, services.html, …      public marketing site
  login.html, reset-password.html   sign in / reset password
  dashboard/                        client dashboard   →  yourdomain.com/dashboard/
  admin/                            admin dashboard (staff and admins only)
  portal/                           styles + JavaScript (+ self-hosted Supabase library)
  _headers, vercel.json             security headers (Netlify/Cloudflare Pages, Vercel)
supabase/    ← database migrations, edge functions and database tests
tests/       ← unit + browser tests
```

## How it's secured

The browser talks directly to Supabase, so **the database is the security boundary**, not the page:

* **Row Level Security** on every table — a client can only ever read their own rows, whatever the front-end does. Draft invoices are invisible to clients. Roles can't be self-assigned. Invoices only become *paid* by recording a payment. The audit log can't be edited by anyone. (Covered by the database tests, which include attempts to break each rule.)
* **XSS** is the main browser-side risk. All dynamic text is escaped by default (`html` templates in `portal/js/util.js`), links are limited to `http(s)`, and the portal pages ship with a strict Content-Security-Policy (no inline or third-party scripts). Tested by injecting `<img onerror>` into every field.
* The Supabase **anon key** in `config.js` is public by design. **Never** put the service-role key, or any hosting / mail / payment API key, anywhere in the deployed site files.

### Limits of the plain-HTML approach
* The session token lives in browser storage (Supabase's default). That's why the CSP matters: **don't add third-party scripts (analytics, chat widgets, ad pixels) to `login.html`, `dashboard/` or `admin/`.**
* Login throttling is Supabase Auth's built-in rate limit plus a small client-side delay (no custom per-account limiter yet).
* Anything that needs a secret — cPanel/CloudPanel/Mailcow calls, Paynow/Stripe — must run server-side. That will be **Supabase Edge Functions** in Phase 8, never browser code.

## Setup

1. **Supabase project.** Authentication → Sign In / Providers → Email: keep *Allow new users to sign up* **on** and *Confirm email* **on** (self-serve ordering needs both; nothing is created for an unconfirmed email). Set minimum password length to 10+. Under *URL Configuration* set the Site URL to your domain and add **both** `https://YOURDOMAIN/reset-password.html` and `https://YOURDOMAIN/login.html` to the redirect URLs (password-reset and email-confirmation links). Optional but recommended: turn on a captcha (Authentication → Attack Protection) once you see junk sign-ups. The order form would then need the captcha widget added.
2. **Database.** In the SQL editor run, in order: `supabase/migrations/0001_schema.sql`, `0002_security.sql`, `0003_client_helpers.sql`, `0004_admin_helpers.sql`, `0005_online_payments.sql`, `0006_recurring_billing.sql`, `0007_orders.sql`, `0008_self_serve.sql`, `0009_payment_mode.sql`, `0010_growth_and_safety.sql`, `0011_invoices_and_logins.sql`. (This archive was missing 0009 and 0010, and the functions and email templates described below that depend on them. 0011 does not depend on either.) Optional: run `supabase/seed_demo.sql` for a demo client with sample data.
3. **Connect the site.** Edit `portal/js/config.js`: your project URL + anon key (Project Settings → API). Optionally set `WEBMAIL_URL`.
4. **First admin.** Authentication → Add user, then in the SQL editor:
   ```sql
   update public.profiles set role = 'admin' where email = 'you@sxidigital.com';
   ```
5. **First client.** Sign in to `/admin/`, open **Clients → Add client**, then on the client's page press **Create login**. Choose *Email an invite link* (they set their own password) or *Make a temporary password* (shown once; they must choose their own password the first time they sign in). This needs the `admin-users` function (see "Client logins" below). Then add their domains, hosting, websites, mailboxes and invoices from the other admin screens. Fill in **Settings → Business details** before sending the first invoice.
6. **Deploy** the repo root (everything except `supabase/` and `tests/`) to your host. Netlify / Cloudflare Pages read `_headers`; Vercel reads `vercel.json`; on Nginx/Apache add the same headers for `/login.html`, `/reset-password.html`, `/dashboard/*`, `/admin/*`.
7. **Daily job** (overdue invoices, renewal reminders **and renewal invoice generation**), in the SQL editor:
   ```sql
   select cron.schedule('sxi-daily', '0 4 * * *', 'select public.run_daily_maintenance()');
   ```

## What's in the client dashboard
Overview · Websites · Domains · Email · Hosting · Invoices · Support · Profile · Settings, a notification bell, and a bottom tab bar + "More" sheet on phones.
Things a client can only *ask for* — renewals, transfers, DNS changes, website changes, new/deleted mailboxes, mailbox password resets — are filed as support tickets (through the `create_ticket` database function, which takes the client from the login session, never from the browser). Mailbox passwords are never shown. Nothing pretends to be connected when it isn't: **Open Webmail** stays disabled until `WEBMAIL_URL` is set, hosting usage says when it hasn't been synced, and invoices show no fake "Pay now" button.

## What's in the admin dashboard
Overview (open tickets, unpaid invoices, expiring domains, income this month) · Clients (with a detail page and login linking) · Services · Websites · Domains · Hosting · Email · Invoices (draft → add items → send → record payments, printable) · Payments (mark paid / failed / refund) · Support (reply, status, priority, assignment, private notes) · Servers · Activity log · Team & logins (admins only) · Settings. Responsive: sidebar on desktop, bottom tab bar + "More" on phones.
Money rules are enforced by the database, not the screens: sent invoices are locked, invoices only become paid via a payment, and role changes are admin-only. Hosting usage is typed in by hand until a control-panel integration exists.

### Also in the admin
**Ctrl/Cmd+K command palette** (jump to any screen, client, invoice, domain or ticket) · income chart and activity feed on the Overview · sortable columns and CSV export on every list · a Renewals screen (domains, hosting and services due within 120 days, one click to draft the invoice) · private notes on each client.

## Invoices and printing
Clients and staff see the same invoice document, laid out as an A4 page: your business details, who it is billed to, line items, total, payments received, balance due, how to pay, and any note. **Print / Save PDF** prints only that page (the app around it is hidden) and names the PDF "Invoice INV-… - Client".
* **Business details** are edited in **Admin → Settings → Business details** (name, email, phone, website, address, tax number, how to pay, footer line). They are stored as `business.*` settings and handed to signed-in users through `invoice_issuer()`, which returns only those keys, as text. If the database can't be asked (migration 0011 not applied) the invoice falls back to the contact details on the public site.
* **Payments.** **Record payment** takes any amount up to the balance, plus method, date received and reference, so part payments and bank transfers received earlier are recorded accurately. The invoice becomes *paid* when the balance reaches zero. Online payments work as before.
* **Drafts** can have their client, dates, currency and note edited before sending. Sent invoices are locked; cancel and reissue instead of deleting, so invoice numbers have no gaps.
* **Copy link** gives staff a link to an invoice; the client signs in to view and pay.
* Not built: tax or VAT lines. Prices are totals, and the tax number, if you set one, is printed under your business name. Ask your accountant before adding VAT, because it changes how totals and payments are calculated.

## Client logins
* **Create login** (client page) either emails an invite or makes a temporary password. Temporary passwords are flagged so the person is sent to *Choose your own password* before anything else. This flag is a prompt, not a security control.
* Each login on a client page shows whether it was used (*Never signed in*, *Invite not accepted yet*, *Last signed in …*) and can be given a **Sign-in link** (works once, ideal when invite emails are rate limited), **Suspended/Restored**, or **Unlinked**.
* **Linking an existing login by email** refuses a login that already belongs to another client (unlink it first) and one whose email was never confirmed, so a login can no longer be moved between clients by mistake.
* **Sign-in page.** An unconfirmed email says so and offers to resend the confirmation. A temporary password is replaced on first sign-in. Reset and invite links keep the person signed in afterwards and end their sessions on other devices.
* **Self-serve sign-up** (order page) shows what to do if no email arrives, with a resend button. A signed-in login that isn't linked to a company yet gets a "Try again" screen instead of a dead end.
* After **approving an order** the Create login dialog opens, prefilled with the customer's email.

## Neural-network background
`login.html`, `reset-password.html` and `/admin/` show a faint animated network behind the content (`portal/js/neural.js`, same look as the marketing site). It's purely decorative: it ignores clicks, pauses when the tab is hidden, and shows a still frame for visitors who prefer reduced motion. Tune its strength with `startNeuralBackground({ faint: 0.8 })` (0 = invisible, 1 = as bright as the marketing site). The client dashboard is deliberately left clean; to add it there, import and call the same function in `portal/js/dashboard.js`.

## Tests
```
node --test tests/util.test.mjs                    # 10 unit tests (escaping, redirects, formatting)
pip install playwright && playwright install chromium
python3 tests/e2e.py                               # client-dashboard browser checks (incl. invoice printing to PDF) against a mocked Supabase API
python3 tests/site_audit.py                        # public-site audit: links, anchors, canonical domain, meta tags, sitemap, new pages
python3 tests/e2e_order.py                         # order form: terms, captcha, signed-in clients, desktop + phone, services links
python3 tests/e2e_admin.py                         # admin browser checks (desktop + phone, actions, XSS)
bash supabase/run_tests.sh                         # database checks (needs local PostgreSQL; run the browser tests from inside tests/)
(cd supabase/functions && deno test --allow-env _shared/)   # 22 tests: payment adapter, modes, alerts
```
The browser tests use a *mock* of the Supabase API, so the first thing to verify after step 5 is a real sign-in against your project (and a real admin action, such as sending an invoice).

## Roadmap
- [x] 1 Inspection · [x] 2 Database + auth + roles · [x] 3 Client dashboard
- [x] 4 Admin dashboard + client management · [x] 5 Websites/domains/hosting admin · [x] 6 Invoices & payments UI
- [x] 7 Support (admin side) · [ ] 8 Provider abstractions (hosting, email, payments) · [ ] 9 Security review · [ ] 10 Polish

## Online payments (Linkwa)
Clients press **Pay online** on an invoice → `create-checkout` (Edge Function) makes a single-use Linkwa link for the invoice's remaining balance → Linkwa's hosted checkout (cards + mobile money) → Linkwa returns the client to `/dashboard/pay-return.html` → `verify-payment` asks Linkwa server-to-server and settles in the database. **Landing on the return page never marks anything paid**; only a confirmed Linkwa status whose amount, currency and link match does.

### Sandbox / Live switch (migration 0009, **Admin → Settings → Online payments**)
* The site starts in **sandbox** (test money). An admin flips it to **live** with one button, after a confirmation. Staff and clients cannot. Every switch is recorded in the activity log.
* **Keys stay in server secrets, never in the admin screen.** Each mode has its own set. The card shows *Set / Not set* for each (booleans only, via the `payment-status` function) and disables *Switch to Live* until the live key exists.
* **Every payment remembers the mode it was created in.** Status checks, webhooks and key selection follow the payment's own mode, so flipping the switch can never make a sandbox payment settle as live (a sandbox-signed webhook is ignored for a live payment, and the reverse). A payment started before a switch still completes normally.
* While in sandbox, clients see a *Test mode* notice on payable invoices. **A sandbox payment still marks the invoice paid**, so switch to Live before real clients pay. Admin → Payments shows each payment's gateway mode, and alert emails are tagged `[TEST]`.

Setup:
1. Run `supabase/migrations/0005_online_payments.sql` and `0009_payment_mode.sql`.
2. Create a Linkwa app. Set the secrets (server-side only, never in chat):
   ```
   supabase secrets set SITE_URL=https://yourdomain
   supabase secrets set LINKWA_SANDBOX_API_KEY=...            # sandbox key
   supabase secrets set LINKWA_SANDBOX_WEBHOOK_SECRET=...     # signing secret of the SANDBOX webhook
   supabase secrets set LINKWA_LIVE_API_KEY=...               # when you are ready to go live
   supabase secrets set LINKWA_LIVE_WEBHOOK_SECRET=...        # signing secret of the LIVE webhook
   ```
   Base URLs are derived (`https://sandbox.linkwa.co.zw/api/v1/third-party` and `https://linkwa.co.zw/api/v1/third-party`). If a key is an **Integration** key, add `LINKWA_SANDBOX_API_KIND=integrations` (or `LINKWA_LIVE_API_KIND=integrations`). To override a URL completely, set `LINKWA_SANDBOX_BASE_URL` / `LINKWA_LIVE_BASE_URL`. A missing key fails loudly; it never falls back to the other mode. Register your domain with Linkwa so the return URL is accepted.
3. `supabase functions deploy create-checkout verify-payment payment-status`
4. Test in the sandbox with Linkwa's test numbers/cards (success, insufficient funds, cancelled, expired, declined card).
5. Going live: in Admin → Settings → Online payments press **Switch to Live**, then make one small real payment.

**Webhook (Growth plan).** In your Linkwa dashboard add the endpoint `https://<project-ref>.supabase.co/functions/v1/linkwa-webhook` (in the sandbox app and, later, the live app) and copy each signing secret into the matching `..._WEBHOOK_SECRET`. Then `supabase functions deploy linkwa-webhook --no-verify-jwt` (no JWT, because Linkwa isn't a signed-in user; the HMAC signature is the authentication). Every `payment.completed` event is verified, matched to our own link, amount- and currency-checked, and settled idempotently, so the return page and the webhook can both fire safely. Without the Growth plan the return-page check and manual *Admin → Payments* still work, but a client who pays and never comes back is not picked up automatically.

Still not built: a scheduled reconcile. Paying an invoice (online or marked paid by staff) renews each recurring service on it exactly once, by one billing cycle from its current renewal date (or from today if that date has passed). One-off and cancelled services are never touched. This is intentional; if you'd rather renew by hand, drop the `invoice_paid_renew` trigger from `0005`.

The return page works with or without Linkwa's `short_url` / `payment_reference` parameters: with them it verifies with Linkwa immediately, without them it shows the database status and the webhook settles the payment.


## Recurring billing (migration 0006)
* **Renewal invoices are generated automatically.** Each day (and on demand from **Admin → Invoices → Renewal invoices**) every *active* service that is recurring (monthly / quarterly / yearly), has a price above zero, has *Create the renewal invoice automatically* ticked, and renews within the lead time (default 14 days) gets a line on a **draft** invoice. One invoice per client and currency; hosting + email for the same client land on one invoice, so they pay once. The invoice is due on the renewal date (today, if that has already passed).
* **Drafts by default.** Tick *Send generated invoices to clients automatically* in the same dialog if you would rather skip the review step; the client is then notified and can press **Pay online** straight away.
* **Never twice.** A service is invoiced once per renewal date (`services.invoiced_for`). Paying the invoice moves the renewal date forward one cycle, which makes the service eligible for the *next* invoice. If you cancel a generated invoice, that service is **not** regenerated automatically: create that invoice by hand, or clear *Create the renewal invoice automatically* and tick it again after changing the renewal date.
* **Hosting renewal dates stay in sync.** Link a hosting service to its hosting account (service form, *Linked hosting account*). The hosting account's renewal date is then copied from the service whenever it changes, so reminders use the date that was paid for.
* **Mailbox limits.** Set *Mailbox limit* on a hosting account and choose that account in each mailbox's *Hosting plan*. Adding a mailbox past the limit is refused by the database (deleted mailboxes free a slot). Mailboxes without a hosting plan are not limited.
* Settings live in the `settings` table: `billing.invoice_lead_days` (0-90) and `billing.auto_send` (true/false).

## Online orders and self-serve sign-up (migrations 0007 + 0008)
The **Get started** buttons on `services.html` open `order.html` with the plan preselected.

**Default: the client creates their own account (no staff step).**
1. The visitor picks a plan and creates an account (name, email, password). The plan and details travel as sign-up metadata. No payment is taken here.
2. Supabase emails a confirmation link (it returns to `login.html`). The client confirms and signs in.
3. On first sign-in the dashboard calls `claim_signup_order()`. If the email is confirmed and the login has no client yet, it creates a **new** client, the services (*pending*) and an invoice that is sent immediately, and drops the client on that invoice with **Pay online**.
4. Paying the invoice activates the services and moves their renewal a cycle on. The renewal invoices of migration 0006 take over from there.
* **Safety rules (all tested):** nothing is created for an unconfirmed email; prices always come from the server-side catalogue (`private.plan_def`) and role/client/price in the sign-up metadata are ignored; a self-serve sign-up is **never attached to an existing client**. If its email matches an existing client, the order is flagged *Same email as an existing client* in Admin → Orders so you can review for a duplicate. One claim per login.
* Self-serve sign-ups appear in **Admin → Orders** as approved, marked *self-service*, so you can see who signed up and what they bought.

**Fallback: "Send a request instead".** On the same page, a visitor who would rather not create an account can send a request. It goes through `submit_order()` (validated, rate limited to 3 per email per hour), appears in Admin → Orders as *New*, and you **Approve & send invoice** (optionally attaching it to an existing client), then create their login on the client page.

* **Changing a price or adding a plan:** edit `private.plan_def` in a new migration, the dropdowns in `order.html`, `PRICES` in `order.js` (display only) and `PLANS` in `portal/js/admin/resources.js`. The server price list is the one that counts.
* A logged-in client who wants another plan is not covered by the order page yet; add the service and invoice in Admin.
* There is no email notification to you for new sign-ups or requests yet; check Admin → Orders.
* The domain a visitor types is kept on the order for you to read. It does not create a domain record.

## Terms, captcha, domains, re-orders and payment catch-up (migration 0010)

Run `supabase/migrations/0010_growth_and_safety.sql` after 0009. `submit_order` now takes an eighth argument (the terms flag), so deploy the new order page and run the migration together.

* **Terms tick.** The order form has a required box for the Terms and Privacy Policy. The request flow sends it to the database (`submit_order` refuses without it). The sign-up flow stores `terms: true` in the sign-up details, and `claim_signup_order` creates nothing without it. The acceptance time is saved on the order (`orders.terms_accepted_at`).
* **Domain records.** A domain typed on the order form (a pasted URL is cleaned to a bare name) becomes a *pending* domain for the client, on sign-up, on staff approval and on a client re-order. A domain that already exists keeps its owner.
* **Signed-in clients can order more.** If a client is signed in, `order.html` offers to add the plan to their account (`client_order_plans`). A client cannot order a service type they already have (pending, active or suspended), and it is rate limited. Staff see it in Admin → Orders as "added by client".
* **Unpaid-order cleanup.** The daily job cancels self-serve and client-ordered invoices that are 30 days old with no payment at all, and cancels the services that were never paid for. Invoices staff created are never touched, and neither are invoices with a paid, pending or refunded payment.
* **Payment catch-up.** The daily job (a) applies any signed "paid" webhook that was logged but not applied, (b) retires online checkouts nobody paid for in 14 days, and (c) Admin → Payments lists online payments still waiting after 30 minutes. **Limit:** Linkwa's status check needs a payment reference that only arrives with the webhook or the client's return, so the server cannot ask Linkwa about a payment it never heard about. For those you check the Linkwa dashboard and press **Mark paid**.
* **Captcha (optional, Cloudflare Turnstile).** Off by default. To turn it on, in this order: create a Turnstile widget (Cloudflare → Turnstile) for your domain; put the *site key* in `CAPTCHA_SITE_KEY` in `portal/js/config.js` and deploy; then in Supabase → Authentication → Attack Protection, enable CAPTCHA with provider Turnstile and paste the *secret key*. Do not enable it in Supabase before the site key is deployed, because Supabase then demands a token on every sign-in, sign-up and password reset (the login and order pages send one once the site key is set). The "request instead" form is protected by its rate limits, not by captcha.

## Brand, SEO and trust (public site)
* **Canonical domain:** every canonical, Open Graph, Twitter and structured-data URL now uses `https://sxidigital.co.zw` (it was `sxidigital.com`, which would have told Google the site lives somewhere else). If you also own `sxidigital.com`, make it a 301 redirect to `.co.zw`. To change the main domain later, search-and-replace it in the `*.html` files, `sitemap.xml` and `robots.txt`.
* **New pages:** `privacy.html`, `terms.html` (linked from every footer and from the order form) and `404.html` (hosts serve it automatically for missing pages). The privacy and terms texts are **drafts** written from what the site and portal actually do. Confirm the refund, suspension and ownership wording is what you want, and have a lawyer review them.
* **`sitemap.xml` and `robots.txt`:** the sitemap lists the public pages; robots.txt keeps search engines out of the portal, admin and login pages. After launch, submit the sitemap in Google Search Console.
* **Fixes:** the "Skip to content" link works again (it pointed at an id that did not exist), the home-page "Start a Project" button now opens the contact page (its `#contact` anchor did not exist), and the three footer social icons that went nowhere (LinkedIn, X, Instagram) are gone. Add them back, with real URLs, when those accounts exist.
* **Headers:** a `Permissions-Policy` that switches off camera, microphone and location, and a one-week cache for images. These sit in `_headers` (Netlify/Cloudflare) and `vercel.json`.
* **Branded auth emails:** `supabase/email-templates/` has SXI-branded confirmation, password-reset and invitation emails. See the README in that folder for where to paste them.

## Alerts for new orders and payments (function `notify-staff`)
You get a message when someone **orders or signs up**, and when a **payment is received**. **Email is the recommended channel** (reliable, official, works with any inbox); WhatsApp is optional through CallMeBot (a free, unofficial service for your own number that can be flaky). Configure either or both.
1. **Email** (Resend, free tier, https://resend.com): add and verify your domain, create an API key, then
   ```
   supabase secrets set RESEND_API_KEY=...
   supabase secrets set NOTIFY_EMAIL=you@yourdomain,partner@yourdomain      # one or more, comma-separated
   supabase secrets set NOTIFY_FROM="SXI Digital <alerts@yourdomain>"
   ```
2. **WhatsApp (optional)**: follow CallMeBot's one-time activation for your number, then
   `supabase secrets set CALLMEBOT_PHONE=+263... CALLMEBOT_APIKEY=...`
3. `supabase secrets set NOTIFY_WEBHOOK_SECRET=<a long random string>` and `supabase functions deploy notify-staff --no-verify-jwt`
4. In the Supabase dashboard, **Database → Webhooks**, create two webhooks of type *Supabase Edge Function*, choose `notify-staff`, and add the HTTP header `x-webhook-secret` with the same value as `NOTIFY_WEBHOOK_SECRET`:
   * table `orders`, event **Insert** (new order requests and self-serve sign-ups)
   * table `payments`, event **Update** (the function only acts when a payment becomes *paid*)
* The function checks the shared secret in constant time and refuses to run if it is not set. Everything in a message is HTML-escaped. If one channel fails the other still sends, and nothing breaks the order or the payment. Alert emails for sandbox payments start with `[TEST]`.

## Adding services and websites for a client
On any client's page in Admin, **Add service** and **Add website** open the form with that client already chosen. The service form has a catalogue (hosting, email plans, website build, care plan, logo & branding, SEO setup, domain registration, or a custom service) that fills in the type and name; enter the price for anything marked *enter price*. Tick *Also list it on the client's Websites page* on a website service to create the website entry in the same step. Everything you add appears in the client's portal straight away (Overview, and the Websites page for websites). Recurring services are picked up by the automatic renewal invoices.

## Login service (admin-users)
The admin screens' **Create client login**, **Add team member** and **password reset link** buttons call the `admin-users` Edge Function, because creating a login needs the service-role key (never in browser code). Deploy it with `supabase functions deploy admin-users` (or paste `paste-into-supabase/admin-users.ts` into the dashboard; keep *Verify JWT* **on**). It needs the secret `SITE_URL` and checks the caller is an active staff member or admin; only admins can create team logins. *Invite* emails use Supabase's mailer (set up custom SMTP under Authentication for anything beyond a few emails per hour); *temporary password* needs no email at all. **After updating, redeploy `admin-users`** (and refresh any pasted copy): the new version flags temporary passwords and reports each login's sign-in state. The old version keeps working, it just shows less.

## Before launch
`CONTENT-TO-VERIFY.md` lists claims on the public site that nothing in this project backs up. Confirm or remove them.
