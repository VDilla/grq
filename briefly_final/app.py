"""
Briefly - Streamlit front end.   Run:  streamlit run app.py

All data goes through `backend.py` (see its docstring). This file contains UI only.
"""
from __future__ import annotations

import base64
import html
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

from backend import Assignment, BackendError, PasswordRequired, SessionExpired, default_bars, get_backend
from pdfgen import make_pdf
from theme import css

st.set_page_config(page_title="Briefly - Assignment guide", page_icon="📝", layout="wide")
ss = st.session_state
ROOT = Path(__file__).parent
STEPS = [("Read", "Read your assignment"), ("Marking", "See what earns marks"), ("Plan", "Plan your time"),
         ("Ask", "Ask questions"), ("Review", "Review your work")]
NOTE = '<div class="note">I help you understand and plan. I never write your assignment for you.</div>'
PAL = ["#6b72e0", "#78d2c4", "#828aeb", "#5fd39a", "#c43d2f", "#828aeb", "#e0b400"]
ICON = {"met": "✓", "part": "!", "miss": "✕"}
LBL = {"met": "Met", "part": "Partly met", "miss": "Missing"}
FAQ = [
    ("How do I upload my assignment brief?", "Open the assignment and go to Step 1, Read. Use the upload box. PDF and Word files both work, and you can change the file later."),
    ("How do I add my marking rubric?", "In Step 2, pick Separate file and upload the rubric. If the marking criteria are written inside the brief, pick Inside my brief instead, so you only need one file."),
    ("What is the difference between a separate rubric and one inside the brief?", "A separate rubric is its own file. When the criteria are inside the brief, Briefly reads them from the brief, so there is nothing extra to upload."),
    ("How do I make a study plan?", "In Step 3, enter the due date, how many hours you can spare each week and the size of the task, then press Make my plan."),
    ("Can I download my plan?", "Yes. After making a plan, press PDF to save it, or Sticky note to see a short version on screen."),
    ("How do I change a due date or move a stage?", "Change the date or hours in Step 3 and press Make my plan again. You can also press Move later on a stage to shift it. Change my plan starts again from the beginning."),
    ("How does voice input work when I ask questions?", "In Step 4, open Ask with your voice, record your question and stop. Your browser may ask for microphone permission the first time."),
    ("How do I check my final work?", "In Step 5, upload your finished file or paste the text, then press Check my assignment. You get a match score, what is met, partly met or missing, and what to change first."),
    ("What do the colours on the progress percentages mean?", "Red means 0 to 35 percent, yellow means 36 to 70 percent, and green means 71 to 100 percent."),
    ("How do I rename or delete an assignment?", "Open My assignments in the sidebar. Use the pencil icon to rename or the bin icon to delete. Deleting asks you to confirm first and cannot be undone."),
]


# ------------------------------------------------------------------ small helpers
def E(s) -> str: return html.escape(str(s), quote=True)
def H(s: str): st.markdown("".join(x.strip() for x in s.splitlines()), unsafe_allow_html=True)
def col(p: int) -> str: return "#c43d2f" if p <= 35 else "#e0b400" if p <= 70 else "#2f9e5b"
def ini(n: str) -> str: return "".join(w[0] for w in n.split())[:2].upper() or "?"
def fmt(d: date) -> str: return f"{d.day} {d:%b}"
def flash(msg: str): ss.flash = msg
def tag(t: str, ok=False) -> str: return f'<span class="tag">{t}</span>'


def cur() -> Assignment:
    return next((a for a in ss.A if a.id == ss.cur), ss.A[0])


def put(a: Assignment): ss.A = [a if x.id == a.id else x for x in ss.A]


def call(fn, *args, msg: str | None = None, **kw):
    """Run a backend method. Shows a spinner, turns BackendError into a toast, stores returned Assignments."""
    try:
        if msg:
            with st.spinner(msg):
                res = fn(*args, **kw)
        else:
            res = fn(*args, **kw)
    except SessionExpired as e:
        st.toast(f"🔒 {e}")
        ss.authed, ss.view, ss.loaded = False, "out", False
        st.rerun()
    except BackendError as e:
        st.toast(f"⚠️ {e}")
        return None
    if isinstance(res, Assignment):
        put(res)
    return True if res is None else res   # None is reserved for "failed"; success-without-value becomes True


# ------------------------------------------------------------------ callbacks
def nav(view: str): ss.view = view
def open_a(aid: str): ss.cur, ss.view = aid, "work"
def open_dlg(name: str, *args): ss.dlg = (name, args)
def toggle_hist(): ss.hist = not ss.hist
def toggle_sticky(): ss.sticky = not ss.sticky
def mark_read(): ss.nread |= {n["title"] for n in notifs()}
def set_step(i: int): call(ss.be.update_assignment, cur().id, step=i)
def go_next():
    a = cur()
    if a.step >= len(STEPS) - 1: flash("All done. Good luck with your assignment!")
    else: set_step(a.step + 1)
def toggle_open(aid: str, i: int):
    k = f"open_{aid}"; ss[k] = -1 if ss.get(k, 0) == i else i
def save_check(aid: str, i: int):
    a = next(x for x in ss.A if x.id == aid); c = list(a.checks); c[i] = ss[f"chk_{aid}_{i}"]
    call(ss.be.update_assignment, aid, checks=c)
def do_ask(aid: str, q: str): call(ss.be.ask, aid, q)
def save_setting(k: str):
    ss.profile["settings"][k] = ss[f"set_{k}"]; call(ss.be.save_settings, {k: ss[f"set_{k}"]}); flash("Setting saved")
def set_dark(d: bool):
    ss.dark = d; ss.profile["settings"]["dark"] = d; call(ss.be.save_settings, {"dark": d})
