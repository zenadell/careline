// CareLine test console. Developer tool for exercising the backend from a browser.
// Security: every piece of data is rendered with textContent (never innerHTML), and
// every change sends the CSRF header. Session lives in an httpOnly cookie.
"use strict";

const $ = (sel) => document.querySelector(sel);
const main = $("#main");
let me = null;
let ref = null;

// ---------- tiny DOM helper -----------------------------------------------------
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const pill = (level) => h("span", { class: `pill ${["red", "amber", "green"].includes(level) ? level : "grey"}` }, level || "-");
const fmt = (d) => (d ? new Date(d).toLocaleString() : "-");
const day = (d) => (d ? new Date(d).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" }) : "-");

function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = err ? "err" : "";
  t.style.display = "block";
  clearTimeout(toast.t);
  toast.t = setTimeout(() => (t.style.display = "none"), 4000);
}

// ---------- API ------------------------------------------------------------------
function csrf(path) {
  const m = document.cookie.match(path.startsWith("/api/v1/mother/") ? /(?:^|; )careline_mother_csrf=([^;]+)/ : /(?:^|; )careline_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}
async function api(path, opts = {}) {
  const method = opts.method || (opts.body ? "POST" : "GET");
  const headers = { "Content-Type": "application/json" };
  if (method !== "GET") headers["X-CSRF-Token"] = csrf(path);
  const r = await fetch(path, { method, headers, credentials: "same-origin",
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = null;
  try { data = await r.json(); } catch { /* empty */ }
  if (!r.ok) {
    let msg = (data && data.detail) || r.statusText;
    if (data && data.errors) msg += ": " + data.errors.map((e) => `${e.field} ${e.message}`).join("; ");
    const err = new Error(msg);
    err.status = r.status;
    throw err;
  }
  return data;
}
const post = (path, body = {}) => api(path, { method: "POST", body });

function formData(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") out[el.name] = el.checked;
    else if (el.value !== "") out[el.name] = el.type === "number" ? Number(el.value) : el.value;
  }
  return out;
}
function field(label, name, attrs = {}) {
  return h("label", {}, label, h("input", { name, ...attrs }));
}
function select(label, name, options, value) {
  return h("label", {}, label, h("select", { name },
    options.map(([v, t]) => h("option", { value: v, selected: v === value }, t))));
}
function guard(fn) {
  return async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    const btn = e && e.submitter;
    if (btn) btn.disabled = true;
    try { await fn(e); } catch (err) {
      toast(err.message, true);
      if (err.status === 401) await boot();
    } finally { if (btn) btn.disabled = false; }
  };
}

// ---------- navigation -------------------------------------------------------------
const VIEWS = {};
let current = "";
function setNav(items) {
  const nav = $("#nav");
  nav.replaceChildren(...items.map(([key, label]) =>
    h("button", { class: key === current ? "on" : "", onclick: () => go(key) }, label)));
}
async function go(view, arg) {
  if (hangUp) hangUp();  // leaving the page ends an internet test call
  current = view;
  main.replaceChildren(h("p", { class: "muted" }, "Loading..."));
  renderChrome();
  try { await VIEWS[view](arg); } catch (err) {
    if (err.status === 401) return boot();
    main.replaceChildren(h("div", { class: "danger" }, err.message));
  }
}
function renderChrome() {
  const who = $("#who");
  if (!me) { setNav([]); who.replaceChildren(); return; }
  if (me.portal === "hospital") {
    setNav([["dashboard", "Dashboard"], ["patients", "Patients"], ["register", "Register patient"],
      ["followups", "Follow-ups"], ["calls", "Calls"], ["alerts", "Alert centre"], ["staff", "Staff"], ["audit", "Audit"]]);
  } else if (me.portal === "admin") {
    setNav([["adminStats", "Dashboard"], ["adminHospitals", "Hospitals"], ["adminUsers", "Users"],
      ["adminServices", "Services"], ["adminAudit", "Security & audit"]]);
  } else setNav([["motherHome", "My pregnancy"]]);
  const name = me.user ? `${me.user.full_name}${me.role ? " · " + me.role : ""}` : "Mother portal";
  who.replaceChildren(h("span", {}, name), h("button", { onclick: guard(logout) }, "Sign out"));
}
async function logout() {
  await post(me && me.portal === "mother" ? "/api/v1/mother/logout" : "/api/v1/auth/logout");
  me = null;
  boot();
}

// ---------- sign-in ------------------------------------------------------------------
async function boot() {
  try { me = await api("/api/v1/auth/me"); } catch { me = null; }
  if (!me) return showLogin("hospital");
  if (me.portal !== "mother" && !me.mfa_verified) return showMfa();
  if (me.user && me.user.must_change_password) return showChangePassword();
  if (me.portal === "hospital") { ref = await api("/api/v1/hospital/reference"); return go("dashboard"); }
  if (me.portal === "admin") return go("adminStats");
  return go("motherHome");
}

function showLogin(tab) {
  current = "";
  renderChrome();
  const tabs = h("div", { class: "tabs" },
    [["hospital", "Hospital staff"], ["admin", "Platform admin"], ["mother", "Mother"], ["registerHospital", "Register a facility"]]
      .map(([k, t]) => h("button", { class: k === tab ? "on" : "", onclick: () => showLogin(k) }, t)));
  let body;
  if (tab === "mother") body = motherLogin();
  else if (tab === "registerHospital") body = registerFacility();
  else {
    body = h("form", { onsubmit: guard(async (e) => {
      const d = formData(e.target);
      const out = await post("/api/v1/auth/login", { ...d, portal: tab });
      if (out.must_change_password) toast("Please set a new password.");
      await boot();
    }) },
    field("Email", "email", { type: "email", required: true, autocomplete: "username",
      value: tab === "admin" ? "admin@demo.careline.ng" : "nurse.abakpa@demo.careline.ng" }),
    field("Password", "password", { type: "password", required: true, autocomplete: "current-password" }),
    h("button", { class: "btn" }, "Sign in"),
    h("p", { class: "muted" }, "Demo password (seed data): CareLine-Demo-2026!  ·  Other demo staff: admin.abakpa@…, nurse.bodija@… (a different hospital)"));
  }
  main.replaceChildren(h("div", { class: "login card" }, h("h1", {}, "Sign in to CareLine"), tabs, body));
}

function showMfa() {
  const enrolled = me.user && me.user.mfa_enabled;
  const box = h("div", { class: "login card" }, h("h1", {}, "Two-step verification"));
  const form = h("form", { onsubmit: guard(async (e) => {
    const code = formData(e.target).code;
    await post(enrolled ? "/api/v1/auth/mfa/verify" : "/api/v1/auth/mfa/enable", { code });
    toast("Verified");
    await boot();
  }) }, field("6-digit code from your authenticator app", "code", { inputmode: "numeric", pattern: "\\d{6}", required: true, autocomplete: "one-time-code" }),
  h("button", { class: "btn" }, "Verify"));
  if (enrolled) box.append(form);
  else {
    box.append(h("p", {}, "Admins must use two-step verification. Set it up once:"));
    const setup = h("div", {});
    box.append(setup, form);
    post("/api/v1/auth/mfa/setup").then((s) => {
      setup.replaceChildren(h("div", { class: "note" },
        h("p", {}, "1. In Google Authenticator, Microsoft Authenticator or similar, add an account with this key:"),
        h("p", {}, h("code", {}, s.secret)),
        h("p", { class: "muted" }, "(or paste this setup link into a password manager: "), h("code", {}, s.otpauth_uri), h("p", {}, "2. Enter the 6-digit code it shows.")));
    }).catch((err) => toast(err.message, true));
  }
  box.append(h("button", { class: "btn ghost small", onclick: guard(logout) }, "Cancel"));
  main.replaceChildren(box);
}

function showChangePassword() {
  main.replaceChildren(h("div", { class: "login card" }, h("h1", {}, "Set a new password"),
    h("p", { class: "muted" }, "Your account has a temporary password. Choose your own (12+ characters, 3 of: lower, upper, number, symbol)."),
    h("form", { onsubmit: guard(async (e) => {
      await post("/api/v1/auth/password", formData(e.target));
      toast("Password changed");
      await boot();
    }) }, field("Current (temporary) password", "current_password", { type: "password", required: true }),
    field("New password", "new_password", { type: "password", required: true, minlength: 12, autocomplete: "new-password" }),
    h("button", { class: "btn" }, "Change password"))));
}

function registerFacility() {
  return h("form", { onsubmit: guard(async (e) => {
    const out = await post("/api/v1/hospitals/register", formData(e.target));
    main.replaceChildren(h("div", { class: "login card" }, h("h1", {}, "Registration received"), h("p", {}, out.message),
      h("button", { class: "btn", onclick: () => showLogin("admin") }, "Sign in as admin to approve it")));
  }) },
  field("Facility name", "name", { required: true }),
  select("Type", "facility_type", [["primary_health_centre", "Primary health centre"], ["general_hospital", "General hospital"],
    ["teaching_hospital", "Teaching hospital"], ["private_hospital", "Private hospital"], ["maternity_home", "Maternity home"], ["other", "Other"]]),
  field("Address", "address", { required: true }), h("div", { class: "row" }, field("State", "state", { required: true }), field("LGA", "lga")),
  h("div", { class: "row" }, field("Facility phone", "phone", { required: true }), field("Facility email", "email", { type: "email", required: true })),
  h("h2", {}, "Facility administrator"),
  field("Full name", "admin_full_name", { required: true }), field("Email", "admin_email", { type: "email", required: true }),
  field("Password (12+ chars)", "admin_password", { type: "password", required: true, minlength: 12 }),
  h("button", { class: "btn" }, "Submit for verification"));
}

function motherLogin() {
  const wrap = h("div", {});
  const step1 = h("form", { onsubmit: guard(async (e) => {
    const phone = formData(e.target).phone;
    const out = await post("/api/v1/mother/otp/request", { phone });
    const step2 = h("form", { onsubmit: guard(async (e2) => {
      await post("/api/v1/mother/otp/verify", { phone, code: formData(e2.target).code });
      me = { portal: "mother" };  // her sign-in is separate from the staff one
      go("motherHome");
    }) }, h("p", {}, out.message),
    out.dev_code ? h("div", { class: "warn" }, "Development mode: the code is ", h("b", {}, out.dev_code), " (in production it is only sent by SMS).") : null,
    field("6-digit code", "code", { inputmode: "numeric", pattern: "\\d{6}", required: true }), h("button", { class: "btn" }, "Sign in"));
    wrap.replaceChildren(step2);
  }) }, field("Your phone number", "phone", { required: true, value: "08000000001" }),
  h("button", { class: "btn" }, "Send me a code"),
  h("p", { class: "muted" }, "The mother portal is optional: every mother still gets CareLine calls without it."));
  wrap.append(step1);
  return wrap;
}

// ---------- hospital: dashboard -------------------------------------------------------
VIEWS.dashboard = async () => {
  const d = await api("/api/v1/hospital/dashboard");
  const red = d.open_alerts.red || 0, amber = d.open_alerts.amber || 0;
  main.replaceChildren(
    h("h1", {}, d.hospital.name),
    h("div", { class: "grid" },
      stat(red, "Red alerts open"), stat(amber, "Amber alerts open"), stat(d.patients_active, "Active patients"),
      stat(d.pregnancies_active, "Active pregnancies"), stat(d.follow_ups_due_today, "Follow-ups due today"), stat(d.calls_today, "Calls today")),
    h("h2", {}, "Alerts waiting for review"),
    alertTable(d.recent_alerts),
    h("p", { class: "muted" }, "This page refreshes every 15 seconds."));
  clearInterval(VIEWS.timer);
  VIEWS.timer = setInterval(() => { if (current === "dashboard") VIEWS.dashboard().catch(() => {}); }, 15000);
};
const stat = (n, label) => h("div", { class: "stat" }, h("b", {}, n ?? 0), h("span", {}, label));

// ---------- hospital: patients ---------------------------------------------------------
VIEWS.patients = async (q = "") => {
  const rows = await api(`/api/v1/hospital/patients?q=${encodeURIComponent(q)}`);
  const search = h("form", { class: "actions", onsubmit: (e) => { e.preventDefault(); go("patients", formData(e.target).q || ""); } },
    h("input", { name: "q", value: q, placeholder: "Search name, hospital number or phone" }), h("button", { class: "btn small" }, "Search"));
  main.replaceChildren(h("h1", {}, "Patients"), search, h("br"),
    rows.length ? h("table", {}, h("tr", {}, ["Hospital no.", "Name", "Phone", "Weeks", "EDD", "Status"].map((t) => h("th", {}, t))),
      rows.map((p) => h("tr", { class: "click", onclick: () => go("patient", p.id) },
        h("td", {}, p.hospital_number), h("td", {}, p.full_name), h("td", {}, p.phone),
        h("td", {}, p.gestational_weeks ?? "-"), h("td", {}, p.edd ? day(p.edd) : "-"), h("td", {}, p.pregnancy_status || p.status))))
      : h("p", { class: "muted" }, "No patients found."));
};

VIEWS.register = async () => {
  const lmpDefault = new Date(Date.now() - 24 * 7 * 864e5).toISOString().slice(0, 10);
  const form = h("form", { onsubmit: guard(async (e) => {
    const d = formData(e.target);
    const body = {
      hospital_number: d.hospital_number, full_name: d.full_name, phone: d.phone, language: d.language,
      address: d.address || "", landmark: d.landmark || "", lmp: d.lmp, date_of_birth: d.date_of_birth,
      gravida: d.gravida, parity: d.parity, auto_schedule_checkins: d.auto_schedule_checkins,
      consent: { data_processing: d.c_data, automated_calls: d.c_calls, sms: d.c_sms, call_recording: d.c_rec, method: d.c_method },
    };
    if (d.ec_name) body.emergency_contact = { name: d.ec_name, relationship: d.ec_rel || "", phone: d.ec_phone, language: d.ec_lang };
    const out = await post("/api/v1/hospital/patients", body);
    toast(`Registered. EDD ${day(out.edd)}, ${out.gestational_weeks} weeks, ${out.follow_ups_scheduled} check-in calls scheduled.`);
    go("patient", out.id);
  }) },
  h("div", { class: "row" }, field("Hospital number", "hospital_number", { required: true, value: "ABK/" + Math.floor(Math.random() * 9000 + 1000) }),
    field("Full name", "full_name", { required: true }), field("Phone", "phone", { required: true, placeholder: "0803 000 0000" })),
  h("div", { class: "row" }, select("Language", "language", [["pcm", "Pidgin"], ["en", "English"], ["yo", "Yoruba"], ["ha", "Hausa"], ["ig", "Igbo"]], "pcm"),
    field("Date of birth", "date_of_birth", { type: "date" }), field("Last menstrual period (LMP)", "lmp", { type: "date", required: true, value: lmpDefault })),
  h("div", { class: "row" }, field("Gravida", "gravida", { type: "number", min: 0, max: 30 }), field("Parity", "parity", { type: "number", min: 0, max: 30 })),
  h("div", { class: "row" }, field("Address", "address"), field("Landmark", "landmark", { placeholder: "e.g. opposite the Mobil filling station" })),
  h("h2", {}, "Emergency contact"),
  h("div", { class: "row" }, field("Name", "ec_name"), field("Relationship", "ec_rel", { placeholder: "husband, sister..." }),
    field("Phone", "ec_phone"), select("Language", "ec_lang", [["pcm", "Pidgin"], ["en", "English"], ["yo", "Yoruba"], ["ha", "Hausa"], ["ig", "Igbo"]], "pcm")),
  h("h2", {}, "Consent (ask the patient and record her answer)"),
  h("label", { class: "check" }, h("input", { type: "checkbox", name: "c_data", checked: true }), "Agrees to CareLine storing and processing her health information (required)"),
  h("label", { class: "check" }, h("input", { type: "checkbox", name: "c_calls", checked: true }), "Agrees to automated check-in calls from the AI assistant"),
  h("label", { class: "check" }, h("input", { type: "checkbox", name: "c_sms", checked: true }), "Agrees to SMS reminders"),
  h("label", { class: "check" }, h("input", { type: "checkbox", name: "c_rec" }), "Agrees to calls being recorded"),
  select("Consent given", "c_method", [["verbal", "Verbally"], ["written", "In writing"]], "verbal"),
  h("label", { class: "check" }, h("input", { type: "checkbox", name: "auto_schedule_checkins", checked: true }), "Schedule check-in calls automatically before each antenatal visit"),
  h("button", { class: "btn" }, "Register patient"));
  main.replaceChildren(h("h1", {}, "Register a pregnant patient"), h("div", { class: "card" }, form));
};

VIEWS.patient = async (id) => {
  const d = await api(`/api/v1/hospital/patients/${id}`);
  const p = d.patient, pg = d.pregnancies[0];
  const can = (perm) => ref.permissions.includes(perm);
  const sched = h("form", { class: "actions", onsubmit: guard(async (e) => {
    const t = formData(e.target).at;
    await post(`/api/v1/hospital/patients/${id}/follow-ups`, { scheduled_at: new Date(t).toISOString() });
    toast("Follow-up scheduled"); go("patient", id);
  }) }, h("input", { type: "datetime-local", name: "at", required: true }), h("button", { class: "btn small ghost" }, "Schedule follow-up call"));

  main.replaceChildren(
    h("h1", {}, p.full_name, " ", h("span", { class: "muted" }, p.hospital_number)),
    h("div", { class: "actions" },
      can("followups:write") ? h("button", { class: "btn", onclick: guard(async () => {
        await post(`/api/v1/hospital/patients/${id}/call-now`);
        toast("Calling now. With simulated telephony, answer it from the Calls page.");
        setTimeout(() => go("calls"), 1200);
      }) }, "Call now") : null,
      can("followups:write") ? sched : null),
    h("div", { class: "two" },
      h("div", { class: "card" }, h("h2", {}, "Details"),
        kv([["Phone", p.phone], ["Language", p.language], ["Address", p.address], ["Landmark", p.landmark], ["Status", p.status]]),
        h("h2", {}, "Emergency contact"),
        d.emergency_contacts.length ? kv(d.emergency_contacts.map((c) => [c.relationship || "Contact", `${c.name} · ${c.phone}`])) : h("p", { class: "muted" }, "None"),
        h("h2", {}, "Consent"),
        kv(Object.entries(d.consent).map(([k, v]) => [k.replace("_", " "), v ? "granted" : "not granted"])),
        can("patients:write") ? h("div", { class: "actions" },
          h("button", { class: "btn small ghost", onclick: guard(async () => {
            const granted = !d.consent.automated_calls;
            await post(`/api/v1/hospital/patients/${id}/consents`, { consent_type: "automated_calls", granted });
            toast(granted ? "Consent to calls recorded" : "Consent to calls withdrawn; pending calls cancelled"); go("patient", id);
          }) }, d.consent.automated_calls ? "Withdraw consent to calls" : "Record consent to calls")) : null),
      h("div", { class: "card" }, h("h2", {}, "Pregnancy"),
        pg ? kv([["Status", pg.status], ["LMP", day(pg.lmp)], ["EDD", day(pg.edd)], ["Weeks", pg.gestational_weeks ?? "-"],
          ["Gravida / parity", `${pg.gravida ?? "-"} / ${pg.parity ?? "-"}`], ["Delivered", pg.delivery_date ? day(pg.delivery_date) : "-"]]) : null,
        pg && pg.status === "active" && can("patients:write") ? h("form", { class: "actions", onsubmit: guard(async (e) => {
          await post(`/api/v1/hospital/patients/${id}/delivery`, { delivery_date: formData(e.target).date });
          toast("Delivery recorded: switched to postnatal checks"); go("patient", id);
        }) }, h("input", { type: "date", name: "date", required: true }), h("button", { class: "btn small ghost" }, "Record delivery")) : null,
        h("h2", {}, "Appointments"),
        table(["Visit", "Date", "Status"], d.appointments.map((a) => [`${a.kind.toUpperCase()} ${a.contact_number ?? ""}${a.gestational_week ? ` (wk ${a.gestational_week})` : ""}`, day(a.date), a.status])))),
    h("div", { class: "two" },
      h("div", { class: "card" }, h("h2", {}, "Follow-up calls"),
        table(["When", "Type", "Status", ""], d.follow_ups.map((f) => [fmt(f.scheduled_at), f.call_type, f.status + (f.last_error ? ` (${f.last_error})` : ""),
          f.status === "scheduled" && can("followups:write") ? h("button", { class: "btn small ghost", onclick: guard(async () => {
            await post(`/api/v1/hospital/follow-ups/${f.id}/cancel`); go("patient", id); }) }, "Cancel") : ""]))),
      h("div", { class: "card" }, h("h2", {}, "Timeline"),
        h("ul", { class: "timeline" }, d.timeline.map((t) => h("li", {},
          h("div", { class: "muted" }, fmt(t.at)), h("div", {}, t.text),
          t.call_id ? h("button", { class: "btn small ghost", onclick: () => go("call", t.call_id) }, "Open call") : null,
          t.alert_id ? h("button", { class: "btn small ghost", onclick: () => go("alert", t.alert_id) }, "Open alert") : null))))));
};

function kv(pairs) {
  return h("table", {}, pairs.map(([k, v]) => h("tr", {}, h("th", { style: null }, k), h("td", {}, v ?? "-"))));
}
function table(head, rows) {
  if (!rows.length) return h("p", { class: "muted" }, "None");
  return h("table", {}, h("tr", {}, head.map((t) => h("th", {}, t))), rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))));
}

