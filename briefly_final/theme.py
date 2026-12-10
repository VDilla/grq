"""All styling. The prototype's CSS variables + overrides for Streamlit's own widgets."""

LIGHT = dict(bg="#1c283f", page="#f7f8fc", page2="#eef0fc", card="#ffffff", ink="#1c283f", mute="#5a6a8a", blue="#6b72e0",
             tint="#ebecfb", line="#dfe3ef", amber="#e3f7f2", orange="#2fa893", bar="#e3e7f2", teal="#1f7a68")
DARK = dict(bg="#0e1322", page="#161c2a", page2="#0e1322", card="#1e2538", ink="#f0f2f8", mute="#a4adc2", blue="#8d93f5",
            tint="#2a2f5a", line="#323a56", amber="#163b35", orange="#78d2c4", bar="#2b3450", teal="#8fe0cc")
# background blob colours per step (from the prototype's data-step rules)
BLOBS = {0: ("#78d2c4", "#78d2c4", "#828aeb"), 1: ("#78d2c4", "#78d2c4", "#ffd08a"), 2: ("#828aeb", "#78d2c4", "#78d2c4"),
         3: ("#78d2c4", "#828aeb", "#78d2c4"), 4: ("#5fd39a", "#78d2c4", "#78d2c4")}

DARK_BTN = """
:where(.stButton,.stDownloadButton,.stFormSubmitButton)>button:where(:not([kind="primary"]):not([kind="primaryFormSubmit"])),
[data-testid="stBaseButton-secondary"],[data-testid="stBaseButton-secondaryFormSubmit"],[data-testid="stPopover"]>button{
 background-color:var(--card)!important;color:var(--ink)!important;border:1px solid var(--line)!important;border-radius:12px!important;box-shadow:none}
:where(.stButton,.stDownloadButton,.stFormSubmitButton)>button:where(:not([kind="primary"]):not([kind="primaryFormSubmit"])) p,
[data-testid="stBaseButton-secondary"] p{color:var(--ink)!important}
[data-testid="stBaseButton-secondary"]:hover,.stDownloadButton>button:hover{background-color:var(--tint)!important;border-color:var(--blue)!important}
"""