def shift_bar(aid: str, i: int):
    a = next(x for x in ss.A if x.id == aid); bars = [list(b) for b in (a.bars or default_bars(a.plan["stages"]))]
    orig = default_bars(a.plan["stages"])[i]; l, w = bars[i]
    l = min(100 - w, l + 6)
    if l >= 100 - w: l = orig[0]
    bars[i][0] = l; call(ss.be.update_assignment, aid, bars=bars)
def reset_plan(aid: str): call(ss.be.update_assignment, aid, plan=None, due="", hours="", bars=None)
def sign_in(email="", pw=""):
    try:
        res = ss.be.sign_in(email, pw)
    except PasswordRequired as e:
        ss.pw_needed_for = email.strip().lower()
        st.toast(f"🔑 {e}")
        return
    except BackendError as e:
        st.toast(f"⚠️ {e}")
        return
    if res:
        ss.pop("pw_needed_for", None)
        ss.authed, ss.view, ss.loaded = True, "home", False


# ------------------------------------------------------------------ state
def init():
    if "be" not in ss:
        try:
            ss.be = get_backend()
        except BackendError as e:
            st.error(f"⚠️ Startup error: {e}")
            st.stop()
        ss.authed = not ss.be.requires_login
        ss.update(view="home", cur=None, hist=True, nread=set(), sticky=False, dlg=None, flash=None, A=[], dark=False, loaded=False)
    if ss.authed and not ss.loaded:
        ss.A = ss.be.list_assignments() or [ss.be.create_assignment("My first assignment")]
        ss.cur = ss.A[0].id
        ss.profile = ss.be.get_profile()
        ss.dark = bool(ss.profile["settings"].get("dark"))
        ss.loaded = True


# ------------------------------------------------------------------ derived data
def prog(a: Assignment) -> dict:
    it = [("Brief", bool(a.brief_name)), ("Marking criteria", bool(a.brief_name if a.rubric_mode == "inc" else a.rubric_name)),
          ("Plan", bool(a.plan)), ("Questions asked", len(a.chat) > 0), ("Final check", bool(a.review))]
    done = sum(1 for _, ok in it if ok)
    idx = next((i for i, (_, ok) in enumerate(it) if not ok), None)
    nxt = ["Add the brief", "Add the marking criteria", "Make your plan", "Ask a question", "Check your final work"]
    return dict(it=it, done=done, pct=round(done / 5 * 100), next=nxt[idx] if idx is not None else "")


def plan_data(a: Assignment) -> dict:
    start_str = (a.plan or {}).get("start_date")
    today = date.fromisoformat(start_str) if start_str else date.today()
    due = date.fromisoformat(a.due) if a.due else today + timedelta(days=28)
    span = max(3, (due - today).days)
    stages, tot = a.plan["stages"], a.plan["total_hours"]
    bars = a.bars or default_bars(stages)
    rows = []
    for s, (l, w) in zip(stages, bars):
        rows.append({**s, "l": l, "w": w, "start": today + timedelta(days=l / 100 * span),
                     "end": today + timedelta(days=min(100, l + w) / 100 * span), "hours": max(1, round(tot * s["share"]))})
    weeks = max(1, span / 7)
    return dict(rows=rows, due=due, tot=tot, weeks=weeks, need=math.ceil(tot / weeks), sections=a.plan["sections"])


def events() -> list[tuple[date, str]]:
    out = []
    for a in ss.A:
        if a.due: out.append((date.fromisoformat(a.due), f"Due: {a.name}"))
        if a.plan: out += [(r["start"], f"{r['name']}: {a.name}") for r in plan_data(a)["rows"]]
    return out


def notifs() -> list[dict]:
    L, s, T = [], ss.profile["settings"], date.today()
    for a in ss.A:
        if a.due and s.get("remind"):
            d = (date.fromisoformat(a.due) - T).days
            if 0 <= d <= 3:
                L.append(dict(ic="⏰", title=f"{a.name} is due {'today' if d == 0 else 'tomorrow' if d == 1 else f'in {d} days'}", sub="Check your plan in Step 3."))
        if a.plan and s.get("plan"):
            p = prog(a)
            if p["pct"] < 100: L.append(dict(ic="🗓️", title=f"Next step for {a.name}: {p['next']}", sub=f"{p['done']} of 5 steps done so far."))
        if a.review and s.get("review"):
            L.append(dict(ic="✅", title=f"Final check ready for {a.name}", sub="Open Step 5 to see your match score."))
    if s.get("ann"):
        L.append(dict(ic="📣", title="New announcement from your lecturer", sub="Check the marking criteria before your next draft. (Sample)"))
    return L


# ------------------------------------------------------------------ svg / html pieces
def ring(p: int, size=110, r=44, sw=9) -> str:
    C = 2 * math.pi * r
    return (f'<div><svg viewBox="0 0 100 100" width="{size}" height="{size}" role="img" aria-label="{p}% complete">'
            f'<circle cx="50" cy="50" r="{r}" fill="none" stroke="var(--bar)" stroke-width="{sw}"/>'
            f'<circle class="ring" cx="50" cy="50" r="{r}" fill="none" stroke="{col(p)}" stroke-width="{sw}" stroke-linecap="round" '
            f'stroke-dasharray="{C * p / 100:.1f} {C:.1f}" transform="rotate(-90 50 50)"/>'
            f'<text x="50" y="56" text-anchor="middle" font-size="22" font-weight="700" fill="var(--ink)">{p}%</text></svg></div>')