// ---------- hospital: follow-ups and calls ----------------------------------------------
VIEWS.followups = async () => {
  const rows = await api("/api/v1/hospital/follow-ups");
  main.replaceChildren(h("h1", {}, "Follow-ups"),
    h("div", { class: "actions" }, h("button", { class: "btn small ghost", onclick: guard(async () => {
      const r = await post("/api/v1/dev/scheduler/run"); toast(`${r.dispatched} call(s) dispatched`); go("followups"); }) }, "Run scheduler now (dev)")),
    h("br"),
    table(["When", "Patient", "Type", "Status", "Reason"], rows.map((f) => [fmt(f.scheduled_at),
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); go("patient", f.patient_id); } }, f.patient_name), f.call_type,
      f.status + (f.last_error ? ` (${f.last_error})` : ""), f.reason])));
};

VIEWS.calls = async () => {
  const rows = await api("/api/v1/hospital/calls");
  main.replaceChildren(h("h1", {}, "Call centre"),
    h("p", { class: "muted" }, "Telephony is simulated in development: a ringing call waits here. Answer and talk to the AI with your microphone, or fill in a form."),
    ref.permissions.includes("followups:write") ? h("form", { class: "actions", onsubmit: guard(async (e) => {
      const phone = formData(e.target).phone;
      await talk("Emergency line", () => post("/api/v1/dev/calls/emergency", { caller_phone: phone }));
    }) }, h("input", { name: "phone", required: true, value: "+2348099999999", "aria-label": "Calling from" }), h("button", { class: "btn small" }, "Call the emergency line")) : null,
    table(["Created", "Patient", "Type", "Direction", "Status", ""], rows.map((c) => [fmt(c.created_at), c.patient_name || "Unregistered caller",
      c.call_type, c.direction, c.status,
      h("div", { class: "actions" },
        c.status === "ringing" && c.provider === "simulated" ? [h("button", { class: "btn small", onclick: guard(() => talk(`${c.call_type} call: ${c.patient_name}`, () => post(`/api/v1/dev/calls/${c.id}/answer`))) }, "Answer and talk"),
          h("button", { class: "btn small ghost", onclick: () => go("answer", c) }, "Answer with a form")] : null,
        h("button", { class: "btn small ghost", onclick: () => go("call", c.id) }, "Details"))])),
    h("p", { class: "muted" }, "This page refreshes every 4 seconds."));
  clearTimeout(VIEWS.callsTimer);
  VIEWS.callsTimer = setTimeout(() => { if (current === "calls") VIEWS.calls().catch(() => {}); }, 4000);
};

