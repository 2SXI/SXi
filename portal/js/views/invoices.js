import { html, q, pill, money, fmtDate, emptyState, icon, daysUntil, $, $$, toast } from "../core.js";
import { requestDialog } from "./_shared.js";
import { invoiceDoc, loadIssuer, printInvoice, methodLabel, paidTotal } from "../invoice-doc.js";

const COLS = "id,number,status,currency,subtotal_cents,total_cents,issue_date,due_date,sent_at,paid_at,notes";
const OPEN = ["sent", "overdue"];

export async function render(ctx, id) {
  const { db, client } = ctx;

  if (id) {
    const inv = await q(db.from("invoices").select(COLS).eq("id", id).maybeSingle());
    if (!inv) return { title: "Invoice", html: html`<a class="back" href="#/invoices">${icon("back")} Invoices</a>${emptyState("invoices", "Invoice not found", "It may not be part of your account.")}` };
    const [items, payments, modeRes, issuer] = await Promise.all([
      q(db.from("invoice_items").select("id,description,quantity,unit_price_cents,position").eq("invoice_id", id).order("position")),
      q(db.from("payments").select("id,amount_cents,currency,status,paid_at,created_at,method,provider").eq("invoice_id", id).order("created_at")),
      db.rpc("payment_mode"),
      loadIssuer(db),
    ]);
    const testMode = modeRes?.data === "sandbox", open = OPEN.includes(inv.status);
    const mount = (root) => {
      $("[data-print]", root).addEventListener("click", () => printInvoice(inv, client));
      $("[data-pay]", root)?.addEventListener("click", async (e) => {
        const b = e.currentTarget; b.disabled = true; b.textContent = "Opening checkout…";
        try {
          // The amount is decided on the server from the invoice; the browser only says which invoice.
          const { data, error } = await db.functions.invoke("create-checkout", { body: { invoice_id: inv.id } });
          if (error || !/^https:\/\//.test(data?.checkout_url || "")) throw error || new Error("No checkout URL");
          location.assign(data.checkout_url);
        } catch {
          b.disabled = false; b.textContent = "Pay online";
          toast("We couldn't start the payment. Please try again, or contact SXI Digital.", "error");
        }
      });
      $("[data-ask]", root)?.addEventListener("click", () => requestDialog(ctx, { title: `Question about ${inv.number}`, label: "How can we help?", subject: `Invoice ${inv.number}`, category: "billing", relatedType: "invoice", relatedId: inv.id }));
    };
    return { title: inv.number, mount, html: html`<div class="stack">
      <div class="invoice-tools no-print"><a class="back" href="#/invoices">${icon("back")} Invoices</a>
        ${testMode && open ? html`<div class="alert warn" data-testmode>Test mode: online payments are being tested, so no real money will be taken yet.</div>` : ""}
        <div class="page-head"><h1>${inv.number}</h1><div class="row">${open ? html`<button class="btn btn-primary btn-sm" data-pay type="button">Pay online</button>` : ""}<button class="btn btn-ghost btn-sm" data-print type="button">${icon("print")} Print / Save PDF</button>
          <button class="btn btn-ghost btn-sm" data-ask type="button">Ask about this invoice</button></div></div>
        ${open ? html`<p class="alert info">${payments.some((p) => p.status === "pending") ? "A payment is in progress. If you've already paid, it will show here shortly." : "Pay securely online by card or mobile money, or contact SXI Digital to arrange another way."}</p>` : ""}</div>
      ${invoiceDoc({ inv, items, payments, client, issuer })}
      ${payments.length ? html`<section class="card no-print invoice-tools"><div class="card-head"><h2>Payment activity</h2></div><div class="list">${payments.map((p) => html`<div class="item"><div class="item-main"><div class="title">${money(p.amount_cents, p.currency)}</div><div class="meta">${methodLabel(p)}${p.paid_at ? ` · ${fmtDate(p.paid_at.slice(0, 10))}` : ""}</div></div><span class="pill ${p.status === "paid" ? "ok" : p.status === "failed" ? "danger" : ""}">${p.status[0].toUpperCase() + p.status.slice(1)}</span></div>`)}</div></section>` : ""}</div>` };
  }

  const [list, paidRows] = await Promise.all([
    q(db.from("invoices").select(COLS).order("issue_date", { ascending: false })),
    q(db.from("payments").select("invoice_id,amount_cents,status").eq("status", "paid")),
  ]);
  const paidFor = (invId) => paidTotal(paidRows.filter((p) => p.invoice_id === invId));
  const balance = (i) => Math.max(0, Number(i.total_cents) - paidFor(i.id));
  const due = list.filter((i) => OPEN.includes(i.status));
  const owed = {}; due.forEach((i) => { owed[i.currency] = (owed[i.currency] || 0) + balance(i); });
  const mount = (root) => $$("[data-open]", root).forEach((r) => {
    r.addEventListener("click", () => { location.hash = `#/invoices/${r.dataset.open}`; });
    r.addEventListener("keydown", (e) => { if (e.key === "Enter") location.hash = `#/invoices/${r.dataset.open}`; });
  });
  const late = (i) => { const n = i.status === "overdue" ? -daysUntil(i.due_date) : 0; return n > 0 ? html`<div class="meta">${n} day${n === 1 ? "" : "s"} overdue</div>` : ""; };
  const part = (i) => (OPEN.includes(i.status) && paidFor(i.id) > 0 ? html`<div class="meta">${money(balance(i), i.currency)} still due</div>` : "");
  return { title: "Invoices", mount, html: html`<div class="stack"><div class="page-head"><div><h1>Invoices</h1>
      <p>${due.length ? `Outstanding: ${Object.entries(owed).map(([c, v]) => money(v, c)).join(" + ")}` : "Nothing outstanding."}</p></div></div>
    ${list.length ? html`<section class="card"><table class="tbl"><thead><tr><th>Invoice</th><th class="hide-m">Issued</th><th>Due</th><th class="num">Total</th><th>Status</th></tr></thead><tbody>
      ${list.map((i) => html`<tr class="click" tabindex="0" data-open="${i.id}"><td><span class="mono">${i.number}</span></td><td class="hide-m">${fmtDate(i.issue_date)}</td><td>${fmtDate(i.due_date)}${late(i)}</td><td class="num">${money(i.total_cents, i.currency)}${part(i)}</td><td>${pill("invoice", i.status)}</td></tr>`)}</tbody></table></section>`
      : html`<div class="card">${emptyState("invoices", "No invoices yet", "Invoices from SXI Digital will appear here, and you'll get a notification when a new one is issued.")}</div>`}</div>` };
}
