// Cloudflare Turnstile, loaded only when CONFIG.CAPTCHA_SITE_KEY is set. Supabase verifies the token server-side.
// When Supabase captcha protection is ON, EVERY password sign-in, sign-up and reset request needs a token,
// so the login and order pages both use this helper.
import { CONFIG } from "./config.js";

export const captchaOn = () => !!CONFIG.CAPTCHA_SITE_KEY;
let loading;
const loadScript = () => (loading ||= new Promise((resolve, reject) => {
  const s = document.createElement("script");
  s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"; s.async = true;
  s.onload = resolve; s.onerror = () => { loading = null; reject(new Error("captcha script blocked")); };
  document.head.append(s);
}));

/** Draws the widget into `el`. Returns null when captcha is off. `token()` is "" until the visitor passes. */
export async function mountCaptcha(el) {
  if (!captchaOn() || !el) return null;
  el.hidden = false;
  await loadScript();
  let token = "";
  const id = window.turnstile.render(el, {
    sitekey: CONFIG.CAPTCHA_SITE_KEY, theme: "dark",
    callback: (t) => { token = t; }, "expired-callback": () => { token = ""; }, "error-callback": () => { token = ""; },
  });
  return { token: () => token, reset() { token = ""; try { window.turnstile.reset(id); } catch { /* widget gone */ } } };
}