// ---------- internet test call: the browser stands in for the phone -------------------------
let hangUp = null;

/** On a weak network pieces of her voice come too late. Each time, a little more sound is kept in hand from then on. The same
 *  as frontend/src/components/mother/steadySound.ts. */
function steadySound() {
  const tracks = [];
  let delay = 0.2, before = 0; // seconds; made-up samples
  const apply = (t) => {
    if (t.receiver && "jitterBufferTarget" in t.receiver) t.receiver.jitterBufferTarget = delay * 1000;
    else t.setPlayoutDelay(delay);
  };
  const timer = setInterval(async () => {
    const stats = await Promise.all(tracks.map((t) => t.getReceiverStats().catch(() => undefined)));
    const madeUp = stats.reduce((n, s) => n + ((s && s.concealedSamples) || 0) - ((s && s.silentConcealedSamples) || 0), 0);
    if (madeUp - before > 2000 && delay < 1.5) { delay = Math.min(1.5, delay + 0.3); tracks.forEach(apply); }
    before = madeUp;
  }, 1000);
  return { add: (t) => { tracks.push(t); apply(t); }, stop: () => clearInterval(timer) };
}

async function talk(title, getPass) {
  if (hangUp) await hangUp();
  // Ask for the microphone first: without it, the call must not be answered.
  try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop()); }
  catch { throw new Error("Allow the microphone for this page, then try again."); }
  const pass = await getPass();
  const { Room, RoomEvent, Track } = window.LivekitClient;
  const room = new Room();
  const status = h("p", { class: "muted", role: "status" }, "Connecting…");
  const lines = h("div", { class: "card", "aria-live": "polite" });
  const audio = h("div");
  const mute = h("button", { class: "btn small ghost", onclick: guard(async () => {
    const on = room.localParticipant.isMicrophoneEnabled;
    await room.localParticipant.setMicrophoneEnabled(!on);
    mute.textContent = on ? "Unmute" : "Mute";
  }) }, "Mute");
  let ended = false;
  const finish = (text) => {
    if (ended) return;
    ended = true; hangUp = null; clearTimeout(noAgent);
    status.textContent = text;
    mute.remove(); end.textContent = "Back to calls"; end.onclick = () => go("calls");
  };
  hangUp = async () => { finish("You hung up. The result is on the Calls page."); await room.disconnect(); };
  const end = h("button", { class: "btn small" }, "Hang up");
  end.onclick = () => hangUp && hangUp();
  const noAgent = setTimeout(() => {
    status.textContent = "The AI agent has not joined. Check in the admin portal, under Call settings, where it should run.";
  }, 35000);  // on LiveKit's server it may have to wake up first
  room.on(RoomEvent.ParticipantConnected, () => { clearTimeout(noAgent); if (!ended) status.textContent = "Connected. Speak as the patient; headphones help."; });
  const steady = steadySound();
  room.on(RoomEvent.TrackSubscribed, (track) => {
    if (track.kind === Track.Kind.Audio) { steady.add(track); audio.append(track.attach()); }
  });
  room.on(RoomEvent.Disconnected, steady.stop);
  room.on(RoomEvent.Disconnected, () => finish("The call has ended. The result is on the Calls page."));
  // Live captions. Each speech segment is one line that grows as the words arrive.
  room.registerTextStreamHandler("lk.transcription", async (reader, from) => {
    const id = `${from.identity}|${(reader.info.attributes || {})["lk.segment_id"] || reader.info.id}`;
    let line = [...lines.children].find((el) => el.dataset.id === id);
    if (!line) {
      line = h("p", {}, h("b", {}, from.identity === room.localParticipant.identity ? "You: " : "CareLine: "), h("span"));
      line.dataset.id = id; lines.append(line);
    }
    let text = "";
    for await (const chunk of reader) { text += chunk; line.lastChild.textContent = text; }
  });
  current = "talk";
  main.replaceChildren(h("h1", {}, title), status, h("div", { class: "actions" }, mute, end), h("br"), lines, audio);
  try {
    await room.connect(pass.url, pass.token);
    if (room.remoteParticipants.size === 0) status.textContent = "Ringing… the AI is joining.";
    await room.localParticipant.setMicrophoneEnabled(true);
  } catch (err) { finish("Could not connect the call."); throw err; }
}