def pie(crit: list) -> str:
    import math as m
    a0, r, cx, cy, paths = -m.pi / 2, 60, 70, 70, ""
    for i, x in enumerate(crit):
        ang = x["weight"] / 100 * 2 * m.pi; a1 = a0 + ang
        p1, p2 = (cx + r * m.cos(a0), cy + r * m.sin(a0)), (cx + r * m.cos(a1), cy + r * m.sin(a1))
        d = (f"M{cx} {cy - r}A{r} {r} 0 1 1 {cx - .01} {cy - r}Z" if len(crit) == 1
             else f"M{cx} {cy}L{p1[0]:.2f} {p1[1]:.2f}A{r} {r} 0 {1 if ang > m.pi else 0} 1 {p2[0]:.2f} {p2[1]:.2f}Z")
        paths += f'<path d="{d}" fill="{PAL[i % len(PAL)]}" stroke="var(--card)" stroke-width="2"><title>{E(x["name"])}: {x["weight"]}%</title></path>'
        a0 = a1
    leg = "".join(f'<li><i style="background:{PAL[i % len(PAL)]}"></i>{E(x["name"])} <b>{x["weight"]}%</b></li>' for i, x in enumerate(crit))
    return f'<div class="pie"><svg viewBox="0 0 140 140" width="140" height="140" role="img" aria-label="Pie chart of marking weights">{paths}</svg><ul class="lg2">{leg}</ul></div>'


def head(a: Assignment, n: int, title: str, sub: str):
    H(f'<p class="eyebrow">{E(a.name)} · Step {n} of {len(STEPS)}</p><h1>{title}</h1><p class="sub">{sub}</p>')


def card(inner: str, cls: str = ""): H(f'<div class="card {cls}">{inner}</div>')
PH = '<div class="ph"></div><div class="ph" style="width:60%"></div>'


def plan_lines(a: Assignment) -> list[str]:
    d = plan_data(a)
    L = [f"#Briefly study plan: {a.name}", f"Task: {a.plan.get('job', '')}", f"Due: {fmt(d['due'])}   Total: about {d['tot']} hours   About {d['need']} hours a week", ""]
    for i, r in enumerate(d["rows"], 1):
        L += [f"#{i}. {r['name']} ({fmt(r['start'])} to {fmt(r['end'])}, about {r['hours']} h)"]
        words, line = r["do"].split(), "What to do:"
        for w in words:
            if len(line) + len(w) + 1 > 88: L.append(line); line = w
            else: line += " " + w
        L += [line, f"Done when: {r['done']}", f"Marks link: {r['crit']}", ""]
    L.append("#Word targets")
    return L + [f"{n}: {w} words" for n, w in d["sections"]]


# ------------------------------------------------------------------ file widgets
def uploader(a: Assignment, kind: str, label: str):
    name = {"brief": a.brief_name, "rubric": a.rubric_name, "final": a.final_name}.get(kind)
    if name: H(f'<div class="okfile">✓ {E(name)} added</div>')
    f = st.file_uploader("Change file" if name else label, type=["pdf", "docx", "doc"], key=f"up_{kind}_{a.id}")
    if f is not None:
        sig, k = (f.name, f.size), f"seen_{kind}_{a.id}"
        if ss.get(k) != sig:
            ss[k] = sig
            call(ss.be.upload_document, a.id, kind, f.name, f.getvalue(), msg="Uploading…")
            st.rerun()


def paste_box(a: Assignment, kind: str, ph: str):
    with st.expander("or paste the text instead"):
        t = st.text_area(ph, key=f"pt_{kind}_{a.id}", height=120, placeholder=ph, label_visibility="collapsed")
        if st.button("Use this text", key=f"pb_{kind}_{a.id}"):
            if t.strip():
                call(ss.be.upload_document, a.id, kind, None, None, text=t, msg="Saving…"); st.rerun()
            else: st.toast("Paste some text first")


# ------------------------------------------------------------------ dialogs
@st.dialog("New assignment")
def dlg_new():
    st.caption("Each assignment keeps its own brief, marking guide and chat.")
    name = st.text_input("Assignment name", placeholder="For example, Biology lab report")
    f = st.file_uploader("Assignment brief (PDF or Word). You can also add it later.", type=["pdf", "docx", "doc"])
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True): st.rerun()
    if c2.button("Create and continue", type="primary", use_container_width=True):
        a = call(ss.be.create_assignment, name.strip() or f"Assignment {len(ss.A) + 1}", (f.name, f.getvalue()) if f else None, msg="Creating…")
        if a:
            ss.A.append(a); ss.cur, ss.view = a.id, "work"; flash("Created. Now read your assignment."); st.rerun()


@st.dialog("Rename assignment")
def dlg_rename(aid: str):
    a = next(x for x in ss.A if x.id == aid)
    v = st.text_input("Assignment name", value=a.name)
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True): st.rerun()
    if c2.button("Save", type="primary", use_container_width=True) and v.strip():
        call(ss.be.rename_assignment, aid, v.strip()); flash("Renamed"); st.rerun()


@st.dialog("Delete this assignment?")
def dlg_delete(aid: str):
    a = next(x for x in ss.A if x.id == aid)
    st.markdown(f"**{a.name}** will be removed, together with its brief, marking guide and chat. This cannot be undone.")
    c1, c2 = st.columns(2)
    if c1.button("Keep it", use_container_width=True): st.rerun()
    with c2:
        if st.button("Delete", key="danger", use_container_width=True):
            if call(ss.be.delete_assignment, aid, msg="Deleting…"):
                ss.A = [x for x in ss.A if x.id != aid]
                if not ss.A: ss.A = [ss.be.create_assignment("My first assignment")]
                if ss.cur == aid: ss.cur = ss.A[0].id
                flash(f"Deleted {a.name}"); st.rerun()


@st.dialog("Your profile")
def dlg_profile():
    name = st.text_input("Your name", value=ss.profile["name"])
    course = st.text_input("Course or class", value=ss.profile.get("course", ""), placeholder="For example, Business Year 2")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True): st.rerun()
    if c2.button("Save", type="primary", use_container_width=True):
        p = call(ss.be.save_profile, name, course)
        if p: ss.profile = p; flash("Profile saved"); st.rerun()


@st.dialog("Log out of Briefly?")
def dlg_logout():
    st.write("Your assignments stay saved. You can sign back in at any time.")
    c1, c2 = st.columns(2)
    if c1.button("Stay signed in", use_container_width=True): st.rerun()
    with c2:
        if st.button("Log out", key="danger", use_container_width=True):
            ss.be.sign_out(); ss.authed, ss.view = False, "out"; st.rerun()


