import { db, configured, $, html, homeFor, loadProfile } from "./core.js";
import { startNeuralBackground } from "./neural.js";

startNeuralBackground();

const form = $("#reset-form"), msg = $("#msg"), btn = $("#submit");
const show = (t, k = "") => { msg.innerHTML = t ? html`<p class="alert ${k}" role="alert">${t}</p>`.s : ""; };
const first = new URLSearchParams(location.search).get("first") === "1";   // signed in with a temporary password

const WORDS = {
  first: ["Choose your own password", "You signed in with a temporary password. Pick one that only you know."],
  recovery: ["Reset your password", "Choose a new password for your account."],
  invite: ["Set your password", "Choose a password to finish setting up your account."],
};
const heading = (k) => { $("#title").textContent = WORDS[k][0]; $("#sub").textContent = WORDS[k][1]; };
heading(first ? "first" : "invite");
// Reset links raise PASSWORD_RECOVERY; invite links just sign the person in.
if (configured) db.auth.onAuthStateChange((evt) => { if (evt === "PASSWORD_RECOVERY") heading("recovery"); });

// Supabase turns the link's token into a short-lived session. No session means an invalid or used link.
async function ready() {
  if (!configured) return false;
  for (let i = 0; i < 10; i++) {            // detectSessionInUrl is async; give it a moment
    const { data: { session } } = await db.auth.getSession();
    if (session) return true;
    await new Promise((r) => setTimeout(r, 200));
  }
  return false;
}
ready().then((ok) => { (ok ? form : $("#invalid")).hidden = false; });

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const a = $("#pw").value, b = $("#pw2").value;
  if (a.length < 10) return show("Use at least 10 characters.");
  if (a !== b) return show("The passwords don't match.");
  btn.disabled = true; btn.textContent = "Saving…";
  const { error } = await db.auth.updateUser({ password: a, data: { must_change_password: false } });
  if (error) {
    btn.disabled = false; btn.textContent = "Save password";
    return show(/weak|easy to guess|pwned/i.test(error.message || "") ? "That password is too easy to guess. Try a longer, less common one."
      : /different from the old/i.test(error.message || "") ? "Choose a password you haven't used for this account before." : "We couldn't save the password. Please try again.");
  }
  try { await db.rpc("log_own_event", { p_action: "auth.password_changed" }); } catch { /* best effort */ }
  try { await db.auth.signOut({ scope: "others" }); } catch { /* best effort: ends sessions on other devices */ }
  const p = await loadProfile();
  show("Password saved. Taking you to your account…", "ok");
  setTimeout(() => location.replace(p ? homeFor(p.role) : "/login.html"), 900);
});