VIEWS.answer = async (c) => {
  const codes = Object.entries(ref.symptom_codes);
  const form = h("form", { onsubmit: guard(async (e) => {
    const d = formData(e.target);
    const symptoms = codes.filter(([code]) => d[`s_${code}`]).map(([code]) => ({
      code, present: true, confidence: Number(d[`c_${code}`]), patient_words: "" }));
    const out = await post(`/api/v1/dev/calls/${c.id}/simulate`, { symptoms, location: d.location || "", summary: d.summary || "", outcome: d.outcome });
    const r = out.result;
    toast(r ? `Rules engine: ${r.level.toUpperCase()}${r.alerts_sent.length ? " · alerts: " + r.alerts_sent.join(", ") : ""}` : "Call recorded");
    go(r && r.level !== "green" ? "alerts" : "calls");
  }) },
  h("div", { class: "note" }, "You are playing the patient's side of the call. Tick what she reports. Confidence is how sure the AI was about what she meant; below 0.6 the rules engine asks for human review instead of deciding."),
  h("div", { class: "symptoms" }, codes.map(([code, label]) => h("div", { class: "s" },
    h("input", { type: "checkbox", name: `s_${code}`, id: `s_${code}` }), h("label", { for: `s_${code}`, class: "check" }, label),
    h("select", { name: `c_${code}`, title: "AI confidence" }, ["0.9", "0.7", "0.5", "0.3"].map((v) => h("option", { value: v }, v)))))),
  field("Where she is (optional)", "location", { placeholder: "e.g. near the Mobil filling station, Abakpa" }),
  h("label", {}, "Call summary for the nurse", h("textarea", { name: "summary", rows: 2 })),
  select("Outcome", "outcome", [["completed", "Answered and completed"], ["no_answer", "No answer"], ["failed", "Failed"]], "completed"),
  h("button", { class: "btn" }, "Finish call"));
  main.replaceChildren(h("h1", {}, `Answer ${c.call_type} call: ${c.patient_name || "unregistered caller"}`), h("div", { class: "card" }, form));
};