@st.dialog("Change password")
def dlg_pw():
    old = st.text_input("Current password", type="password")
    new = st.text_input("New password", type="password")
    new2 = st.text_input("Repeat new password", type="password")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True): st.rerun()
    if c2.button("Save", type="primary", use_container_width=True):
        if new != new2: st.error("The new passwords do not match.")
        elif call(ss.be.change_password, old, new):
            flash("Password changed"); st.rerun()


DIALOGS = dict(new=dlg_new, rename=dlg_rename, delete=dlg_delete, profile=dlg_profile, logout=dlg_logout, pw=dlg_pw)


def show_dialog():
    d, ss.dlg = ss.dlg, None          # clear first so a closed dialog never re-opens on the next run
    if d: DIALOGS[d[0]](*d[1])


# ------------------------------------------------------------------ chrome
def sidebar():
    with st.sidebar:
        st.button("🏠  Overview", key="n_home", on_click=nav, args=("home",), type="primary" if ss.view == "home" else "secondary", use_container_width=True)
        st.button("＋  New assignment", key="n_new", on_click=open_dlg, args=("new",), use_container_width=True)
        st.button(f"📁  My assignments   {'▾' if ss.hist else '▸'}", key="n_hist", on_click=toggle_hist, use_container_width=True)
        if ss.hist:
            for a in ss.A:
                p = prog(a)
                c = st.columns([6, 1.3, 1.3], vertical_alignment="center")
                c[0].button(f"{a.name} · {p['pct']}%", key=f"as_{a.id}", on_click=open_a, args=(a.id,), help=f"{p['done']} of 5 steps",
                            type="primary" if a.id == ss.cur and ss.view == "work" else "secondary", use_container_width=True)
                c[1].button("✎", key=f"re_{a.id}", on_click=open_dlg, args=("rename", a.id), help="Rename")
                c[2].button("🗑", key=f"de_{a.id}", on_click=open_dlg, args=("delete", a.id), help="Delete")
        st.button("⚙️  Settings", key="n_set", on_click=nav, args=("settings",), type="primary" if ss.view == "settings" else "secondary", use_container_width=True)
        st.button("❓  Help", key="n_help", on_click=nav, args=("help",), type="primary" if ss.view == "help" else "secondary", use_container_width=True)



def header():
    c = st.columns([6, 1.2, 1.2], vertical_alignment="center")
    c[0].image(str(ROOT / "assets" / ("logo_dark.png" if ss.dark else "logo_light.png")), width=190)
    u = notifs(); unread = [n for n in u if n["title"] not in ss.nread]
    with c[1].popover(f"🔔 {len(unread)}" if unread else "🔔", use_container_width=True):
        st.markdown("**Notifications**")
        for n in u:
            new = "" if n["title"] in ss.nread else " new"
            H(f'<div class="nitem{new}"><span class="nic">{n["ic"]}</span><div><b>{E(n["title"])}</b><span class="sub">{E(n["sub"])}</span></div></div>')
        if not u: st.caption("No notifications right now.")
        if unread: st.button("Mark all read", key="mr", on_click=mark_read)
    with c[2]:
        with st.popover(f"👤 {ini(ss.profile['name'])}", use_container_width=True):
            H(f'<div class="pd-h"><b>{E(ss.profile["name"])}</b><span class="sub">{E(ss.profile.get("course") or "Add your course")}</span></div>')
            st.button("✎ Edit profile", key="ep", on_click=open_dlg, args=("profile",), use_container_width=True)
            st.button("⎋ Log out", key="lo", on_click=open_dlg, args=("logout",), use_container_width=True)


def footer():
    a = cur()
    sumtxt = (f"{a.name}. Brief: {'added' if a.brief_name else 'not added yet'}. Marking criteria: "
              f"{'inside the brief' if a.rubric_mode == 'inc' else ('separate file added' if a.rubric_name else 'not added yet')}. "
              f"Due: {fmt(date.fromisoformat(a.due)) if a.due else 'not set'}. Step {a.step + 1} of {len(STEPS)}: {STEPS[a.step][1]}.")
    st.divider()
    c = st.columns([3, 4, 2])
    c[0].image(str(ROOT / "assets" / ("logo_dark.png" if ss.dark else "logo_light.png")), width=160)
    c[0].caption("Understand the assignment before you start. Your work stays yours.")
    c[1].markdown("**ASSIGNMENT SUMMARY**"); c[1].caption(sumtxt)
    c[2].markdown("**HELP**")
    c[2].button("How Briefly works", key="f1", on_click=nav, args=("help",)); c[2].button("Get help", key="f2", on_click=nav, args=("help",))
    st.caption("© 2026 Code Masters. All rights reserved. A learning-support platform. Briefly helps students understand assignments. It does not complete academic work for submission.")


