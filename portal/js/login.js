import { db, configured, $, html, safeNext, homeFor, loadProfile } from "./core.js";
import { startNeuralBackground } from "./neural.js";
import { mountCaptcha, captchaOn } from "./captcha.js";

startNeuralBackground();

const form = $("#login-form"), msg = $("#msg"), btn = $("#submit");
const show = (text, kind = "") => { msg.innerHTML = text ? html`<p class="alert ${kind}" role="alert">${text}</p>`.s : ""; };
const params = new URLSearchParams(location.search);
let failures = 0;
let captcha = null;
if (captchaOn()) mountCaptcha($("#captcha")).then((c) => { captcha = c; }).catch(() => show("The security check could not load. Please refresh the page.", "warn"));
const needToken = () => { if (!captchaOn()) return ""; const t = captcha && captcha.token(); if (!t) show("Please complete the security check first."); return t || null; };

$("#pw-toggle").addEventListener("click", (e) => {
  const input = form.password, showing = input.type === "text";
  input.type = showing ? "password" : "text"; e.currentTarget.textContent = showing ? "Show" : "Hide"; e.currentTarget.setAttribute("aria-pressed", String(!showing));
});
const goHome = (p) => location.replace(p.must_change_password ? "reset-password.html?first=1" : safeNext(params.get("next"), p.role));

if (!configured) show("The portal isn't connected to its database yet (portal/js/config.js).", "warn");
else if (params.get("confirmed")) show("Your email is confirmed. Sign in to see your invoice and pay.", "ok");

// Already signed in? Skip the form.
(async () => {
  if (!configured) return;
  const p = await loadProfile();
  if (p) goHome(p);
})();

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!configured) return;
  const email = form.email.value.trim().toLowerCase(), password = form.password.value;
  if (!email || !password) return show("Enter your email and password.");

  const captchaToken = needToken(); if (captchaToken === null) return;
  btn.disabled = true; btn.textContent = "Signing in…"; show("");
  try {
    const { error } = await db.auth.signInWithPassword({ email, password, options: captchaToken ? { captchaToken } : undefined });
    if (error) {
      failures++; if (captcha) captcha.reset();
      // Supabase only says "not confirmed" after the password was right, so this reveals nothing to a guesser.
      if (error.code === "email_not_confirmed" || /email not confirmed/i.test(error.message || "")) return unconfirmed(email);
      // Small, growing delay after repeated failures (the real throttle is Supabase Auth's rate limit).
      await new Promise((r) => setTimeout(r, Math.min(failures, 5) * 400));
      return show(/rate|too many/i.test(error.message)
        ? "Too many attempts. Please wait a few minutes and try again."
        : "Incorrect email or password.");   // identical for unknown emails and wrong passwords
    }
    const p = await loadProfile();
    if (!p) { await db.auth.signOut(); return show("This account isn't active. Please contact SXI Digital."); }
    try { await db.rpc("log_own_event", { p_action: "auth.login" }); } catch { /* best effort */ }
    goHome(p);
  } catch {
    show("Can't reach the server. Check your connection and try again.");
  } finally {
    btn.disabled = false; btn.textContent = "Sign in";
  }
});

function unconfirmed(email) {
  msg.innerHTML = html`<p class="alert warn" role="alert">Your email address isn't confirmed yet. Open the link we emailed you, or <button class="link" id="resend" type="button">send it again</button>.</p>`.s;
  $("#resend").addEventListener("click", async () => {
    const token = needToken(); if (token === null) return;
    try { await db.auth.resend({ type: "signup", email, options: { emailRedirectTo: new URL("login.html?confirmed=1", location.href).href, ...(token ? { captchaToken: token } : {}) } }); } catch { /* same message either way */ }
    if (captcha) captcha.reset();
    show("If that address is waiting for confirmation, a new link is on its way. Check your spam folder too.", "ok");
  });
}

$("#forgot").addEventListener("click", async (e) => {
  e.preventDefault();
  if (!configured) return;
  const email = form.email.value.trim().toLowerCase();
  if (!/^\S+@\S+\.\S+$/.test(email)) return show("Enter your email above first, then choose “Forgot password?”.");
  const captchaToken = needToken(); if (captchaToken === null) return;
  try { await db.auth.resetPasswordForEmail(email, { redirectTo: new URL("reset-password.html", location.href).href, ...(captchaToken ? { captchaToken } : {}) }); } catch { /* same message either way */ }
  if (captcha) captcha.reset();
  // Same message whether or not the account exists — no account enumeration.
  show("If an account exists for that email, a reset link is on its way.", "ok");
});