VIEWS.call = async (id) => {
  const c = await api(`/api/v1/hospital/calls/${id}`);
  main.replaceChildren(h("h1", {}, `Call: ${c.patient_name || "Unregistered caller"}`),
    h("div", { class: "two" },
      h("div", { class: "card" }, kv([["Type", c.call_type], ["Direction", c.direction], ["Status", c.status], ["Provider", c.provider],
        ["Started", fmt(c.started_at)], ["Ended", fmt(c.ended_at)], ["Location", c.location], ["Matches registered home", c.location_matched === null ? "-" : c.location_matched ? "yes" : "no"]]),
        h("h2", {}, "Summary"), h("p", {}, c.summary || "-")),
      h("div", { class: "card" }, h("h2", {}, "Rules engine"),
        c.assessments.length ? c.assessments.map((a) => h("div", {}, pill(a.level), " ", h("span", { class: "muted" }, `${fmt(a.at)} · ${a.rules_version}`),
          h("ul", {}, a.explanation.map((x) => h("li", {}, x))))) : h("p", { class: "muted" }, "No assessment"),
        h("h2", {}, "Reported symptoms"),
        table(["Symptom", "Present", "Confidence", "Her words"], c.symptoms.map((s) => [ref.symptom_codes[s.code] || s.code, s.present ? "yes" : "no", s.confidence, s.patient_words || ""])))),
    h("div", { class: "card" }, h("h2", {}, "Transcript"),
      c.transcript.length ? c.transcript.map((t) => h("p", {}, h("b", {}, t.role + ": "), t.text)) : h("p", { class: "muted" }, "None")));
};