# ------------------------------------------------------------------ overview / progress / settings / help
def home_view():
    L = [(a, prog(a)) for a in ss.A]
    tot = round(sum(p["pct"] for _, p in L) / len(L))
    pend = [x for x in L if x[1]["pct"] < 100]
    items, done = sum(5 - p["done"] for _, p in L), len(L) - len(pend)
    now = datetime.now(); greet = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"
    H(f'<p class="eyebrow">{now:%A} {now.day} {now:%B}</p><h1>{greet}, {E(ss.profile["name"])}.</h1><p class="sub">Welcome to Briefly. Here is where all your assignments stand today.</p>')
    l, r = st.columns([2, 3])
    with l:
        card(f'<div class="ringw">{ring(tot, 120)}<div><h3 style="margin:0 0 6px">Overall progress</h3><p class="sub">Across {len(L)} assignment{"" if len(L) == 1 else "s"}</p></div></div>')
        st.button("Open individual progress", key="toprog", on_click=nav, args=("progress",), use_container_width=True)
        card(f'<h3>Pending work</h3><span class="chip">{items} step{"" if items == 1 else "s"} to go</span><span class="chip">{done} finished</span>')
        for a, p in pend:
            with st.container(border=True, key=f"card_pend_{a.id}"):
                H(f'<div class="pend"><b>{E(a.name)}</b><div class="bar2"><i style="width:{p["pct"]}%;background:{col(p["pct"])}"></i></div><span class="sub" style="font-size:13px">Next: {p["next"]}</span></div>')
                st.button("Continue", key=f"cont_{a.id}", on_click=open_a, args=(a.id,))
        if not pend: st.caption("Everything is up to date.")
        card('<h3>Quick start</h3><p class="sub">Create a new assignment, then add its brief and marking criteria.</p>')
        st.button("+ New assignment", key="qs_new", type="primary", on_click=open_dlg, args=("new",), use_container_width=True)
    with r:
        t = date.today(); days = (date(t.year + (t.month == 12), t.month % 12 + 1, 1) - date(t.year, t.month, 1)).days
        off = date(t.year, t.month, 1).weekday(); ev = [e for e in events() if (e[0].year, e[0].month) == (t.year, t.month)]
        g = "".join(f'<div class="ch">{d}</div>' for d in "MTWTFSS") + "<div></div>" * off
        for d in range(1, days + 1):
            e = [x for x in ev if x[0].day == d]
            g += f'<div class="cd {"today" if d == t.day else ""} {"has" if e else ""}" title="{E(chr(10).join(x[1] for x in e))}">{d}{f"<i>{len(e)}</i>" if e else ""}</div>'
        card(f'<h3>{t:%B %Y}</h3><div class="cgrid">{g}</div>')
        up = sorted([e for e in events() if e[0] >= t], key=lambda e: e[0])[:5]
        card("<h3>Coming up</h3>" + ("".join(f'<div class="ev"><b>{fmt(d)}</b><span>{E(lbl)}</span></div>' for d, lbl in up)
                                      or '<p class="sub">No dates yet. Set a due date in Step 3 to see it here.</p>'))
        card('<h3>Tip</h3><p style="margin:0">Briefly never writes your assignment. Use Step 5 to check your draft against the marking criteria before you hand it in.</p>', "watch")


def progress_view():
    H('<p class="eyebrow">Overview · Individual progress</p><h1>Progress by assignment</h1><p class="sub">Each assignment is scored across five steps. The colour shows how far along it is.</p>'
      '<div class="legend"><span class="lgd red">0–35% just started</span><span class="lgd yel">36–70% in progress</span><span class="lgd grn">71–100% nearly done</span></div>')
    cols = st.columns(2)
    for i, a in enumerate(ss.A):
        p = prog(a)
        with cols[i % 2], st.container(border=True, key=f"card_prog_{a.id}"):
            steps = "".join(f'<span class="s5 {"ok" if ok else ""}">{"✓" if ok else "○"} {n}</span>' for n, ok in p["it"])
            H(f'<div class="ringw">{ring(p["pct"], 84, 42, 10)}<div style="flex:1"><h3 style="margin:0 0 2px">{E(a.name)}</h3><span class="sub">{p["done"]} of 5 steps done</span>'
              f'<div class="bar2"><i style="width:{p["pct"]}%;background:{col(p["pct"])}"></i></div></div></div><div class="steps5">{steps}</div>')
            st.button("Open this assignment", key=f"op_{a.id}", on_click=open_a, args=(a.id,))
    st.button("← Back to overview", key="bk1", on_click=nav, args=("home",))


def settings_view():
    S = ss.profile["settings"]
    H('<p class="eyebrow">Settings</p><h1>Settings</h1><p class="sub">Storage, security, notifications and how Briefly looks.</p>')
    l, r = st.columns(2)

    def tg(k, t, d): st.toggle(t, value=bool(S.get(k)), key=f"set_{k}", help=d, on_change=save_setting, args=(k,)); st.caption(d)
    with l:
        used, quota = ss.be.storage_usage()
        with st.container(border=True, key="card_storage"):
            H(f'<h3>Storage</h3><p class="sub">Space used by your briefs, marking guides and chats.</p><div class="bar2 big"><i style="width:{used / quota * 100:.0f}%;background:var(--blue)"></i></div><p><b>{used:g} MB</b> of {quota:g} MB used</p>')
            c1, c2 = st.columns(2)
            if c1.button("Clear old drafts", key="clr", use_container_width=True):
                n = call(ss.be.clear_old_drafts); flash(f"Cleared {n} old draft(s)"); st.rerun()
            c2.download_button("Export all", data=ss.be.export_all(), file_name="briefly-export.zip", mime="application/zip", use_container_width=True)
        with st.container(border=True, key="card_security"):
            st.markdown("### Security")
            req_pw = bool(S.get("require_password", False))
            if req_pw:
                st.caption("Password sign-in is **ON** (password required when signing in).")
                c1, c2 = st.columns(2)
                if c1.button("Turn OFF password", key="pw_off", use_container_width=True):
                    p = call(ss.be.set_password_enabled, False, "")
                    if p: ss.profile = p; flash("Password sign-in turned off"); st.rerun()
                c2.button("Change password", key="pw", on_click=open_dlg, args=("pw",), use_container_width=True)
            else:
                st.caption("Password sign-in is **OFF** (only email is needed to sign in).")
                want_pw = st.toggle("Turn ON password sign-in", value=False, key="pw_on_toggle")
                if want_pw:
                    with st.form("set_pw_form"):
                        np1 = st.text_input("New password (8+ chars)", type="password")
                        np2 = st.text_input("Repeat new password", type="password")
                        if st.form_submit_button("Save password and turn ON", type="primary"):
                            if np1 != np2:
                                st.error("The passwords do not match.")
                            else:
                                p = call(ss.be.set_password_enabled, True, np1)
                                if p: ss.profile = p; flash("Password sign-in turned on"); st.rerun()
            tg("two_step", "Two-step sign-in", "Ask for a code when signing in on a new device")
            tg("lock", "Lock after 10 minutes idle", "Ask to sign in again after a break")
    with r:
        with st.container(border=True, key="card_notif"):
            st.markdown("### Notifications")
            tg("remind", "Due date reminders", "A reminder 3 days and 1 day before a due date")
            tg("plan", "Plan updates", "When a plan stage starts or runs late")
            tg("ann", "Class announcements", "Messages from your lecturer")
            tg("review", "Review results", "When your final check is ready")
        with st.container(border=True, key="card_look"):
            st.markdown("### Appearance"); st.caption("Choose light or dark mode for the whole app.")
            c1, c2 = st.columns(2)
            c1.button("☀️ Light", key="lt", on_click=set_dark, args=(False,), type="primary" if not ss.dark else "secondary", use_container_width=True)
            c2.button("🌙 Dark", key="dk", on_click=set_dark, args=(True,), type="primary" if ss.dark else "secondary", use_container_width=True)


