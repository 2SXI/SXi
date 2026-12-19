// The invoice as a document. The client portal and the admin both render this same markup,
// shown on screen as a sheet of paper and printed (or saved as PDF) exactly as it appears.
import { html, money, fmtDate, titleCase } from "./core.js";

// Used only when the database can't be asked (migration 0011 not applied yet, or offline).
// Real values live in Admin → Settings → Business details.
const DEFAULT_ISSUER = { name: "SXI Digital", email: "sxidigital.sol@gmail.com", phone: "+263 78 105 3299", website: "sxidigital.co.zw" };

export const METHODS = { online: "Online payment", ecocash: "EcoCash", paynow: "Paynow", paypal: "PayPal", bank_transfer: "Bank transfer", cash: "Cash", card: "Card", manual: "Manual", other: "Other" };
export const methodLabel = (p) => METHODS[p.method] || METHODS[p.provider] || (p.method ? titleCase(p.method) : "Payment");

let issuerCache = null;
export async function loadIssuer(db) {
  if (issuerCache) return issuerCache;
  let data = null;
  try {
    const r = await db.rpc("invoice_issuer");
    if (!r.error && r.data && typeof r.data === "object" && !Array.isArray(r.data)) data = r.data;
  } catch { /* fall back to the defaults below */ }
  const text = (v) => (typeof v === "string" ? v.trim() : "");
  issuerCache = data
    ? Object.fromEntries(Object.entries(data).map(([k, v]) => [k, text(v)]))
    : { ...DEFAULT_ISSUER };
  issuerCache.name ||= DEFAULT_ISSUER.name;
  return issuerCache;
}
export const forgetIssuer = () => { issuerCache = null; };

/** Money still owing on an invoice, after the payments that have been confirmed. */
export const paidTotal = (payments) => payments.filter((p) => p.status === "paid").reduce((s, p) => s + Number(p.amount_cents), 0);
export const balanceOf = (inv, payments) => (["sent", "overdue"].includes(inv.status) ? Math.max(0, Number(inv.total_cents) - paidTotal(payments)) : 0);

const STAMP = { paid: "Paid", overdue: "Overdue", cancelled: "Cancelled", draft: "Draft" };
const lines = (s) => String(s || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);

/**
 * inv, items, payments: rows from the database. client: the billed company. issuer: from loadIssuer().
 * Everything is escaped by the html`` tag.
 */
export function invoiceDoc({ inv, items, payments = [], client, issuer }) {
  const cur = inv.currency, open = ["sent", "overdue"].includes(inv.status);
  const received = payments.filter((p) => p.status === "paid");
  const paid = paidTotal(payments), balance = balanceOf(inv, payments);
  const contact = [issuer.email, issuer.phone, issuer.website].filter(Boolean);
  const billTo = [client.contact_name, ...lines(client.address), client.email, client.phone].filter(Boolean);
  const payHow = lines(issuer.payment_instructions);
  const stamp = STAMP[inv.status];
  const footer = issuer.footer || (issuer.email ? `Questions about this invoice? Contact us at ${issuer.email}.` : "");

  return html`<article class="inv-doc" data-status="${inv.status}" aria-label="Invoice ${inv.number}">
    ${stamp ? html`<div class="invd-watermark" aria-hidden="true">${stamp}</div>` : ""}
    <header class="invd-top">
      <div class="invd-brand">
        <img src="../logo-sm.png" alt="" width="48" height="48">
        <div><div class="invd-name">${issuer.name}</div>
          ${lines(issuer.address).map((l) => html`<div class="invd-line">${l}</div>`)}
          ${contact.length ? html`<div class="invd-line">${contact.join("  ·  ")}</div>` : ""}
          ${issuer.tax_id ? html`<div class="invd-line">Tax number: ${issuer.tax_id}</div>` : ""}</div>
      </div>
      <div class="invd-title"><div class="invd-word">Invoice</div><div class="invd-no">${inv.number}</div>
        ${stamp ? html`<span class="invd-badge ${inv.status}">${stamp}</span>` : ""}</div>
    </header>

    <section class="invd-meta">
      <div class="invd-bill"><h3>Billed to</h3><div class="invd-client">${client.company_name}</div>${billTo.map((l) => html`<div class="invd-line">${l}</div>`)}</div>
      <dl class="invd-dates"><dt>Issued</dt><dd>${fmtDate(inv.issue_date)}</dd><dt>Due</dt><dd>${fmtDate(inv.due_date)}</dd><dt>Currency</dt><dd>${cur}</dd>
        ${inv.status === "paid" && inv.paid_at ? html`<dt>Paid</dt><dd>${fmtDate(String(inv.paid_at).slice(0, 10))}</dd>` : ""}</dl>
    </section>

    <table class="invd-items"><thead><tr><th>Description</th><th class="num">Qty</th><th class="num">Unit price</th><th class="num">Amount</th></tr></thead>
      <tbody>${items.length ? items.map((i) => html`<tr><td>${i.description}</td><td class="num">${Number(i.quantity)}</td><td class="num">${money(i.unit_price_cents, cur)}</td><td class="num">${money(Math.round(Number(i.quantity) * Number(i.unit_price_cents)), cur)}</td></tr>`)
        : html`<tr><td colspan="4" class="invd-none">No line items yet.</td></tr>`}</tbody></table>

    <div class="invd-totals">
      <div><span>Total</span><span>${money(inv.total_cents, cur)}</span></div>
      ${paid > 0 && inv.status !== "cancelled" ? html`<div><span>Paid to date</span><span>− ${money(paid, cur)}</span></div>` : ""}
      ${open || inv.status === "paid" ? html`<div class="due"><span>Balance due</span><span>${money(balance, cur)}</span></div>` : ""}
    </div>

    ${received.length ? html`<section class="invd-block"><h3>Payments received</h3>
      ${received.map((p) => html`<div class="invd-pay"><span>${fmtDate(String(p.paid_at || p.created_at).slice(0, 10))}  ·  ${methodLabel(p)}</span><span>${money(p.amount_cents, p.currency)}</span></div>`)}</section>` : ""}

    <div class="invd-cols">
      ${open ? html`<section class="invd-block"><h3>How to pay</h3>
        <p>Sign in at ${location.host}/login.html to pay online by card or mobile money.</p>
        ${payHow.map((l) => html`<p>${l}</p>`)}</section>` : ""}
      ${inv.notes ? html`<section class="invd-block"><h3>Notes</h3>${lines(inv.notes).map((l) => html`<p>${l}</p>`)}</section>` : ""}
    </div>
    ${footer ? html`<footer class="invd-foot">${footer}</footer>` : ""}
  </article>`;
}

/** Print or save as PDF. Browsers name the PDF after the page title, so set it for the duration. */
export function printInvoice(inv, client) {
  const before = document.title;
  document.title = `Invoice ${inv.number} - ${client.company_name}`;
  const restore = () => { document.title = before; window.removeEventListener("afterprint", restore); };
  window.addEventListener("afterprint", restore);
  window.print();
}