// ---------- hospital: alerts -------------------------------------------------------------
function alertTable(rows) {
  if (!rows.length) return h("p", { class: "muted" }, "No alerts. 🎉");
  return h("table", {}, h("tr", {}, ["", "Patient", "Why", "Status", "Raised"].map((t) => h("th", {}, t))),
    rows.map((a) => h("tr", { class: "click", onclick: () => go("alert", a.id) },
      h("td", {}, pill(a.severity)), h("td", {}, a.patient_name || "Unregistered caller"), h("td", {}, a.explanation.join(" ")),
      h("td", {}, a.status), h("td", {}, fmt(a.created_at)))));
}
VIEWS.alerts = async (status = "active") => {
  const rows = await api(`/api/v1/hospital/alerts?status=${status}`);
  main.replaceChildren(h("h1", {}, "Clinical alert centre"),
    h("div", { class: "tabs" }, [["active", "Needs action"], ["resolved", "Resolved"], ["all", "All"]].map(([k, t]) =>
      h("button", { class: k === status ? "on" : "", onclick: () => go("alerts", k) }, t))),
    alertTable(rows));
};
VIEWS.alert = async (id) => {
  const a = await api(`/api/v1/hospital/alerts/${id}`);
  const can = ref.permissions.includes("alerts:act");
  const staff = await api("/api/v1/hospital/staff");
  main.replaceChildren(
    h("h1", {}, pill(a.severity), " ", a.patient ? a.patient.full_name : "Unregistered caller"),
    h("div", { class: a.severity === "red" ? "danger" : "warn" }, h("b", {}, "Why this alert was raised: "), a.explanation.join(" "),
      a.assessment ? h("div", { class: "muted" }, `Rules ${a.assessment.rules_version} · matched: ${a.assessment.matched_rules.join(", ")}`) : null),
    h("br"),
    h("div", { class: "two" },
      h("div", { class: "card" }, h("h2", {}, "Patient"),
        a.patient ? kv([["Hospital no.", a.patient.hospital_number], ["Phone", a.patient.phone], ["Address", a.patient.address], ["Landmark", a.patient.landmark]]) : kv([["Caller", a.call ? a.call.caller_phone : "-"]]),
        a.emergency_contact ? h("div", {}, h("h2", {}, "Emergency contact"), kv([[a.emergency_contact.relationship, `${a.emergency_contact.name} · ${a.emergency_contact.phone}`]])) : null,
        !a.call && a.request_reason ? h("p", {}, h("b", {}, "She wrote: "), a.request_reason) : null,
        a.call ? h("h2", {}, "From the call") : null, a.call ? kv([["Summary", a.call.summary], ["Location given", a.call.location], ["Matches home", a.call.location_matched === null ? "-" : a.call.location_matched ? "yes" : "no"]]) : null,
        a.call ? h("button", { class: "btn small ghost", onclick: () => go("call", a.call.id) }, "Open call") : null,
        a.patient ? h("button", { class: "btn small ghost", onclick: () => go("patient", a.patient.id) }, "Open patient") : null),
      h("div", { class: "card" }, h("h2", {}, "Case"),
        kv([["Status", a.status], ["Raised", fmt(a.created_at)], ["Acknowledged", fmt(a.acknowledged_at)], ["Resolved", fmt(a.resolved_at)],
          ["Assigned to", (staff.find((s) => s.user_id === a.assigned_to) || {}).full_name || "-"], ["Action", a.resolution_action || "-"], ["Note", a.resolution_note || "-"]]),
        h("h2", {}, "Notifications"), table(["Channel", "To", "Status"], a.notifications.map((n) => [n.channel, n.recipient, n.status])),
        can && a.status === "open" ? h("button", { class: "btn", onclick: guard(async () => {
          await post(`/api/v1/hospital/alerts/${id}/acknowledge`); toast("Acknowledged"); go("alert", id); }) }, "Acknowledge: I'm handling this") : null,
        can && a.status !== "resolved" ? h("form", { onsubmit: guard(async (e) => {
          await post(`/api/v1/hospital/alerts/${id}/resolve`, formData(e.target)); toast("Case resolved and documented"); go("alerts"); }) },
          h("h2", {}, "Document and resolve"),
          select("Action taken", "action", ref.resolution_actions.map((x) => [x, x.replaceAll("_", " ")]), "advised_clinic_visit"),
          h("label", {}, "Note (what you did, what happens next)", h("textarea", { name: "note", rows: 3, required: true, minlength: 5 })),
          h("button", { class: "btn" }, "Resolve case")) : null)));
};