def help_view():
    H('<p class="eyebrow">Help</p><h1>Common questions</h1><p class="sub">Tap a question to see the answer.</p>')
    for q, a in FAQ:
        with st.expander(q): st.write(a)
    st.button("← Back to overview", key="bk2", on_click=nav, args=("home",))


def out_view():
    first = not ss.loaded
    H(f'<div class="outp"><div class="bigic">👋</div><h1>{"Welcome to Briefly" if first else "You are signed out"}</h1><p class="sub">'
      f'{"Sign in to see your assignments." if first else "Your assignments stay saved."}</p></div>')
    if ss.be.requires_login:
        t1, t2 = st.tabs(["Sign in", "Create account"])
        with t1, st.form("login"):
            email = st.text_input("Email", value=ss.get("pw_needed_for", ""))
            need_pw = bool(ss.get("pw_needed_for")) and email.strip().lower() == ss.get("pw_needed_for")
            pw = st.text_input("Password", type="password") if need_pw else ""
            if need_pw:
                st.caption("Password sign-in is enabled for this account.")
            if st.form_submit_button("Sign in", type="primary"):
                sign_in(email, pw); st.rerun()
        with t2, st.form("signup"):
            su_name = st.text_input("Full name")
            su_course = st.text_input("Course (optional)")
            su_email = st.text_input("Email", key="su_email")
            if st.form_submit_button("Create account", type="primary"):
                if call(ss.be.sign_up, su_email, "", su_name, su_course, msg="Creating account…"):
                    ss.pop("pw_needed_for", None)
                    ss.authed, ss.view, ss.loaded = True, "home", False; st.rerun()
    else:
        st.button("Sign back in", type="primary", on_click=sign_in)


# ------------------------------------------------------------------ the 5 steps
def step_read(a: Assignment):
    head(a, 1, "Let's read your assignment", "Add it and I will explain it in simple words.")
    l, r = st.columns([2, 3]); s = a.summary
    with l:
        uploader(a, "brief", "Drop your assignment here (PDF or Word)")
        paste_box(a, "brief", "Paste your assignment text here")
        if st.button("Explain it to me", key="explain", type="primary", use_container_width=True):
            if not a.brief_name: st.toast("Add your assignment first")
            elif call(ss.be.explain_brief, a.id, msg="Reading your assignment…"): st.rerun()
    with r:
        job = f'<p style="margin:0">{E(s["job"])}</p>' if s else PH
        card(f"<h3>Your main job</h3>{job}")
        card("<h3>The basics</h3>" + (f'<span class="chip">Due: {E(s["due"])}</span><span class="chip">Length: {E(s["words"])} words</span><span class="chip">Type: {E(s["type"])}</span>'
             if s else '<span class="chip">Due: [date]</span><span class="chip">Length: [words]</span><span class="chip">Type: [report, essay]</span>'))
        steps = s["steps"] if s else ["", "", ""]
        card('<h3>Steps to do</h3><div class="steps">' + "".join(f'<div><span class="dot">{i}</span>{E(t) or PH}</div>' for i, t in enumerate(steps, 1)) + "</div>")
        if s: card("<h3>Words to watch</h3>" + "".join(f'<p style="margin:0 0 6px"><b>{E(w[0])}:</b> {E(w[1])}</p>' for w in s["watch"]), "watch")


def step_mark(a: Assignment):
    head(a, 2, "What earns the marks", "Tell me where your marking guide is and I will show what teachers look for.")
    inc, crit = a.rubric_mode == "inc", a.criteria
    l, r = st.columns([2, 3])
    with l:
        with st.container(border=True, key=f"card_rm_{a.id}"):
            ch = st.radio("Where is your marking guide?", ["Separate file", "Inside my brief"], index=int(inc), horizontal=True, key=f"rm_{a.id}")
            want = "inc" if ch == "Inside my brief" else "sep"
            if want != a.rubric_mode:
                call(ss.be.update_assignment, a.id, rubric_mode=want, criteria=None); st.rerun()
        if inc:
            card(f'<b>{"✓ I will use the marking criteria written inside your brief" if a.brief_name else "Your brief is not added yet"}</b>'
                 f'<p class="sub" style="margin-top:6px">{E(a.brief_name) if a.brief_name else "Go back to Step 1 and add it first."}</p>')
            btn, need = "Find the marking criteria in my brief", a.brief_name
        else:
            uploader(a, "rubric", "Add your marking guide (PDF or Word)"); paste_box(a, "rubric", "Paste your marking guide here")
            btn, need = "Show me what teachers look for", a.rubric_name
        if st.button(btn, key="mark", type="primary", use_container_width=True):
            if not need: st.toast("Add your marking guide first")
            elif call(ss.be.extract_criteria, a.id, msg="Finding the marking criteria…"): st.rerun()
        card("<h3>Weight of each marking point</h3>" + (pie(crit) if crit else '<p class="sub">Your marking weights will appear here.</p>'))
    with r:
        op = ss.get(f"open_{a.id}", 0)
        for i, x in enumerate(crit or [None] * 3):
            with st.container(border=True, key=f"card_mp_{a.id}_{i}"):
                if x is None:
                    H(f'<div class="mp"><span>[Marking point {i + 1}]</span></div>{PH}'); continue
                H(f'<div class="mp"><span>{E(x["name"])} <span class="chip">{x["weight"]}%</span></span></div>')
                if op == i: H(f'<div class="two"><div class="top1"><b>Top marks</b>{E(x["top"])}</div><div class="lose"><b>Loses marks</b>{E(x["lose"])}</div></div>')
                st.button("Close" if op == i else "Open", key=f"mpb_{a.id}_{i}", on_click=toggle_open, args=(a.id, i))
        with st.container(border=True, key=f"card_chk_{a.id}"):
            st.markdown("**Check before you hand in**")
            names = [(crit[0]["name"] + " done") if crit else "First marking point done", (crit[1]["name"] + " done") if crit else "Second marking point done", "Length and format checked"]
            for i, t in enumerate(names):
                st.checkbox(t, value=a.checks[i], key=f"chk_{a.id}_{i}", on_change=save_check, args=(a.id, i))