def css(dark: bool, step: int = 0) -> str:
    p = DARK if dark else LIGHT
    b1, b2, b3 = BLOBS.get(step, BLOBS[0])
    op = 22 if dark else 38
    v = ";".join(f"--{k}:{x}" for k, x in p.items())
    return f"""<style>
:root{{{v}}}
html body .stApp{{color:var(--ink);background:
 radial-gradient(45% 35% at 0% 0%,color-mix(in srgb,{b1} {op}%,transparent),transparent),
 radial-gradient(40% 35% at 100% 40%,color-mix(in srgb,{b2} {op}%,transparent),transparent),
 radial-gradient(40% 35% at 20% 100%,color-mix(in srgb,{b3} {op}%,transparent),transparent),
 linear-gradient(165deg,var(--page),var(--page2))!important;transition:background 1s}}
html,body{{background:var(--page)!important}}
[data-testid="stHeader"]{{background:transparent}}
footer,#MainMenu,.stAppDeployButton{{display:none!important}}
[data-testid="stMainBlockContainer"],.block-container{{max-width:1180px;padding:1rem 1.2rem 2rem}}
html body .stApp :is(h1,h2,h3,h4,p,li,label,summary,legend){{color:var(--ink)}}
html body .stApp [data-testid="stCaptionContainer"] p,.sub{{color:var(--mute)}}
h1{{font-size:25px!important;line-height:1.15!important;margin:0!important;padding:0!important}}
/* sidebar */
[data-testid="stSidebar"]{{background:color-mix(in srgb,var(--card) 82%,transparent);backdrop-filter:blur(10px);border-right:1px solid var(--line)}}
[data-testid="stSidebar"] .stButton>button{{border:0!important;background:transparent!important;color:var(--ink);justify-content:flex-start;text-align:left;border-radius:12px;font-weight:600;padding:.5rem .7rem}}
[data-testid="stSidebar"] .stButton>button:hover{{background:var(--bar)!important;transform:translateX(3px);box-shadow:none}}
[data-testid="stSidebar"] .stButton>button[kind="primary"]{{background:var(--tint)!important;color:var(--blue)}}
[data-testid="stSidebar"] .stButton>button[kind="primary"] p{{color:var(--blue)!important}}
.st-key-n_new button{{border:2px dashed var(--orange)!important;background:var(--amber)!important;color:var(--teal)!important;justify-content:center!important;font-weight:700}}
.st-key-n_new button p{{color:var(--teal)!important}}
/* buttons */
.stButton>button,.stDownloadButton>button,.stFormSubmitButton>button{{border-radius:30px;border:2px solid var(--blue);background:var(--card);color:var(--blue);font-weight:700;padding:.5rem 1.1rem;transition:transform .2s,box-shadow .2s,background .25s}}
.stButton>button p,.stDownloadButton>button p,.stFormSubmitButton>button p{{color:inherit!important;font-weight:700}}
.stButton>button:hover,.stDownloadButton>button:hover,.stFormSubmitButton>button:hover{{transform:translateY(-2px);box-shadow:0 6px 16px #0002;border-color:var(--blue);color:var(--blue)}}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primaryFormSubmit"],[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-primaryFormSubmit"]{{background:var(--blue);color:#fff!important;border-color:var(--blue)}}
.stButton>button[kind="primary"] p,[data-testid="stBaseButton-primary"] p{{color:#fff!important}}
.st-key-danger button{{background:#c43d2f!important;border-color:#c43d2f!important;color:#fff!important}}
.st-key-danger button p{{color:#fff!important}}
/* round header icon buttons (bell / profile popovers) */
[data-testid="stPopover"]>button,[data-testid="stPopoverButton"]{{border-radius:22px!important;background:var(--tint)!important;border:0!important;color:var(--ink);font-weight:700;min-height:44px;height:44px}}
[data-testid="stPopoverBody"]{{background:var(--card);border:1px solid var(--line);border-radius:14px;min-width:300px}}
/* inputs */
input,textarea{{color:var(--ink)!important;-webkit-text-fill-color:var(--ink)!important}}
[data-testid="stFileUploaderDropzone"]{{border:2px dashed var(--orange);background:var(--tint);border-radius:14px}}
[data-testid="stFileUploaderDropzone"] :is(span,small,div,p){{color:var(--mute)!important}}
[data-testid="stExpander"] details{{border:1px solid var(--line);border-radius:14px;background:var(--card)}}
[data-testid="stExpander"] summary p{{font-weight:700}}
div[role="dialog"]{{background:var(--card);color:var(--ink);border-radius:16px}}
[data-testid="stVerticalBlockBorderWrapper"],[class*="st-key-card_"]{{background:var(--card);border-color:var(--line)!important;border-radius:14px}}
[data-testid="stVerticalBlockBorderWrapper"]:hover{{box-shadow:0 6px 16px #0002}}
/* keep header / stepper rows on one line, even on phones */
div[data-testid="stHorizontalBlock"]:has(.st-key-st0),div[data-testid="stHorizontalBlock"]:has([data-testid="stPopover"]),div[data-testid="stHorizontalBlock"]:has([class*="st-key-as_"]){{flex-wrap:nowrap!important;gap:.4rem!important}}
div[data-testid="stHorizontalBlock"]:has(.st-key-st0)>div,div[data-testid="stHorizontalBlock"]:has([data-testid="stPopover"])>div,div[data-testid="stHorizontalBlock"]:has([class*="st-key-as_"])>div{{min-width:0!important}}
div[data-testid="stHorizontalBlock"]:has(.st-key-st0) .stButton>button{{padding:.4rem .3rem;font-size:13px}}
/* ---- surfaces Streamlit paints itself (these were still white in dark mode) ---- */
:root{{color-scheme:{"dark" if dark else "light"}}}
[data-testid="stAppViewContainer"],[data-testid="stMain"],[data-testid="stMainBlockContainer"],[data-testid="stBottom"],[data-testid="stBottom"]>div,
[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stSidebarHeader"],[data-testid="stSidebarContent"],[data-testid="stSidebarUserContent"]{{background:transparent!important}}
[data-testid="stSidebar"],[data-testid="stSidebar"]>div{{background:color-mix(in srgb,var(--card) 92%,transparent)!important}}
[data-testid="stVerticalBlockBorderWrapper"],[class*="st-key-card_"],[data-testid="stForm"],[data-testid="stExpander"] details,[data-testid="stExpander"] summary,
[data-testid="stExpanderDetails"],div[role="dialog"],[data-testid="stDialog"] div[role="dialog"],[data-testid="stPopoverBody"],
[data-testid="stPopoverBody"]>div,[data-testid="stTooltipContent"],[data-testid="stToast"],[data-testid="stCode"],[data-testid="stCode"] pre,pre,code,
[data-baseweb="popover"]>div,[data-baseweb="menu"],[data-baseweb="calendar"],[data-baseweb="calendar"] *:not(button):not(svg):not(path),[data-baseweb="tab-list"],[data-testid="stFileUploaderFile"],
[data-testid="stAlert"]{{background-color:var(--card)!important;color:var(--ink)!important;border-color:var(--line)!important}}
[data-testid="stFileUploaderDropzone"],[data-testid="stFileUploaderDropzone"]>div{{background-color:var(--tint)!important}}
[data-testid="stFileUploaderDropzone"] button{{background-color:var(--card)!important;color:var(--blue)!important;border-color:var(--blue)!important}}
[data-testid="stModal"],[data-testid="stDialog"]{{--overlay:#0008}}
[data-baseweb="modal"]>div:first-child{{background:#0008!important}}
[data-baseweb="calendar"] button{{background:transparent!important;color:var(--ink)!important}}
[data-baseweb="calendar"] [aria-selected="true"]{{background:var(--blue)!important;color:#fff!important}}
[data-baseweb="menu"] li:hover,[data-baseweb="menu"] [aria-selected="true"]{{background:var(--tint)!important}}
[data-testid="stCode"] *,pre *,code{{color:var(--ink)!important}}
[data-testid="stExpander"] details{{background-color:var(--card)!important}}
[data-testid="stRadio"] [data-baseweb="radio"] div:first-child{{background-color:var(--card)}}
[data-testid="stCheckbox"] [data-baseweb="checkbox"]>div:first-child{{background-color:var(--card)!important;border-color:var(--blue)!important}}
[data-testid="stCheckbox"] [data-baseweb="checkbox"] input:checked~div:first-child,[data-testid="stToggle"] input:checked~div{{background-color:var(--blue)!important}}
/* ---- dialogs (New assignment, Rename, Delete, Profile, Log out, Password) ---- */
[data-testid="stDialog"] [role="dialog"],[data-baseweb="modal"] [role="dialog"],[data-testid="stDialog"] [role="dialog"]>div,[data-baseweb="modal"] [role="dialog"]>div{{background:var(--card)!important;color:var(--ink)!important;border-radius:16px}}
[data-testid="stDialog"] [data-testid="stVerticalBlock"],[data-testid="stDialog"] [data-testid="stElementContainer"],[data-testid="stDialog"] [data-testid="stHorizontalBlock"],[data-testid="stDialog"] [data-testid="stMarkdown"]{{background:transparent!important}}
[data-testid="stDialog"] :is(h1,h2,h3,label,p,span,li){{color:var(--ink)!important}}
[data-testid="stDialog"] [data-testid="stCaptionContainer"] *{{color:var(--mute)!important}}
[data-testid="stDialog"] button[aria-label="Close"],[data-testid="stDialog"] button[aria-label="Close"] svg{{background:transparent!important;color:var(--ink)!important;fill:var(--ink)!important;border:0!important}}
[data-testid="stDialog"] [data-testid="stFileUploaderDropzone"] :is(span,small,div,p){{color:var(--mute)!important}}
/* ---- text / number / date / voice inputs: one blue fill, transparent inner layers ---- */
[data-testid="stTextInput"] *,[data-testid="stTextArea"] *,[data-testid="stNumberInput"] *,[data-testid="stDateInput"] *,[data-testid="stAudioInput"] *{{background-color:transparent!important;color:var(--ink)!important;border-color:transparent!important}}
[data-testid="stTextInput"] [data-baseweb="input"],[data-testid="stTextArea"] [data-baseweb="textarea"],[data-testid="stNumberInput"] [data-baseweb="input"],[data-testid="stDateInput"] [data-baseweb="input"],[data-testid="stAudioInput"]{{background-color:var(--tint)!important;border:1px solid var(--line)!important;border-radius:10px!important}}
input::placeholder,textarea::placeholder{{color:var(--mute)!important;-webkit-text-fill-color:var(--mute)!important;opacity:1!important}}
{DARK_BTN if dark else ""}
/* prototype components */
.eyebrow{{font-size:13px;font-weight:700;color:var(--mute)!important;margin:0}}
.sub{{margin:0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:.6rem}}
.card h3{{margin:0 0 8px;font-size:16px}}
.watch{{background:var(--amber);border:0}}
.ph{{height:9px;border-radius:5px;background:var(--bar);margin:8px 0}}
.chip{{display:inline-block;background:var(--tint);border-radius:14px;padding:5px 10px;font-weight:700;font-size:13px;margin:0 4px 6px 0;color:var(--ink)}}
.chip.warn{{background:var(--amber)}}
.tag{{font-size:11px;font-weight:700;border-radius:10px;padding:2px 7px;background:var(--bar);color:var(--mute)}}
.note{{background:var(--tint);border-radius:12px;padding:10px 14px;text-align:center;font-size:13px;margin:1rem 0 .6rem}}
.okfile{{background:var(--tint);border-radius:10px;padding:8px 12px;font-weight:700;margin-bottom:.4rem}}
.steps div{{display:flex;gap:10px;align-items:center;margin:8px 0}}
.dot{{width:30px;height:30px;border-radius:50%;border:2px solid var(--line);display:grid;place-items:center;font-weight:700;color:var(--mute);background:var(--card);flex:none}}
.dot.ok{{background:var(--blue);border-color:var(--blue);color:#fff}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}}
.top1{{background:var(--tint);border-radius:12px;padding:10px}}.lose{{background:var(--amber);border-radius:12px;padding:10px}}
.top1 b,.lose b{{display:block;margin-bottom:4px}}
.mp{{display:flex;justify-content:space-between;align-items:center;font-weight:700;gap:8px}}
.gantt label{{font-weight:700;display:block}}.gantt label i{{font-weight:400;color:var(--mute);font-style:normal}}
.track{{position:relative;height:20px;margin-bottom:4px}}
.track b{{position:absolute;top:2px;height:16px;border-radius:10px;background:var(--blue);animation:grow .8s both;transform-origin:left}}
.stg{{border-left:5px solid var(--blue)}}
.chat{{display:flex;flex-direction:column;gap:10px;margin:.5rem 0}}
.me{{align-self:flex-end;background:var(--blue);color:#fff;border-radius:14px;padding:10px 14px;max-width:85%;animation:pop .3s}}
.bot{{align-self:flex-start;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:14px;padding:10px 14px;max-width:90%;animation:pop .3s}}
.bot.no{{background:var(--amber);border:0}}
.rv{{display:flex;gap:10px;align-items:flex-start;padding:7px 0}}
.rv .ic{{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;font-weight:800;flex:none;color:#fff;background:var(--blue)}}
.rv.part .ic{{background:var(--orange)}}.rv.miss .ic{{background:#c43d2f}}
.ringw{{display:flex;gap:14px;align-items:center}}
.bar2{{height:8px;background:var(--bar);border-radius:6px;overflow:hidden;margin-top:6px}}
.bar2 i{{display:block;height:100%;border-radius:6px;transition:width .6s}}.bar2.big{{height:12px}}
.pend{{margin-bottom:6px}}
.ev{{display:flex;gap:10px;padding:7px 0;border-bottom:1px solid var(--line);font-size:14px}}.ev b{{min-width:64px;color:var(--blue)}}
.cgrid{{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;text-align:center;font-size:13px}}
.ch{{font-weight:700;color:var(--mute);font-size:11px;padding:4px 0}}
.cd{{padding:6px 0;border-radius:8px;min-height:34px}}.cd.has{{background:var(--tint);font-weight:700}}.cd.today{{outline:2px solid var(--orange)}}
.cd i{{display:block;font-style:normal;font-size:10px;color:var(--blue)}}
.pie{{display:flex;gap:16px;align-items:center;flex-wrap:wrap}}
.lg2{{list-style:none;padding:0;margin:0;font-size:14px}}.lg2 li{{display:flex;gap:8px;align-items:center;margin:6px 0}}.lg2 i{{width:12px;height:12px;border-radius:3px;display:inline-block;flex:none}}
.legend{{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 14px}}
.lgd{{font-size:12px;font-weight:700;border-radius:10px;padding:4px 10px;color:#fff}}.lgd.red{{background:#c43d2f}}.lgd.yel{{background:#e0b400;color:#3a3000}}.lgd.grn{{background:#2f9e5b}}
.steps5{{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 4px}}
.s5{{font-size:12px;border-radius:10px;padding:3px 8px;background:var(--bar);color:var(--mute)}}.s5.ok{{background:var(--tint);color:var(--blue);font-weight:700}}
.nitem{{display:flex;gap:10px;padding:10px;border-radius:10px;margin-bottom:4px}}.nitem.new{{background:var(--tint)}}
.nitem b{{display:block;font-size:14px}}.nitem .sub{{font-size:13px}}.nic{{font-size:20px;line-height:1.2}}
.av{{width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,var(--blue),var(--orange));color:#fff;display:grid;place-items:center;font-weight:800;flex:none}}
.pd-h{{display:flex;flex-direction:column;padding:6px 4px 10px}}
.sticky{{position:fixed;right:16px;top:150px;width:230px;background:#ffe36e;color:#3a3000;padding:12px 14px 14px;border-radius:4px 4px 18px 4px;box-shadow:0 10px 24px #0005;transform:rotate(-2deg);z-index:999;font-family:"Segoe Print","Bradley Hand","Comic Sans MS",cursive;font-size:14px}}
.sticky *{{color:#3a3000!important}}.sticky ol{{padding-left:18px;margin:6px 0}}
@media(max-width:900px){{.sticky{{position:static;width:auto;transform:none;margin:.5rem 0}}}}
.outp{{padding:48px 0;text-align:center}}.bigic{{font-size:56px;animation:bob 2.4s ease-in-out infinite;display:inline-block}}
.fbrand{{font-weight:800;font-size:18px}}
@media(prefers-reduced-motion:no-preference){{
 @keyframes grow{{from{{transform:scaleX(0)}}}}@keyframes pop{{from{{opacity:0;transform:scale(.92)}}}}@keyframes bob{{50%{{transform:translateY(-8px)}}}}
 @keyframes up{{from{{opacity:0;transform:translateY(14px)}}}}
 .card,h1{{animation:up .5s both}}.ring{{animation:ringg 1.2s both}}@keyframes ringg{{from{{stroke-dasharray:0 999}}}}}}
:focus-visible{{outline:3px solid var(--orange);outline-offset:2px}}
</style>"""