// ---------- hospital: staff and audit ------------------------------------------------------
VIEWS.staff = async () => {
  const rows = await api("/api/v1/hospital/staff");
  const canManage = ref.permissions.includes("staff:manage");
  main.replaceChildren(h("h1", {}, "Staff"),
    table(["Name", "Email", "Role", "Active", "MFA", ""], rows.map((s) => [s.full_name, s.email || "-", s.role, s.is_active ? "yes" : "no", s.mfa_enabled ? "on" : "off",
      canManage && s.user_id !== me.user.id ? h("button", { class: "btn small ghost", onclick: guard(async () => {
        await api(`/api/v1/hospital/staff/${s.user_id}`, { method: "PATCH", body: { is_active: !s.is_active } }); go("staff"); }) }, s.is_active ? "Deactivate" : "Reactivate") : ""])),
    canManage ? h("div", { class: "card" }, h("h2", {}, "Add staff member"), h("form", { onsubmit: guard(async (e) => {
      const out = await post("/api/v1/hospital/staff", formData(e.target));
      main.append(h("div", { class: "note" }, out.note, out.temporary_password ? h("p", {}, "Temporary password: ", h("code", {}, out.temporary_password)) : null));
    }) }, h("div", { class: "row" }, field("Full name", "full_name", { required: true }), field("Email", "email", { type: "email", required: true }),
      select("Role", "role", [["nurse", "Nurse"], ["clinician", "Clinician"], ["viewer", "Viewer (read only)"], ["hospital_admin", "Facility admin"]], "nurse")),
    h("button", { class: "btn" }, "Add"))) : h("p", { class: "muted" }, "Only facility admins can add staff."));
};
VIEWS.audit = async () => {
  if (!ref.permissions.includes("audit:read")) { main.replaceChildren(h("h1", {}, "Audit"), h("p", { class: "muted" }, "Only facility admins can view the audit trail.")); return; }
  const rows = await api("/api/v1/hospital/audit");
  main.replaceChildren(h("h1", {}, "Facility audit trail"), auditTable(rows));
};
function auditTable(rows) {
  return table(["When", "Who", "Action", "Entity", "Details"], rows.map((r) => [fmt(r.at), `${r.actor_type} ${String(r.actor_id).slice(0, 8)}`, r.action,
    `${r.entity_type} ${String(r.entity_id).slice(0, 8)}`, JSON.stringify(r.details)]));
}