def step_plan(a: Assignment):
    head(a, 3, "Plan your time", "Tell me the due date and I will build a plan for this exact task.")
    l, r = st.columns([2, 3]); has = bool(a.plan)
    with l:
        with st.container(border=True, key=f"card_due_{a.id}"):
            due = st.date_input("When is it due?", value=date.fromisoformat(a.due) if a.due else None, min_value=date.today(), key=f"due_{a.id}")
            hrs = st.number_input("How many hours can you spare each week?", min_value=1, step=1, value=int(a.hours) if a.hours else None, placeholder="For example, 5", key=f"hrs_{a.id}")
            size = st.radio("How big is the task?", ["Small", "Medium", "Big"], index=["Small", "Medium", "Big"].index(a.size), horizontal=True, key=f"size_{a.id}")
        if st.button("Make my plan", key="mkplan", type="primary", use_container_width=True):
            if call(ss.be.update_assignment, a.id, due=due.isoformat() if due else "", hours=str(hrs or ""), size=size, bars=None) \
                    and call(ss.be.make_plan, a.id, msg="Building your plan…"): st.rerun()
        if has:
            c1, c2 = st.columns(2)
            c1.download_button("⬇ PDF", data=make_pdf(plan_lines(a)), file_name="briefly-plan.pdf", mime="application/pdf", use_container_width=True, key="pdf")
            c2.button("📌 Sticky note", key="stk", on_click=toggle_sticky, use_container_width=True)
    with r:
        if has:
            d = plan_data(a); h = int(a.hours or 0)
            msg = "" if not h else (f'<span class="chip">✓ {h} h a week is enough</span>' if h >= d["need"] else f'<span class="chip warn">⚠ You need about {d["need"]} h a week, you have {h}</span>')
            card(f'<h3>{E(a.name)}: your plan</h3><span class="chip">≈ {d["tot"]} hours in total</span><span class="chip">{round(d["weeks"], 1)} weeks left</span><span class="chip">≈ {d["need"]} h a week</span>{msg}')
            tl = "".join(f'<label>{E(x["name"])} <i>{fmt(x["start"])} to {fmt(x["end"])} · ≈{x["hours"]} h</i></label><div class="track"><b style="left:{x["l"]}%;width:{x["w"]}%"></b></div>' for x in d["rows"])
            card(f'<h3>Your timeline</h3><div class="gantt">{tl}</div>')
            for i, x in enumerate(d["rows"]):
                with st.container(border=True, key=f"card_stg_{a.id}_{i}"):
                    H(f'<div class="stg" style="padding-left:10px"><div class="mp"><span>{i + 1}. {E(x["name"])}</span><span class="chip">{fmt(x["start"])} to {fmt(x["end"])}</span></div>'
                      f'<p style="margin:6px 0"><b>What to do:</b> {E(x["do"])}</p><p style="margin:0 0 6px"><b>Done when:</b> {E(x["done"])}</p>'
                      f'<span class="chip">≈ {x["hours"]} h</span><span class="chip">Marks: {E(x["crit"])}</span></div>')
                    st.button("Move later", key=f"mv_{a.id}_{i}", on_click=shift_bar, args=(a.id, i))
            card("<h3>Word targets</h3>" + "".join(f'<div class="mp" style="padding:3px 0"><span style="font-weight:400">{E(n)}</span><span>{w}</span></div>' for n, w in d["sections"]))
            st.button("Change my plan", key="rst", on_click=reset_plan, args=(a.id,))
            if ss.sticky:
                H(f'<div class="sticky" role="note"><b>📌 {E(a.name)}</b><br><b>Due {fmt(d["due"])}</b><ol>' + "".join(f'<li><b>{E(x["name"])}</b> {fmt(x["start"])} to {fmt(x["end"])}<br><small>{E(x["done"])}</small></li>' for x in d["rows"][:4]) + "</ol></div>")
                st.button("✕ Close sticky note", key="stkx", on_click=toggle_sticky)
                with st.expander("Copy as text"):
                    st.code(f"{a.name} (due {fmt(d['due'])})\n" + "\n".join(f"{x['name']}: {fmt(x['start'])} to {fmt(x['end'])}" for x in d["rows"]), language=None)
        else:
            card('<h3>Your timeline</h3><p class="sub">Press Make my plan to see your dates here.</p>' + PH + '<div class="ph" style="width:70%"></div>')


