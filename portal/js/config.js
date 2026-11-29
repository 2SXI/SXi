// Public configuration. The anon key is MEANT to be public — Row Level Security in the
// database is what protects each client's data. NEVER put the service-role key here.
export const CONFIG = {
  SUPABASE_URL: "https://dzaixitbwxolbuwaowgh.supabase.co",
  SUPABASE_ANON_KEY: "sb_publishable_S5qs22C_4Q7Qaaucwtn1ag_plR8NIE6",
  // Where "Open Webmail" points once SXI's mail platform exists (e.g. https://mail.sxidigital.com). Empty = button disabled.
  WEBMAIL_URL: "",
  // Cloudflare Turnstile SITE key (public). Leave empty until you also switch captcha on in Supabase (see README, "Captcha").
  CAPTCHA_SITE_KEY: "",
  SUPPORT_WHATSAPP: "https://wa.me/263781053299",
};