// ---------- admin ---------------------------------------------------------------------------
VIEWS.adminStats = async () => {
  const s = await api("/api/v1/admin/stats");
  const hs = s.hospitals || {}, al = s.alerts || {};
  const sum = (o) => Object.values(o || {}).reduce((a, b) => a + b, 0);
  main.replaceChildren(h("h1", {}, "Platform overview"),
    h("p", { class: "muted" }, "De-identified counts only. Admins have no access to identifiable patient records."),
    h("div", { class: "grid" }, stat(hs.approved || 0, "Approved facilities"), stat(hs.pending || 0, "Awaiting verification"),
      stat(s.patients_active, "Active patients"), stat(s.pregnancies_active, "Active pregnancies"), stat(s.calls_last_24h, "Calls (24 h)"),
      stat((al["red:open"] || 0) + (al["red:acknowledged"] || 0), "Red alerts unresolved"),
      stat(s.median_minutes_to_ack === null ? "-" : Math.round(s.median_minutes_to_ack), "Median minutes to acknowledge"), stat(sum(s.calls), "Calls (all time)")));
};
VIEWS.adminHospitals = async () => {
  const rows = await api("/api/v1/admin/hospitals");
  const act = (hid, a) => guard(async () => { await post(`/api/v1/admin/hospitals/${hid}/${a}`); toast(`Hospital ${a}d`); go("adminHospitals"); });
  main.replaceChildren(h("h1", {}, "Hospitals"),
    table(["Name", "State", "Status", "Patients", "Open alerts", "Calls", ""], rows.map((x) => [x.name, `${x.state}${x.lga ? " / " + x.lga : ""}`, x.status,
      x.patients, x.open_alerts, x.calls, h("div", { class: "actions" },
        x.status === "pending" ? [h("button", { class: "btn small", onclick: act(x.id, "approve") }, "Approve"), h("button", { class: "btn small ghost", onclick: act(x.id, "reject") }, "Reject")] : null,
        x.status === "approved" ? h("button", { class: "btn small ghost", onclick: act(x.id, "suspend") }, "Suspend") : null,
        x.status === "suspended" ? h("button", { class: "btn small", onclick: act(x.id, "reinstate") }, "Reinstate") : null)])));
};
VIEWS.adminUsers = async () => {
  const rows = await api("/api/v1/admin/users");
  const act = (uid, a) => guard(async () => { await post(`/api/v1/admin/users/${uid}/${a}`); toast(`User ${a}d`); go("adminUsers"); });
  main.replaceChildren(h("h1", {}, "Users"),
    table(["Name", "Email", "Kind", "Facilities", "MFA", "Status", ""], rows.map((u) => [u.full_name, u.email, u.kind,
      u.memberships.map((m) => `${m.hospital} (${m.role})`).join(", ") || "-", u.mfa_enabled ? "on" : "off",
      u.locked ? "locked" : u.is_active ? "active" : "disabled",
      u.id === me.user.id ? "" : h("div", { class: "actions" },
        u.locked ? h("button", { class: "btn small ghost", onclick: act(u.id, "unlock") }, "Unlock") : null,
        h("button", { class: "btn small ghost", onclick: act(u.id, u.is_active ? "disable" : "enable") }, u.is_active ? "Disable" : "Enable"))])));
};
VIEWS.adminServices = async () => {
  const s = await api("/api/v1/admin/services");
  main.replaceChildren(h("h1", {}, "Telephony and AI services"),
    h("div", { class: "card" }, kv([["Database", s.database.ok ? "OK" : "DOWN"], ["Telephony provider", s.telephony.provider],
      ["Telephony configured", s.telephony.configured ? "yes" : "no"], ["Calls by status", JSON.stringify(s.telephony.calls)],
      ["Scheduler", `${s.scheduler.enabled ? "running" : "off"} · last run ${fmt(s.scheduler.last_run)} · dispatched ${s.scheduler.dispatched}${s.scheduler.last_error ? " · error " + s.scheduler.last_error : ""}`],
      ["Voice agent", `${s.voice_agent.name} · service token ${s.voice_agent.service_token_set ? "set" : "missing"}`],
      ["Rules engine", s.rules_engine.version]])));
};
VIEWS.adminAudit = async () => {
  const [rows, v] = await Promise.all([api("/api/v1/admin/audit?limit=200"), api("/api/v1/admin/audit/verify")]);
  main.replaceChildren(h("h1", {}, "Security and audit"),
    h("div", { class: v.ok ? "note" : "danger" }, v.ok ? `Audit chain verified: all ${v.entries} entries intact.` : `AUDIT CHAIN BROKEN at entry ${v.broken_at_id}: the log was altered.`),
    h("br"), auditTable(rows));
};

// ---------- mother ------------------------------------------------------------------------------
VIEWS.motherHome = async () => {
  const d = await api("/api/v1/mother/me");
  main.replaceChildren(...d.records.map((r) => h("div", {},
    h("h1", {}, `Hello ${r.first_name}`),
    r.pregnancies.filter((p) => p.status === "active").map((p) => h("div", { class: "card" },
      h("h2", {}, `You are about ${p.weeks} weeks pregnant (trimester ${p.trimester})`),
      h("p", {}, `Your baby is due around ${day(p.edd)}.`))),
    r.pregnancies.filter((p) => p.status === "delivered").map((p) => h("div", { class: "card" }, h("h2", {}, `Congratulations: baby born ${day(p.delivery_date)}`),
      h("p", {}, "CareLine will call to check on you and your baby."))),
    h("div", { class: "card" }, h("h2", {}, "Your next clinic visits"),
      table(["Date", "Visit"], r.upcoming_appointments.map((a) => [day(a.date), `${a.kind === "anc" ? "Antenatal" : "Postnatal"} visit ${a.contact_number ?? ""}`]))),
    h("div", { class: "card" }, h("h2", {}, "Your CareLine calls"), table(["Date", "What happened"], r.calls.map((c) => [fmt(c.date), c.summary]))),
    h("div", { class: "card" }, h("h2", {}, "Your clinic"), kv([["Name", r.facility.name], ["Address", r.facility.address], ["Phone", r.facility.phone]])))),
  h("div", { class: "danger" }, h("h2", {}, "Emergency"), d.emergency_guidance.map((g) => h("p", {}, g))));
};

boot();