def step_ask(a: Assignment):
    head(a, 4, "Ask me anything", "Type or record your question. I answer using only your own documents.")
    l, r = st.columns([2, 3])
    with l:
        dot = '<span class="dot ok">✓</span>'
        card(f'<h3>I answer using only:</h3><div class="steps"><div>{dot}Your assignment brief</div><div>{dot}Your marking guide{" (in the brief)" if a.rubric_mode == "inc" else ""}</div><div>{dot}This assignment\'s chat</div></div>')
        with st.expander("+ Add class notes"):
            f = st.file_uploader("Class notes", type=["pdf", "docx", "doc", "txt"], key=f"up_notes_{a.id}", label_visibility="collapsed")
            if f is not None and ss.get(f"seen_notes_{a.id}") != (f.name, f.size):
                ss[f"seen_notes_{a.id}"] = (f.name, f.size); call(ss.be.upload_document, a.id, "notes", f.name, f.getvalue(), msg="Uploading…"); flash("Class notes added"); st.rerun()
    with r:
        st.caption("Try asking:")
        for c, q in zip(st.columns(3), ["What is the word limit?", "What should I include?", "How is it marked?"]):
            c.button(q, key=f"sug_{q}", on_click=do_ask, args=(a.id, q), use_container_width=True)
        for m in a.chat:
            if m["role"] == "me": H(f'<div class="chat"><div class="me">{E(m["text"])}</div></div>')
            else:
                src = f'<br><span class="chip" style="margin-top:8px">From: {E(m["source"])}</span>' if m.get("source") else ""
                H(f'<div class="chat"><div class="bot {"no" if m["role"] == "no" else ""}">{E(m["text"])}{src}</div></div>')
            if m.get("audio"): st.audio(base64.b64decode(m["audio"]), format="audio/wav")
        with st.form(f"askf_{a.id}", clear_on_submit=True):
            c1, c2 = st.columns([5, 1])
            q = c1.text_input("Your question", placeholder="Type your question", label_visibility="collapsed")
            sent = c2.form_submit_button("Send", use_container_width=True)
        if sent and q.strip() and call(ss.be.ask, a.id, q.strip(), msg="Looking in your documents…"): st.rerun()
        with st.expander("🎤 Ask with your voice"):
            n = ss.get(f"aud_n_{a.id}", 0)
            audio = st.audio_input("Record your question", key=f"aud_{a.id}_{n}")
            if audio is not None:
                ss[f"aud_n_{a.id}"] = n + 1            # new key = fresh, empty recorder next run
                call(ss.be.ask_voice, a.id, audio.getvalue(), msg="Sending your voice message…")
                st.rerun()


def step_review(a: Assignment):
    head(a, 5, "Check your final work", "Upload your finished assignment and I will check it against your brief and marking guide.")
    l, r = st.columns([2, 3]); rv = a.review
    with l:
        uploader(a, "final", "Drop your finished assignment here (PDF or Word)")
        paste_box(a, "final", "Paste your final text here")
        card(f'<b>I will check it against:</b><p class="sub" style="margin-top:4px">Your brief{" (with its marking criteria)" if a.rubric_mode == "inc" else " and your marking guide"}</p>')
        if st.button("Check my assignment", key="review", type="primary", use_container_width=True):
            if not a.final_name: st.toast("Add your finished assignment first")
            elif call(ss.be.review_final, a.id, msg="Checking your work…"): st.rerun()
    with r:
        if not rv:
            card(PH); card(PH + '<div class="ph"></div>'); return
        pct, c = rv["score"], rv["criteria"]
        cnt = lambda s: sum(1 for x in c if x["status"] == s)
        card(f'<div class="ringw">{ring(pct)}<div><h3 style="margin:0 0 6px">{"Looking strong" if pct >= 75 else "A few things to fix"}</h3>'
             f'<span class="chip">{cnt("met")} met</span><span class="chip">{cnt("part")} partly</span><span class="chip">{cnt("miss")} missing</span></div></div>')
        row = lambda s, body: f'<div class="rv {s}"><span class="ic">{ICON[s]}</span><div>{body}</div></div>'
        card("<h3>Marking criteria</h3>" + "".join(row(x["status"], f'<b>{E(x["name"])}</b> <span class="chip">{LBL[x["status"]]}</span><br><span class="sub">{E(x["note"])}</span>') for x in c))
        card("<h3>Brief requirements</h3>" + "".join(row(x["status"], E(x["text"])) for x in rv["requirements"]))
        first = sorted([x for x in c if x["status"] != "met"], key=lambda x: -x["weight"])
        card("<h3>Change these first</h3><ol style='margin:0;padding-left:20px'>" + "".join(f'<li>{E(x["name"])} (worth {x["weight"]}%)</li>' for x in first) + "</ol>", "watch")
        st.caption("I point out what to improve. I never rewrite your work for you.")


def work_view():
    a = cur()
    c = st.columns(5)
    for i, (s, _) in enumerate(STEPS):
        c[i].button(f"{'✓' if i < a.step else i + 1} {s}", key=f"st{i}", on_click=set_step, args=(i,), type="primary" if i == a.step else "secondary", use_container_width=True, help=STEPS[i][1])
    [step_read, step_mark, step_plan, step_ask, step_review][a.step](a)
    H(NOTE)
    n1, n2 = st.columns(2)
    if a.step: n1.button("← Back", key="back", on_click=set_step, args=(a.step - 1,))
    nx = ["Next: see what earns marks", "Next: plan your time", "Next: ask questions", "Next: review your work", "All done"][a.step]
    n2.button(nx, key="next", on_click=go_next)


# ------------------------------------------------------------------ main
def main():
    init()
    a_step = cur().step if ss.authed and ss.view == "work" and ss.A else 0
    st.markdown(css(ss.dark, a_step), unsafe_allow_html=True)
    if ss.flash: st.toast(ss.flash); ss.flash = None
    if not ss.authed:
        out_view(); return
    sidebar(); header(); show_dialog()
    {"home": home_view, "progress": progress_view, "settings": settings_view, "help": help_view, "work": work_view}[ss.view]()
    footer()


main()
