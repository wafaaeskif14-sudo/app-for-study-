import base64
import hashlib
import html
import io
import json
import os
import pathlib
import random
import re
import time
import xml.etree.ElementTree as xml_et
from collections import Counter

import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="رفيق الدراسة", page_icon="🎓", layout="wide")

BASE = pathlib.Path(__file__).parent
BANKS, LIB, SETF = BASE / "banks", BASE / "library", BASE / "settings.json"
API_URL = "https://openrouter.ai/api/v1/chat/completions"
CUSTOM = "نموذج مخصص..."
MODEL_OPTS = ["meta-llama/llama-3.3-70b-instruct", "google/gemini-2.0-flash-exp:free",
              "meta-llama/llama-3.3-70b-instruct:free", CUSTOM]
FALLBACKS = ["google/gemini-2.0-flash-001", "openai/gpt-4o-mini"]
LEVELS = [("مبتدئ", 0), ("متعلم", 100), ("متقدم", 300), ("محترف", 600), ("متقن", 1000)]
QUOTES = [
    "🔥 كل ساعة تدرسها اليوم هي خطوة نحو حلمك!",
    "🚀 لا تتوقف حين تتعب، توقف حين تنتهي!",
    "🌟 النجاح هو مجموع جهود صغيرة تتكرر كل يوم.",
    "💪 أنت أقوى مما تظن، وأقرب مما تتخيل!",
    "🎯 ركّز على التقدم لا على الكمال.",
]
S = st.session_state


def jload(p, d):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return d


def jsave(p, d):
    try:
        pathlib.Path(p).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


if "init" not in S:
    _c = jload(SETF, {})
    _m = _c.get("model") or MODEL_OPTS[0]
    S.update({"init": True, "xp": _c.get("xp", 0), "streak": _c.get("streak", 0), "last": _c.get("last", ""),
              "apikey": _c.get("key", "") or os.environ.get("OPENROUTER_API_KEY", ""),
              "msel": _m if _m in MODEL_OPTS else CUSTOM, "mcustom": "" if _m in MODEL_OPTS else _m,
              "fb_on": False, "save_key": True, "dark": _c.get("dark", False),
              "quote": random.choice(QUOTES), "text": "", "gen": 0, "subject": "", "fsize": 18})

if "_open" in S:
    _d = S.pop("_open")
    _keep = {"init", "xp", "streak", "last", "quote", "apikey", "msel", "mcustom", "fb_on", "save_key", "dark",
             "src", "diff", "nq", "fsize", "page", "subject", "gen", "text"}
    for _k in list(S.keys()):
        if _k not in _keep and not _k.startswith(("mx_", "_")):
            del S[_k]
    S.text, S.subject = _d["text"], _d.get("subject", "")
    if _d.get("summary"):
        S.sum_ai = _d["summary"]

DARK_CSS = """.stApp{background:#0f1020;color:#eef0ff}[data-testid=stSidebar]{background:#1a1b30}
.stApp p,.stApp li,.stApp label,.stApp h1,.stApp h2,.stApp h3,.stApp span,.stApp div[data-testid=stMetricValue]{color:#eef0ff}
.stApp textarea,.stApp input{background:#1a1b30 !important;color:#eef0ff !important}""" if S.get("dark") else ""
st.markdown("""<style>
.stApp{direction:rtl}
.stMarkdown,.stRadio,.stTextArea label{text-align:right}
.hero{background:linear-gradient(135deg,#6a11cb,#2575fc);color:#fff;padding:18px;
border-radius:16px;font-size:1.2rem;text-align:center;margin-bottom:12px}
.card{background:#fff8e1;color:#222;border:2px solid #ffb300;border-radius:16px;
padding:40px 16px;text-align:center;font-size:1.4rem;margin-bottom:10px}
.timer{background:linear-gradient(135deg,#6a11cb,#2575fc);color:#fff;border-radius:14px;padding:8px;
text-align:center;font-size:1.8rem;font-weight:800;margin-bottom:10px}
.cert{border:4px double #6a11cb;border-radius:18px;padding:18px;text-align:center;margin:12px 0}
.chip{display:inline-block;padding:6px 14px;border-radius:14px;margin:3px;background:#e5e7eb;color:#6b7280}
.chip.done{background:#10b981;color:#fff}.chip.cur{background:#6366f1;color:#fff;font-weight:700}
</style><style>""" + DARK_CSS + "</style>", unsafe_allow_html=True)


# ---------- الإعدادات والاتصال بـ OpenRouter ----------
def cur_model():
    m = (S.get("mcustom") or "").strip() if S.get("msel") == CUSTOM else S.get("msel")
    return m or MODEL_OPTS[0]


def save_cfg():
    jsave(SETF, {"xp": S.xp, "streak": S.streak, "last": S.last, "dark": bool(S.get("dark")),
                 "key": S.get("apikey", "") if S.get("save_key") else "", "model": cur_model()})


def has_ai():
    return bool((S.get("apikey") or "").strip())


def add_xp(n):
    S.xp += int(n)
    save_cfg()


def touch_streak():
    today = time.strftime("%Y-%m-%d")
    if S.last != today:
        y = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        S.streak = S.streak + 1 if S.last == y else 1
        S.last = today
        save_cfg()


def call_ai(msgs, tokens=3000, temp=0.3, soft=False):
    if not has_ai():
        if soft:
            return None
        st.error("أدخل مفتاح OpenRouter من الشريط الجانبي (🔑 إعدادات المفتاح) أولاً.")
        st.stop()
    main = cur_model()
    payload = {"model": main, "messages": msgs, "temperature": temp, "max_tokens": tokens,
               "provider": {"allow_fallbacks": True}}
    fb = [m for m in FALLBACKS if m != main] if S.get("fb_on") else []
    if fb:
        payload["models"] = [main] + fb
    last = ""
    for attempt in range(3):
        try:
            r = requests.post(API_URL, headers={
                "Authorization": "Bearer " + S.apikey.strip(), "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost:8501", "X-Title": "Rafiq Study"}, json=payload, timeout=240)
            data = r.json()
            if r.status_code == 200 and data.get("choices"):
                return data["choices"][0]["message"].get("content") or ""
            err = data.get("error", {}) or {}
            meta = err.get("metadata") or {}
            last = f"{err.get('message', 'خطأ')} [{meta.get('provider_name', '')}] {str(meta.get('raw', ''))[:250]}"
            code = err.get("code", r.status_code)
            if code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            break
        except Exception as e:
            last = f"فشل الاتصال: {e}"
            time.sleep(2)
    if soft:
        return None
    st.error(f"تعذّر الحصول على رد من النموذج: {last}\n\nجرّب نموذجاً آخر من الشريط الجانبي أو أعد المحاولة بعد قليل.")
    st.stop()


def ask(prompt, tokens=3000, soft=False):
    msgs = [{"role": "system", "content": "أنت معلم خبير وموهوب تشرح بالعربية الفصحى المبسطة وبدقة علمية."},
            {"role": "user", "content": prompt}]
    return call_ai(msgs, tokens, soft=soft)


def parse_json(raw):
    raw = re.sub(r"```(?:json)?", "", raw or "")
    a, b = raw.find("{"), raw.rfind("}")
    return json.loads(raw[a:b + 1], strict=False)


def jask(prompt, tokens=4000, soft=False):
    for t in range(2):
        raw = ask(prompt + ("" if t == 0 else "\n\nأعد الإجابة كـ JSON صالح فقط دون أي نص آخر."), tokens, soft)
        if raw is None:
            return None
        try:
            return parse_json(raw)
        except Exception:
            continue
    if soft:
        return None
    st.error("فشل التوليد: لم يُرجع النموذج JSON صالحاً. أعد المحاولة أو غيّر النموذج.")
    st.stop()


# ---------- قراءة الملفات (PDF / Word / PowerPoint / صور مع OCR) ----------
try:
    import pytesseract
    from PIL import Image
    OCR_OK = True
    if os.name == "nt":
        _tp = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.exists(_tp):
            pytesseract.pytesseract.tesseract_cmd = _tp
except Exception:
    OCR_OK = False


def ocr_img(img):
    return pytesseract.image_to_string(img, lang="ara+eng")


def read_file(f):
    n, data, ocr = f.name.lower(), f.read(), False
    if n.endswith(".pdf"):
        texts = []
        try:
            import fitz
            doc = fitz.open(stream=data, filetype="pdf")
            used = 0
            for p in doc:
                t = p.get_text().strip()
                if len(t) < 40 and OCR_OK and used < 80:
                    pix = p.get_pixmap(dpi=200)
                    t = ocr_img(Image.open(io.BytesIO(pix.tobytes("png")))).strip()
                    ocr, used = True, used + 1
                texts.append(t)
        except ImportError:
            from pypdf import PdfReader
            texts = [(p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages]
        return "\n\n".join(t for t in texts if t), ocr
    if n.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        t = "\n".join(p.text for p in d.paragraphs)
        for tb in d.tables:
            for row in tb.rows:
                t += "\n" + " | ".join(c.text for c in row.cells)
        return t, False
    if n.endswith(".pptx"):
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
        return "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame), False
    if n.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        if not OCR_OK:
            raise RuntimeError("ثبّت pytesseract وpillow وبرنامج Tesseract لقراءة الصور.")
        return ocr_img(Image.open(io.BytesIO(data))), True
    return data.decode("utf-8", errors="ignore"), False


# ---------- المكتبة ----------
def lid(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def lib_save():
    if not S.text:
        return
    try:
        LIB.mkdir(exist_ok=True)
        sm = S.get("sum_ai")
        title = (sm.get("title") if isinstance(sm, dict) else "") or S.get("subject") or "درس بدون عنوان"
        jsave(LIB / f"{lid(S.text)}.json", {"id": lid(S.text), "title": title, "subject": S.get("subject", ""),
                                            "text": S.text, "summary": sm if isinstance(sm, dict) else None,
                                            "ts": time.time()})
    except Exception:
        pass


def lib_list():
    out = []
    if LIB.exists():
        for p in LIB.glob("*.json"):
            d = jload(p, None)
            if d and d.get("text"):
                out.append(d)
    return sorted(out, key=lambda d: -d.get("ts", 0))


def reset():
    keep = {"init", "xp", "streak", "last", "quote", "apikey", "msel", "mcustom", "fb_on", "save_key", "dark",
            "src", "diff", "nq", "fsize", "page", "subject", "gen", "text", "types", "target", "style", "sig"}
    for k in list(S.keys()):
        if k not in keep and not k.startswith(("mx_", "_")):
            del S[k]


def ctx():
    return (S.get("digest") or S.text)[:26000]


# ---------- الملخص ----------
def digest_text(text):
    if len(text) <= 20000:
        return text
    parts = [text[i:i + 6000] for i in range(0, len(text), 6000)][:20]
    bar, notes = st.progress(0.0), []
    for n, p in enumerate(parts):
        st.caption(f"قراءة الجزء {n + 1} من {len(parts)}...")
        notes.append(ask("حوّل الجزء التالي إلى ملاحظات مفصلة مرتبة بعناوين. احتفظ بكل التعاريف والقوانين والأرقام "
                         "والتواريخ والأسماء والأمثلة والخطوات حرفياً، ولا تضف من عندك:\n" + p, tokens=1800))
        bar.progress((n + 1) / len(parts))
    return "\n\n".join(notes)[:30000]


def ai_summary():
    if "digest" not in S:
        S.digest = digest_text(S.text) if len(S.text) > 20000 else ""
    return jask(
        f"أنت معلم خبير في مادة «{S.get('subject') or 'عامة'}». لخّص الدرس التالي تلخيصاً شاملاً ودقيقاً ومنظماً "
        "كما في كتب الملخصات الدراسية الممتازة. أجب بـ JSON بهذا الشكل بالضبط:\n"
        '{"title":"عنوان الدرس","overview":"فقرة من 3-4 جمل تعطي الفكرة العامة",'
        '"cards":[{"title":"عنوان المحور","text":"شرح واضح مفصل من 3-5 جمل بأسلوب مبسط","points":["نقطة محددة"],'
        '"example":"مثال من الدرس أو فارغ","tip":"طريقة سهلة للحفظ أو فارغ"}],'
        '"formulas":[{"name":"","expr":"","meaning":"معنى الرموز ووحداتها"}],'
        '"definitions":[{"term":"","def":""}],"mistakes":["خطأ شائع"],"exam_tips":["ما يُتوقع في الامتحان"]}\n'
        "القواعد: غطِّ كل أجزاء الدرس بترتيبها دون إهمال أي محور (من 5 إلى 12 بطاقة حسب الطول). كل نقطة محددة ومفيدة "
        "وليست عامة. احتفظ بالمصطلحات والأرقام والأسماء كما وردت. لا تؤلف معلومات غير موجودة. "
        "اترك formulas فارغة إن لم توجد قوانين.\n\nالدرس:\n" + ctx(), tokens=6000)


E = lambda x: html.escape(str(x or ""))
COLORS = ["#6366f1", "#10b981", "#f59e0b", "#ec4899", "#0ea5e9", "#8b5cf6"]
TTS_JS = """
function stopAll(){speechSynthesis.cancel();document.querySelectorAll('[data-orig]').forEach(function(e){e.innerHTML=e.dataset.orig})}
function speak(id){
  stopAll();var el=document.getElementById(id);if(!el)return;
  el.dataset.orig=el.innerHTML;var text=el.dataset.t||el.textContent;
  var parts=text.match(/[^.!؟؛:\\n]+[.!؟؛:]?/g)||[text];
  el.innerHTML=parts.map(function(p,i){return '<span data-i="'+i+'">'+p.replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</span>'}).join(' ');
  var v=speechSynthesis.getVoices().find(function(x){return x.lang.indexOf('ar')==0});
  parts.forEach(function(p,i){var u=new SpeechSynthesisUtterance(p.trim());u.lang='ar-SA';if(v)u.voice=v;u.rate=.9;
    u.onstart=function(){el.querySelectorAll('mark').forEach(function(m){m.outerHTML=m.innerHTML});
      var sp=el.querySelector('span[data-i="'+i+'"]');if(sp)sp.innerHTML='<mark>'+sp.innerHTML+'</mark>'};
    if(i==parts.length-1)u.onend=function(){el.innerHTML=el.dataset.orig};
    speechSynthesis.speak(u)})}
function speakAll(){stopAll();var t=[].map.call(document.querySelectorAll('.say'),function(e){return e.dataset.t||e.textContent}).join('. ');
  var u=new SpeechSynthesisUtterance(t);u.lang='ar-SA';u.rate=.9;speechSynthesis.speak(u)}
function fit(){try{window.frameElement.style.height=(document.documentElement.scrollHeight+10)+'px'}catch(e){}}
new ResizeObserver(fit).observe(document.body);window.addEventListener('load',fit);
"""
SUM_CSS = """
body{font-family:Tajawal,Segoe UI,Tahoma,sans-serif;direction:rtl;margin:0;padding:4px;line-height:1.9;background:transparent;color:#1e1b4b}
body.d{color:#eef0ff}
.box,.c{background:#fff;border-radius:16px;padding:16px;margin-bottom:12px;border:1px solid #e5e7eb;box-shadow:0 4px 18px rgba(99,102,241,.12)}
body.d .box,body.d .c{background:#1a1b30;border-color:#2c2e4d}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.c{border-inline-start:6px solid var(--c)}.c h3{margin:0 0 6px;color:var(--c)}
h2{margin:0 0 6px}li{margin:4px 0}
.f{background:#fef3c7;color:#78350f;border-radius:10px;padding:8px;margin:6px 0;font-weight:700;direction:ltr;text-align:center;font-size:18px}
.df{background:#d1fae5;color:#064e3b;border-radius:10px;padding:8px 12px;margin:6px 0}
.ex{background:rgba(14,165,233,.13);border-inline-start:4px solid #0ea5e9;border-radius:8px;padding:6px 10px;margin:6px 0}
.tp{background:rgba(245,158,11,.15);border-inline-start:4px solid #f59e0b;border-radius:8px;padding:6px 10px;margin:6px 0}
.wr{background:rgba(239,68,68,.12);border-inline-start:4px solid #ef4444;border-radius:8px;padding:6px 10px;margin:6px 0}
button{background:none;border:1px solid #6366f1;color:#6366f1;border-radius:20px;padding:2px 12px;cursor:pointer;font-family:inherit;font-size:13px;margin:2px}
mark{background:#fde68a;color:#000;border-radius:4px}
"""


def btn(i):
    return '<button onclick="speak(\'%s\')">🔊 استمع للشرح (صوت)</button>' % i


def summary_view(s):
    b = ['<div class="box"><h2>%s</h2>' % E(s.get("title"))]
    if s.get("overview"):
        b.append('<p id="ov" class="say" data-t="%s">%s</p>%s' % (E(s["overview"]), E(s["overview"]), btn("ov")))
    b.append('<button onclick="speakAll()">🔊 استمع للملخص كاملاً</button><button onclick="stopAll()">⏹ إيقاف</button></div>')
    b.append('<div class="grid">')
    for i, c in enumerate(s.get("cards") or []):
        pts = "".join("<li>%s</li>" % E(x) for x in c.get("points") or [])
        b.append('<div class="c" style="--c:%s"><h3>%d. %s</h3><p id="s%d" class="say" data-t="%s">%s</p><ul>%s</ul>%s%s%s</div>' % (
            COLORS[i % 6], i + 1, E(c.get("title")), i, E(c.get("text")), E(c.get("text")), pts,
            '<div class="ex">📌 <b>مثال:</b> %s</div>' % E(c["example"]) if c.get("example") else "",
            '<div class="tp">💡 %s</div>' % E(c["tip"]) if c.get("tip") else "", btn("s%d" % i)))
    b.append("</div>")
    if s.get("formulas"):
        b.append('<div class="box"><h3>📐 القوانين المهمة</h3>' + "".join(
            '<div><b>%s</b></div><div class="f">%s</div>%s' % (E(f.get("name")), E(f.get("expr")),
                                                              "<div>%s</div>" % E(f["meaning"]) if f.get("meaning") else "")
            for f in s["formulas"]) + "</div>")
    if s.get("definitions"):
        b.append('<div class="box"><h3>📖 التعاريف</h3>' + "".join(
            '<div class="df" id="d%d" data-t="%s"><b>%s:</b> %s</div>%s' % (
                i, E(d.get("term", "") + ": " + d.get("def", "")), E(d.get("term")), E(d.get("def")), btn("d%d" % i))
            for i, d in enumerate(s["definitions"])) + "</div>")
    if s.get("mistakes"):
        b.append('<div class="box"><h3>⚠️ أخطاء شائعة</h3>' + "".join('<div class="wr">%s</div>' % E(m) for m in s["mistakes"]) + "</div>")
    if s.get("exam_tips"):
        b.append('<div class="box"><h3>🎯 ما يُتوقع في الامتحان</h3><ul>' + "".join("<li>%s</li>" % E(m) for m in s["exam_tips"]) + "</ul></div>")
    page = ('<html dir="rtl"><head><meta charset="utf-8"><style>' + SUM_CSS + '</style></head><body class="%s">'
            % ("d" if S.get("dark") else "") + "".join(b) + "<script>" + TTS_JS + "</script></body></html>")
    components.html(page, height=1100, scrolling=True)


def summary_md(s):
    o = [f"# {s.get('title', '')}", s.get("overview", "")]
    for c in s.get("cards") or []:
        o += [f"\n## {c.get('title', '')}", c.get("text", "")] + ["- " + p for p in c.get("points") or []]
        if c.get("example"):
            o.append("**مثال:** " + c["example"])
        if c.get("tip"):
            o.append("💡 " + c["tip"])
    if s.get("formulas"):
        o.append("\n## القوانين")
        o += [f"- {f.get('name', '')}: `{f.get('expr', '')}` {f.get('meaning', '')}" for f in s["formulas"]]
    if s.get("definitions"):
        o.append("\n## التعاريف")
        o += [f"- **{d.get('term', '')}:** {d.get('def', '')}" for d in s["definitions"]]
    return "\n".join(o)


def flip_card(front, back):
    css = ("body{margin:0;font-family:Tajawal,Tahoma,sans-serif;direction:rtl}.w{perspective:1000px;height:220px;cursor:pointer}"
           ".i{position:relative;width:100%;height:100%;transition:transform .6s;transform-style:preserve-3d}.w.on .i{transform:rotateY(180deg)}"
           ".s{position:absolute;inset:0;backface-visibility:hidden;border-radius:18px;display:flex;align-items:center;justify-content:center;"
           "text-align:center;padding:20px;font-size:22px;font-weight:700;color:#fff;background:linear-gradient(135deg,#6a11cb,#2575fc);box-sizing:border-box}"
           ".b{transform:rotateY(180deg);background:linear-gradient(135deg,#059669,#10b981)}")
    components.html("<style>" + css + "</style><div class='w' onclick=\"this.classList.toggle('on')\"><div class='i'>"
                    "<div class='s'>" + E(front) + "</div><div class='s b'>" + E(back) + "</div></div></div>", height=240)


# ---------- ملخص سريع بدون ذكاء اصطناعي + أسئلة فورية ----------
STOP = set("في من على إلى الى عن مع هذا هذه ذلك تلك التي الذي الذين أن إن كان كانت يكون هو هي هم ما لا لم لن قد كل بعد قبل عند أو ثم كما حتى إذا لكن غير بين هناك أي and the of to in is".split())
BAD_START = ("هذا", "هذه", "ذلك", "تلك", "هو ", "هي ", "هم ", "لذلك", "كذلك", "أيضا", "كما", "حيث", "ثم", "لكن",
             "إذن", "وهو", "وهي", "وهذا", "وهذه", "ولذلك", "بذلك", "وبذلك")
LET = "\u0600-\u06FFA-Za-z"


def _words(x):
    return [w for w in re.findall(rf"[{LET}]{{3,}}", x.lower()) if w not in STOP]


def _clean(text):
    lines = [x.strip() for x in text.splitlines()]
    cnt = Counter(x for x in lines if x)
    keep = []
    for x in lines:
        if len(x) <= 2 or re.fullmatch(r"[\d\s./\-–]+", x) or (cnt[x] >= 3 and len(x) < 60):
            continue
        if len(x.split()) <= 5 and x[-1] not in ".!؟?؛":
            x += " ."
        keep.append(x)
    return " ".join(keep)


def _prep(text):
    text = re.sub(r"\s+", " ", _clean(text))
    sents, seen = [], set()
    for x in (y.strip() for y in re.split(r"(?<=[.!؟?؛])\s+", text)):
        if 6 <= len(x.split()) <= 60 and x not in seen:
            seen.add(x)
            sents.append(x)
    if len(sents) < 5:
        ws = text.split()
        sents = [" ".join(ws[i:i + 30]) for i in range(0, len(ws), 30)]
    return sents, Counter(w for x in sents for w in _words(x))


def quick_summary(text, ratio=0.4):
    sents, freq = _prep(text)
    sc = {i: sum(freq[w] for w in _words(x)) / (len(_words(x)) ** 0.5) for i, x in enumerate(sents) if _words(x)}
    top = []
    for g in range(0, len(sents), 8):
        idx = sorted((i for i in range(g, min(g + 8, len(sents))) if i in sc), key=lambda i: -sc[i])
        top += idx[:max(1, round(len(idx) * ratio))]
    keys = "، ".join(w for w, _ in freq.most_common(12))
    return "### 🔑 الكلمات المفتاحية\n" + keys + "\n\n### 📌 الملخص\n" + "\n".join("- " + sents[i] for i in sorted(top))


def _sim(a, b):
    return abs(len(a) - len(b)) + (0 if a.startswith("ال") == b.startswith("ال") else 3)


def quick_items(kind, n):
    lvl = S.diff
    sents, freq = _prep(S.text)
    W = [set(_words(y)) for y in sents]
    T = [re.findall(rf"[{LET}]+", y) for y in sents]
    pool = [w for w, _ in freq.most_common(150) if len(w) >= 4]
    order = list(range(len(sents)))
    random.shuffle(order)
    out = []
    for j in order:
        x = sents[j]
        if not 50 <= len(x) <= 220 or x.startswith(BAD_START):
            continue
        toks = T[j]
        ws = [w for w in dict.fromkeys(toks) if len(w) >= 4 and freq.get(w, 0) > 0]
        if len(ws) < 3:
            continue
        ws.sort(key=lambda w: -freq[w])
        ans = ws[0] if lvl == "سهل" else ws[min(1, len(ws) - 1)] if lvl == "متوسط" else ws[len(ws) // 2]
        pat = re.compile(rf"(?<![{LET}]){re.escape(ans)}(?![{LET}])")
        if not pat.search(x):
            continue
        ctxw = set(_words(x)) - {ans}

        def ok(w):
            return (w != ans and len(w) >= 4 and w not in x
                    and not any(w in W[k] and len(ctxw & W[k]) >= 2 for k in range(len(sents))))

        i = toks.index(ans)
        prev, nxt = (toks[i - 1] if i else None), (toks[i + 1] if i + 1 < len(toks) else None)
        slot, both = Counter(), Counter()
        for k, tk in enumerate(T):
            if k != j:
                for p, t in enumerate(tk):
                    if t == ans or len(t) < 4:
                        continue
                    a1 = bool(prev and p and tk[p - 1] == prev)
                    a2 = bool(nxt and p + 1 < len(tk) and tk[p + 1] == nxt)
                    if a1 and a2:
                        both[t] += 1
                    if a1 or a2:
                        slot[t] += 1
        both_ok = [w for w in both if ok(w)]
        random.shuffle(both_ok)
        slot_ok = both_ok + [w for w, _ in slot.most_common(12) if w not in both_ok and ok(w)]
        near = set().union(*W[max(0, j - 6):j + 7]) if lvl == "صعب" else set()
        cand = [w for w in (list(near) if len(near) > 8 else pool) if w not in slot_ok and ok(w)]
        if lvl == "سهل":
            random.shuffle(cand)
        else:
            cand.sort(key=lambda w: _sim(w, ans))
            cand = cand[:8]
            random.shuffle(cand)
        others = (slot_ok + cand)[:3]
        blank = pat.sub("_____", x)
        if kind == "flash":
            it = {"q": blank, "a": ans}
        elif kind == "fill":
            it = {"q": blank, "model": ans, "accept": [ans]}
        elif kind == "mcq":
            if len(others) < 3:
                continue
            opts = others + [ans]
            random.shuffle(opts)
            it = {"q": "أكمل الفراغ: " + blank, "options": opts, "a": opts.index(ans), "why": ""}
        elif kind == "tf":
            if len(out) % 2 == 1 and both_ok:
                it = {"q": pat.sub(both_ok[0], x), "a": False, "why": f"الصحيح: «{ans}»."}
            else:
                it = {"q": x, "a": True, "why": "العبارة صحيحة."}
        else:
            nx = sents[min(j + 1, len(sents) - 1)] if lvl == "صعب" else ""
            it = {"q": f"اشرح باختصار ما ورد في الدرس عن: «{ans}»", "model": (x + " " + nx).strip()}
        it.update(kind="written" if kind == "written" else kind, src=x)
        out.append(it)
        if len(out) >= n:
            break
    return out


# ---------- توليد الأسئلة بالذكاء الاصطناعي (كل الأنواع) ----------
KT = {"mcq": "اختيار من متعدد", "tf": "صح أو خطأ", "fill": "أكمل الفراغ", "written": "سؤال كتابي / موضوع",
      "problem": "مسألة", "flash": "بطاقة"}
SPECS = {
    "flash": '{"items":[{"q":"سؤال قصير","a":"جواب مختصر","topic":""}]}',
    "tf": '{"items":[{"q":"عبارة","a":true,"why":"تفسير قصير","topic":""}]}',
    "mcq": '{"items":[{"q":"سؤال","options":["أ","ب","ج","د"],"a":0,"why":"سبب صحة الصحيح وخطأ الباقي","topic":""}]}',
    "fill": '{"items":[{"q":"جملة فيها ____ مكان الكلمة","model":"الإجابة","accept":["صيغ مقبولة"],"topic":""}]}',
    "written": '{"items":[{"q":"سؤال (علّل/اشرح/قارن/ناقش/موضوع)","model":"إجابة نموذجية مفصلة","rubric":["نقطة تصحيح"],"topic":""}]}',
    "problem": '{"items":[{"q":"مسألة بمعطيات واضحة","model":"الحل خطوة بخطوة: المعطيات، القانون، التعويض، النتيجة مع الوحدة","rubric":["خطوة بعلامتها"],"topic":""}]}',
}
RULES = {
    "mcq": "4 خيارات بالضبط، واحد صحيح، والمشتتات من أخطاء شائعة ومعقولة، ولا تستخدم «كل ما سبق».",
    "tf": "نحو نصفها خطأ، والخطأ دقيق ومقنع وليس واضحاً.",
    "fill": "كل سؤال جملة واحدة فيها ____ مكان مصطلح مهم، وضع في accept كل الصيغ المقبولة.",
    "written": "أسئلة تحتاج جملة إلى فقرة (علّل، اشرح، قارن، ناقش، اكتب موضوعاً)، مع إجابة نموذجية وسلّم تصحيح من 3-6 نقاط.",
    "problem": "مسائل تطبيقية بمعطيات واضحة (رقمية إن سمحت المادة)، والحل كاملاً بالخطوات مع التحقق من الحسابات مرتين.",
    "flash": "سؤال قصير وجواب مختصر عن مصطلح أو قانون.",
}


def validate(pairs):
    good = []
    for k, it in pairs:
        try:
            if k in ("short", "essay"):
                k = "written"
            assert k in KT and isinstance(it, dict)
            it["kind"] = k
            assert str(it["q"]).strip()
            if k == "tf":
                if isinstance(it["a"], str):
                    it["a"] = it["a"].strip() in ("صح", "صحيح", "true", "True")
                assert isinstance(it["a"], bool)
            elif k == "mcq":
                if isinstance(it["a"], str) and it["a"] in it["options"]:
                    it["a"] = it["options"].index(it["a"])
                assert len(it["options"]) >= 2 and 0 <= int(it["a"]) < len(it["options"])
                it["a"] = int(it["a"])
            elif k == "fill":
                ac = [str(x) for x in (it.get("accept") or [])]
                m = str(it.get("model") or (ac[0] if ac else "")).strip()
                assert m
                it["model"], it["accept"] = m, ac + [m]
            elif k in ("written", "problem"):
                assert str(it["model"]).strip()
            else:
                assert str(it["a"]).strip()
            good.append(it)
        except Exception:
            continue
    return good


def gen(kind, n):
    d = jask(f"اعتماداً على الدرس التالي فقط، أنشئ {n} عنصراً من نوع «{KT[kind]}» بمستوى صعوبة: {S.diff}، بأسلوب الامتحانات "
             f"الرسمية، موزعة على محاور الدرس المختلفة دون تكرار. {RULES[kind]}\nأعد JSON فقط بهذه الصيغة:\n{SPECS[kind]}"
             f"\n\nالدرس:\n{ctx()}", tokens=min(8000, 1500 + n * 450))
    return validate([(kind, it) for it in (d.get("items") or d.get("questions") or [])])


def parse_bridge(kind, raw):
    d = parse_json(raw)
    if kind == "image":
        pairs = [(it.get("kind"), it) for it in d["questions"]]
    elif kind == "exam":
        pairs = [(k, it) for k in ("tf", "mcq", "written") for it in d.get(k, [])]
    else:
        pairs = [(kind, it) for it in d["items"]]
    return validate(pairs)


# ---------- بنك الأسئلة ----------
KINDS = {"اختيار من متعدد": "mcq", "صح وخطأ": "tf", "أكمل الفراغ": "fill", "كتابي": "written", "مسألة": "problem",
         "بطاقات": "flash"}


def _bpath():
    return BANKS / (lid(S.text) + ".json")


def load_bank():
    if "bank" not in S:
        d = jload(_bpath(), {})
        S.bank, S.nb = d.get("items", []), d.get("nb", 0)


def save_bank():
    try:
        BANKS.mkdir(exist_ok=True)
        jsave(_bpath(), {"items": S.bank, "nb": S.nb})
    except Exception:
        st.warning("تعذر حفظ البنك على القرص.")


def add_to_bank(new):
    seen = {re.sub(r"\W+", "", x["q"]) for x in S.bank}
    added = 0
    for it in new:
        key = re.sub(r"\W+", "", str(it["q"]))
        if key in seen:
            continue
        if it["kind"] == "mcq":
            opts = [str(o).strip() for o in it["options"]]
            if len(opts) != 4 or len(set(opts)) != 4 or any("ما سبق" in o for o in opts):
                continue
            right = opts[int(it["a"])]
            random.shuffle(opts)
            it["options"], it["a"] = opts, opts.index(right)
        seen.add(key)
        S.bank.append(it)
        added += 1
    return added


def batch_prompt(pick):
    n = len(S.text)
    start = 0 if n <= 20000 else (S.nb * 12000) % (n - 20000 + 1)
    prev = "؛ ".join(" ".join(q["q"].split()[:7]) for q in S.bank[-60:])
    per = max(1, 40 // len(pick))
    return (
        f"أنت معلم خبير تضع امتحانات رسمية. اعتماداً على الدرس التالي فقط، ضع 40 سؤالاً جديداً، "
        f"نحو {per} سؤالاً من كل نوع من هذه الأنواع: {'، '.join(pick)}.\n"
        "قواعد صارمة:\n"
        "- أسئلة جديدة بصياغتك، ولا تنسخ جملاً من الدرس حرفياً. اعتمد على الفهم والتطبيق والاستنتاج والمقارنة.\n"
        "- الاختيار من متعدد (mcq): 4 خيارات بالضبط، واحد صحيح فقط، والباقي مضلِّل ومعقول، ولا تستخدم «كل ما سبق».\n"
        "- صح وخطأ (tf): نحو نصفها خطأ، والخطأ دقيق ومقنع.\n"
        "- أكمل الفراغ (fill): جملة فيها ____ وفي model الإجابة وفي accept الصيغ المقبولة.\n"
        "- الكتابي (written): سؤال يحتاج جملة أو فقرة مع إجابة نموذجية وrubric.\n"
        "- المسألة (problem): معطيات واضحة والحل خطوة بخطوة في model.\n"
        "- البطاقات (flash): سؤال قصير وجواب مختصر.\n"
        f"- غطِّ أجزاء الدرس المختلفة، بمستوى صعوبة: {S.diff}.\n"
        + (f"- الأسلوب المطلوب: {S.get('style')}.\n" if S.get("style") else "")
        + (f"- لا تكرر هذه الأسئلة السابقة: {prev}\n" if prev else "")
        + "- تأكد من صحة كل إجابة بالرجوع إلى الدرس.\n"
        'أعد JSON فقط بهذا الشكل ودون أي نص خارجه ولا علامات ```:\n'
        '{"questions":[{"kind":"mcq","q":"","options":["","","",""],"a":0,"why":""},'
        '{"kind":"tf","q":"","a":true,"why":""},{"kind":"fill","q":"","model":"","accept":[""]},'
        '{"kind":"written","q":"","model":"","rubric":[""]},{"kind":"problem","q":"","model":"","rubric":[""]},'
        '{"kind":"flash","q":"","a":""}]}\n\nالدرس:\n' + S.text[start:start + 20000])


def bank_items(kind):
    load_bank()
    if not S.bank:
        st.info("ابنِ بنك الأسئلة أولاً من قسم 🏦 بنك الأسئلة.")
        st.stop()
    pool = [x for x in S.bank if (x["kind"] != "flash" if kind in ("exam", "mix") else x["kind"] == kind)]
    if not pool:
        st.info("لا توجد في البنك أسئلة من هذا النوع. أضف دفعة تتضمنه من قسم 🏦.")
        st.stop()
    sig = f"{len(S.bank)}_{S.get('nq', 20)}"
    if S.get("sig") != sig:
        S.sig = sig
        S.gen += 1
        S.fi, S.fk, S.fs = 0, 0, False
    ck = f"{kind}b{S.gen}"
    if ck not in S:
        S[ck] = random.sample(pool, min(len(pool), S.get("nq", 20)))
    st.caption(f"في البنك {len(pool)} سؤالاً من هذا النوع، والمعروض الآن {len(S[ck])}.")
    return S[ck]


# ---------- الامتحانات الوزارية ----------
SUBJECTS = {
    "اللغة العربية": (
        "القسم 1 (نص): اكتب نصاً جديداً من 150 إلى 250 كلمة (أدبي أو علمي أو اجتماعي) قريباً من موضوع الدرس، "
        "ضعه في passage، وتحته 6 أسئلة: فهم واستيعاب (mcq وwritten)، فكرة النص، معنى كلمة، استخراج، رأيك.\n"
        "القسم 2 (القواعد): 6 أسئلة نحو وصرف (إعراب، استخراج، تحويل، ضبط بالشكل) من الدرس.\n"
        "القسم 3 (البلاغة والأدب): 4 أسئلة (تشبيه، استعارة، كناية، تذوق أدبي).\n"
        "القسم 4 (التعبير): موضوع تعبير واحد written، وفي model عناصره وأفكاره الأساسية."),
    "العلوم / الأحياء": (
        "القسم 1 (رسم): ضع في svg رسماً لجزء من الدرس بأجزاء مرقّمة، وتحته أسئلة: سمِّ الأجزاء المرقمة، وظيفة الجزء، وmcq.\n"
        "القسم 2: 8 أسئلة mcq بمشتتات من أخطاء شائعة.\n"
        "القسم 3: 5 أسئلة tf مع تصحيح الخطأ في why.\n"
        "القسم 4: علّل (3) وقارن (2) من نوع written.\n"
        "القسم 5: سؤال تفكير عن موقف أو تجربة جديدة written."),
    "الفيزياء": (
        "القسم 1 (مفاهيم): 6 أسئلة mcq و4 tf.\n"
        "القسم 2 (مسائل): 4 مسائل من نوع problem متدرجة الصعوبة. في q المعطيات والمطلوب، وفي model الحل بالخطوات: "
        "المعطيات، القانون، التعويض مع الوحدات، النتيجة. تحقق من الحسابات مرتين. أضف svg للمسائل التي تحتاج شكلاً.\n"
        "القسم 3: 3 أسئلة تعليل أو تفسير ظاهرة written."),
    "الكيمياء": (
        "القسم 1: 6 mcq و4 tf.\n"
        "القسم 2: معادلات وتسمية وموازنة (written).\n"
        "القسم 3: 3 مسائل problem (مولات، تراكيز، اتزان...) بحل مفصل وتحقق من الحسابات.\n"
        "القسم 4: 3 أسئلة علّل."),
    "الرياضيات": (
        "القسم 1: 6 أسئلة mcq سريعة.\n"
        "القسم 2: 6 مسائل problem متدرجة، والحل كاملاً بالخطوات في model، وتحقق من كل نتيجة.\n"
        "القسم 3: مسألة هندسية أو تطبيقية مع svg."),
    "اللغة الإنكليزية": (
        "كل النصوص والأسئلة بالإنكليزية.\n"
        "Section 1 (Reading): نص جديد من 200 إلى 300 كلمة في passage، وتحته 8 أسئلة (mcq، tf مع التبرير، written).\n"
        "Section 2 (Vocabulary): 5 أسئلة.\n"
        "Section 3 (Grammar): 8 أسئلة (mcq وتحويل جمل written).\n"
        "Section 4 (Writing): كتابة فقرة أو رسالة written، وفي model نموذج إجابة."),
    "اللغة الفرنسية": (
        "كل النصوص والأسئلة بالفرنسية.\n"
        "Partie 1 (Texte): نص جديد من 150 إلى 250 كلمة في passage، و7 أسئلة compréhension (mcq وwritten).\n"
        "Partie 2 (Vocabulaire): 5 أسئلة.\n"
        "Partie 3 (Grammaire et conjugaison): 8 أسئلة.\n"
        "Partie 4 (Production écrite): موضوع كتابة واحد مع نموذج إجابة."),
    "الاجتماعيات (تاريخ / جغرافيا)": (
        "القسم 1: نص أو وثيقة في passage (أو خريطة مبسطة في svg) وتحته 5 أسئلة استنتاج وتحليل.\n"
        "القسم 2: 8 mcq و5 tf.\n"
        "القسم 3: علّل (3)، اذكر (2)، قارن (2)، من نوع written."),
    "مادة أخرى (مدرسية أو جامعية)": (
        "قسّم الامتحان إلى 3 إلى 5 أقسام منطقية تناسب طبيعة المادة، وضع نصاً أو رسماً أو مسألة حيث يلزم، "
        "وتنوّع بين mcq وtf وfill وwritten وproblem."),
}


def _epath():
    return BANKS / (lid(S.text) + "_exams.json")


def load_exams():
    if "exams" not in S:
        S.exams = jload(_epath(), [])


def save_exams():
    try:
        BANKS.mkdir(exist_ok=True)
        jsave(_epath(), S.exams)
    except Exception:
        st.warning("تعذر حفظ الامتحانات على القرص.")


def exam_prompt(subj, lvl, sample):
    t = len(S.text)
    start = 0 if t <= 20000 else (len(S.exams) * 12000) % (t - 20000 + 1)
    p = (f"أنت عضو لجنة وضع أسئلة امتحانات وزارية رسمية. ضع امتحاناً وزارياً كاملاً لمادة «{subj}»"
         + (f" للصف والمنهج: {lvl}" if lvl else "")
         + f"، بمستوى صعوبة: {S.diff}، ومدته ساعتان تقريباً، اعتماداً على المنهج الوارد في الدرس أدناه.\n\n"
         "هيكل الامتحان المطلوب:\n" + SUBJECTS[subj] + "\n\n"
         "قواعد الجودة (صارمة):\n"
         "- صياغة وزارية رسمية (علّل، قارن، استنتج، ما المقصود، ماذا يحدث لو...) وليست نسخاً من الدرس.\n"
         "- توزيع الصعوبة: 30% مباشر، 40% تطبيق، 30% تفكير عليا.\n"
         "- mcq: 4 خيارات بالضبط، واحد صحيح، والمشتتات من أخطاء الطلاب الشائعة، ولا تستخدم «كل ما سبق».\n"
         "- tf: نحو نصفها خطأ، والخطأ دقيق ومقنع.\n"
         "- مجموع marks في الامتحان كله = 100، وتعطى المسائل والتعبير درجات أكبر.\n"
         "- في why وmodel اكتب التفسير أو الإجابة النموذجية بدقة، وأضف rubric لأسئلة written وproblem، وتأكد من صحة كل حساب.\n"
         "- ضع في كل سؤال حقل topic باسم المحور أو الدرس الذي يقيسه.\n"
         "- للرسم: ضع في svg كود SVG كاملاً وصالحاً في سطر واحد (استعمل علامات الاقتباس المفردة ' داخل SVG ولا تستعمل \" أبداً، "
         "viewBox='0 0 400 300' وخلفية بيضاء وخطوط واضحة)، وضع أرقاماً أو أحرفاً على الأجزاء المطلوب تسميتها ولا تكتب أسماءها. "
         "إن لم تستطع فاترك svg فارغاً واكتب وصفاً دقيقاً للشكل في figure_desc. بدون رسم اترك الحقلين فارغين.\n"
         "- أنواع الأسئلة المسموحة فقط: mcq وtf وfill وwritten وproblem.\n")
    if sample.strip():
        p += "- قلّد أسلوب وتوزيع وصياغة هذا النموذج الوزاري السابق دون نسخ أسئلته:\n" + sample.strip()[:4000] + "\n"
    p += ('\nأعد JSON فقط ودون أي نص خارجه ولا علامات ```:\n'
          '{"subject":"","sections":[{"title":"","passage":"","svg":"","figure_desc":"","questions":['
          '{"kind":"mcq","q":"","options":["","","",""],"a":0,"why":"","marks":2,"topic":""},'
          '{"kind":"tf","q":"","a":true,"why":"","marks":1,"topic":""},'
          '{"kind":"fill","q":"","model":"","accept":[""],"marks":2,"topic":""},'
          '{"kind":"written","q":"","model":"","rubric":[""],"marks":4,"topic":""},'
          '{"kind":"problem","q":"","model":"","rubric":[""],"marks":8,"topic":""}]}]}\n\nالدرس:\n' + S.text[start:start + 20000])
    return p


def parse_exam(raw):
    raw = re.sub(r"```(?:json)?", "", raw)
    dec = json.JSONDecoder(strict=False)
    objs, i = [], 0
    while True:
        j = raw.find("{", i)
        if j < 0:
            break
        try:
            o, e = dec.raw_decode(raw, j)
            objs.append(o)
            i = e
        except json.JSONDecodeError:
            i = j + 1
    raw_secs, loose, subject = [], [], ""
    for o in objs:
        if not isinstance(o, dict):
            continue
        subject = subject or str(o.get("subject") or "")
        if isinstance(o.get("sections"), list):
            raw_secs += [x for x in o["sections"] if isinstance(x, dict)]
        elif isinstance(o.get("questions") or o.get("items"), list):
            raw_secs.append({**o, "questions": o.get("questions") or o.get("items")})
        elif "kind" in o and "q" in o:
            loose.append(o)
    if loose:
        raw_secs.append({"title": "", "questions": loose})
    assert raw_secs, "لم أجد أي JSON صالح في الإجابة"
    secs = []
    for s in raw_secs:
        qlist = []
        for q in s.get("questions", []):
            if isinstance(q, dict):
                if q.get("kind") == "flash":
                    q = {**q, "kind": "written", "model": q.get("a", "")}
                qlist.append((q.get("kind"), q))
        qs = validate(qlist)
        if not qs:
            continue
        svg = str(s.get("svg") or "").strip()
        if svg:
            try:
                if "xmlns=" not in svg:
                    svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
                xml_et.fromstring(svg)
                assert "<script" not in svg.lower() and "onload" not in svg.lower()
            except Exception:
                svg = ""
        secs.append({"title": str(s.get("title") or ""), "passage": str(s.get("passage") or ""), "svg": svg,
                     "figure_desc": str(s.get("figure_desc") or ""), "questions": qs})
    assert secs, "لا توجد أسئلة صالحة"
    return {"subject": subject or "امتحان", "sections": secs}


def render_section(s):
    if s.get("title"):
        st.subheader(s["title"])
    if s.get("passage"):
        txt = html.escape(s["passage"]).replace("\n", "<br>")
        st.markdown(f'<div style="background:#f5f5f5;color:#222;border-right:5px solid #2575fc;border-radius:12px;'
                    f'padding:16px;line-height:2;font-size:{S.fsize}px;margin-bottom:12px">{txt}</div>',
                    unsafe_allow_html=True)
    if s.get("svg"):
        b = base64.b64encode(s["svg"].encode("utf-8")).decode()
        st.markdown(f'<div style="background:#fff;border-radius:12px;padding:8px;text-align:center;margin-bottom:12px">'
                    f'<img src="data:image/svg+xml;base64,{b}" style="max-width:100%;height:auto"></div>',
                    unsafe_allow_html=True)
    elif s.get("figure_desc"):
        st.info("🖼️ الشكل: " + s["figure_desc"])


# ---------- المؤقت ----------
if hasattr(st, "fragment"):
    @st.fragment(run_every=1)
    def timer_frag(dl, k):
        left = int(dl - time.time())
        if left <= 0 or S.get(k + "done"):
            S[k + "done"] = True
            st.rerun()
        st.markdown(f'<div class="timer">⏱ {left // 60:02d}:{left % 60:02d}</div>', unsafe_allow_html=True)


def timer_gate(k, default_min=60):
    if S.get(k + "t0") is None:
        c1, c2 = st.columns(2)
        use = c1.checkbox("⏱ تفعيل المؤقت", True, key=k + "use")
        mins = c2.number_input("مدة الامتحان بالدقائق", 5, 240, default_min, key=k + "mins")
        if st.button("🚀 ابدأ الامتحان", key=k + "go"):
            S[k + "t0"] = time.time()
            S[k + "dl"] = time.time() + mins * 60 if use else None
            st.rerun()
        return False, None
    dl = S.get(k + "dl")
    if dl and not S.get(k + "done"):
        if hasattr(st, "fragment"):
            timer_frag(dl, k)
        else:
            left = max(0, int(dl - time.time()))
            components.html(f"<div style='font:800 28px sans-serif;text-align:center;color:#6a11cb'>⏱ <span id=t></span></div>"
                            f"<script>var e=Date.now()+{left}*1000;setInterval(function(){{var l=Math.max(0,Math.round((e-Date.now())/1000));"
                            f"document.getElementById('t').textContent=('0'+Math.floor(l/60)).slice(-2)+':'+('0'+l%60).slice(-2)}},500)</script>", height=60)
    return True, dl


# ---------- التصحيح والعرض ----------
def norm(s):
    s = re.sub(r"[\u064B-\u0652\u0640]", "", str(s or ""))
    return re.sub(r"\s+", " ", s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")).strip().lower()


def fill_ok(it, a):
    n = norm(a)
    return bool(n) and any(norm(x) == n for x in list(it.get("accept") or []) + [it.get("model", "")])


def kw_grade(it, a):
    ks = set(_words(it["model"]))
    hit = len(ks & set(_words(a))) / max(1, len(ks))
    return {"score": min(10, round(hit * {"سهل": 14, "متوسط": 12, "صعب": 10}[S.diff])),
            "feedback": f"تصحيح تقريبي بالكلمات المفتاحية: غطّيت {hit * 100:.0f}%. فعّل مفتاح الذكاء الاصطناعي لتصحيح أدق."}


def ensure_grades(its, k):
    todo = [(i, it) for i, it in enumerate(its) if it["kind"] in ("written", "problem") and f"{k}{i}g" not in S
            and (it["kind"] == "written" or has_ai())]
    pend = []
    for i, it in todo:
        a = str(S.get(f"{k}{i}", "")).strip()
        if not a:
            S[f"{k}{i}g"] = {"score": 0, "feedback": "لم تكتب إجابة."}
        else:
            pend.append((i, it, a))
    if pend and has_ai():
        with st.spinner("أصحّح إجاباتك الكتابية..."):
            for c in range(0, len(pend), 4):
                chunk = pend[c:c + 4]
                d = jask("أنت معلم مصحّح عادل ودقيق. صحّح إجابات الطالب مقارنةً بالإجابة النموذجية وسلّم التصحيح. أعطِ لكل إجابة "
                         "score من 0 إلى 10 (يجوز الكسور للإجابة الناقصة) وfeedback قصيراً بالعربية يبيّن ما أصاب فيه وما نقص أو أخطأ فيه. "
                         "لا تمنح درجة لإجابة خارجة عن الموضوع. في المسائل راعِ الطريقة والنتيجة والوحدة.\n"
                         'أعد JSON فقط: {"results":[{"i":0,"score":0,"feedback":""}]} حيث i هو رقم الإجابة في القائمة التالية.\n'
                         + json.dumps([{"i": n, "q": it["q"], "model": it["model"], "rubric": it.get("rubric"), "answer": a}
                                       for n, (_, it, a) in enumerate(chunk)], ensure_ascii=False), tokens=2500, soft=True)
                res = {int(r.get("i", -1)): r for r in (d or {}).get("results", []) if isinstance(r, dict)}
                for n, (i, it, a) in enumerate(chunk):
                    r = res.get(n)
                    S[f"{k}{i}g"] = ({"score": max(0, min(10, float(r.get("score", 0)))), "feedback": r.get("feedback", "")}
                                     if r else kw_grade(it, a))
    else:
        for i, it, a in pend:
            S[f"{k}{i}g"] = kw_grade(it, a)


def _w(it):
    try:
        return max(0.1, float(it.get("marks") or 1))
    except Exception:
        return 1.0


def certificate(pct, stats):
    label = "ممتاز 🏆" if pct >= 90 else "جيد جداً 🌟" if pct >= 75 else "جيد 👍" if pct >= 60 else "يحتاج إلى مراجعة 📚"
    st.markdown(f'<div class="cert"><h2>🏅 شهادة النتيجة</h2><h1>{pct:.0f} / 100</h1><p>{label}</p></div>', unsafe_allow_html=True)
    for t, (g, w) in sorted(stats.items(), key=lambda x: x[1][0] / x[1][1]):
        st.write(f"**{t}** — {g / w * 100:.0f}%")
        st.progress(min(1.0, g / w))
    strong = [t for t, (g, w) in stats.items() if g / w >= 0.7]
    weak = [t for t, (g, w) in stats.items() if g / w < 0.7]
    st.success("💪 نقاط القوة: " + ("، ".join(strong) or "—"))
    st.warning("📚 دروس ومحاور للمراجعة: " + ("، ".join(weak) or "لا شيء، أحسنت!"))


def show(its, k, pre=None, topics=None, deadline=None):
    done = S.get(k + "done", False)
    if deadline and not done and time.time() > deadline:
        S[k + "done"] = done = True
    if done:
        ensure_grades(its, k)
    got = tot = 0.0
    stats = {}
    for i, it in enumerate(its):
        if pre and i in pre:
            pre[i]()
        key = f"{k}{i}"
        w = _w(it)
        tot += w
        st.markdown(f"**{i + 1}. {it['q']}**" + (f"  ({w:g} درجة)" if it.get("marks") else ""))
        kind = it["kind"]
        if kind == "tf":
            a = st.radio("ج", ["صح", "خطأ"], index=None, key=key, horizontal=True, label_visibility="collapsed", disabled=done)
            pts = float(a is not None and (a == "صح") == bool(it["a"]))
            note = it.get("why", "")
        elif kind == "mcq":
            a = st.radio("ج", it["options"], index=None, key=key, label_visibility="collapsed", disabled=done)
            right = it["options"][int(it["a"]) % len(it["options"])]
            pts = float(a == right)
            note = f"الصحيح: {right}. {it.get('why', '')}"
        elif kind == "fill":
            a = st.text_input("إجابتك", key=key, disabled=done)
            pts = float(fill_ok(it, a))
            note = f"الإجابة: {it['model']}"
        elif kind == "problem":
            a = st.text_area("حلّك (المعطيات، القانون، الخطوات، النتيجة)", key=key, disabled=done, height=160)
            pts, note = 0.0, ""
            if done:
                if has_ai():
                    g = S[key + "g"]
                    pts = float(g.get("score", 0)) / 10
                    note = f"{g.get('feedback', '')}\n\nالحل النموذجي:\n\n{it['model']}"
                else:
                    s = st.select_slider("قيّم حلّك بعد مقارنته بالحل النموذجي (%)", [0, 25, 50, 75, 100], 0, key=key + "s")
                    pts = s / 100
                    note = f"الحل النموذجي:\n\n{it['model']}"
        else:
            a = st.text_area("إجابتك", key=key, disabled=done)
            pts, note = 0.0, ""
            if done:
                g = S[key + "g"]
                pts = float(g.get("score", 0)) / 10
                note = f"{g.get('feedback', '')}\n\nالإجابة النموذجية: {it['model']}"
                if it.get("rubric"):
                    note += "\n\nسلّم التصحيح: " + "، ".join(map(str, it["rubric"]))
        if done:
            got += pts * w
            tp = (topics[i] if topics else it.get("topic")) or KT.get(kind, "عام")
            g0, w0 = stats.get(tp, (0.0, 0.0))
            stats[tp] = (g0 + pts * w, w0 + w)
            (st.success if pts >= 0.7 else st.error)(("✅ " if pts >= 0.7 else "❌ ") + note + (f"\n\n📖 من الدرس: {it['src']}" if it.get("src") else ""))
    if done:
        pct = got / tot * 100
        st.metric("درجتك من 100", f"{pct:.0f}")
        if not S.get(k + "paid"):
            S[k + "paid"] = True
            add_xp(round(got / tot * len(its) * 10))
            if pct >= 80:
                st.balloons()
        if len(its) >= 6:
            certificate(pct, stats)
        else:
            st.success("🏆 أداء أسطوري! واصل!") if pct >= 80 else st.info("💪 جيد! راجع الأخطاء وأعد المحاولة.")
    elif st.button("✅ صحّح إجاباتي", key=k + "b"):
        S[k + "done"] = True
        st.rerun()


def flash(its):
    i, n = S.get("fi", 0), len(its)
    if i >= n:
        st.success(f"أنهيت البطاقات! عرفت {S.get('fk', 0)} 🎉")
        return
    st.progress(i / n)
    it = its[i]
    flip_card(it["q"], it["a"])
    st.caption(f"بطاقة {i + 1} من {n} — اضغط على البطاقة لقلبها ثم قيّم حفظك:")
    c1, c2, c3 = st.columns(3)
    if c1.button("😓 صعب"):
        its.insert(min(i + 3, len(its)), it)
        S.fi = i + 1
        add_xp(1)
        st.rerun()
    if c2.button("😐 متوسط"):
        its.insert(min(i + 8, len(its)), it)
        S.fi = i + 1
        add_xp(3)
        st.rerun()
    if c3.button("😎 سهل"):
        S.fk, S.fi = S.get("fk", 0) + 1, i + 1
        add_xp(5)
        st.rerun()


MIXDEF = {"mcq": 4, "tf": 3, "fill": 3, "written": 3, "problem": 2}


def ckey(kind):
    extra = "".join(str(S.get("mx_" + t, d)) for t, d in MIXDEF.items()) if kind == "mix" else ""
    return f"{kind}{S.src[:1]}{S.diff[:1]}{extra}"


def build(kind):
    fast = S.src.startswith("⚡")
    n = int(S.get("nq", 20))
    if kind == "mix":
        mix = {t: int(S.get("mx_" + t, d)) for t, d in MIXDEF.items()}
    elif kind == "exam":
        mix = {"tf": 8, "mcq": 12, "fill": 5, "written": 5} if fast else {"tf": 6, "mcq": 10, "fill": 4, "written": 4, "problem": 3}
    else:
        mix = {kind: n}
    out = []
    for t, c in mix.items():
        if c <= 0:
            continue
        if fast:
            if t == "problem":
                continue
            out += quick_items(t, c)
        else:
            out += gen(t, c)
    return out


def items(kind):
    if S.src.startswith("📋"):
        return bank_items(kind)
    if S.src.startswith("⚡") and kind == "problem":
        st.info("المسائل تحتاج الذكاء الاصطناعي. اختر «🤖 ذكاء اصطناعي» من الشريط الجانبي.")
        st.stop()
    ck = ckey(kind)
    if ck not in S:
        with st.spinner("أجهّز الأسئلة..."):
            S[ck] = build(kind)
        if not S[ck]:
            S.pop(ck)
            st.error("لم تتولد أسئلة. جرّب مصدراً آخر أو أعد المحاولة.")
            st.stop()
    return S[ck]


def renew(kind):
    S.pop(ckey(kind), None)
    S.gen += 1
    S.fi, S.fk, S.fs = 0, 0, False
    st.rerun()


def exam_page():
    load_exams()
    if not S.exams:
        st.info("لا توجد امتحانات محفوظة بعد. ابنِ واحداً من قسم 🎓 بناء امتحان وزاري.")
        st.stop()
    labels = [f"{i + 1}. {e['subject']} ({sum(len(s['questions']) for s in e['sections'])} سؤالاً)" for i, e in enumerate(S.exams)]
    i = labels.index(st.selectbox("اختر الامتحان", labels, key="exsel"))
    ex = S.exams[i]
    flat, pre, topics = [], {}, []
    for s in ex["sections"]:
        pre[len(flat)] = (lambda s=s: render_section(s))
        flat += s["questions"]
        topics += [(q.get("topic") or s.get("title") or ex["subject"]) for q in s["questions"]]
    k = f"ex{i}_{S.gen}_"
    st.caption(f"عدد الأسئلة: {len(flat)} — مجموع الدرجات: {sum(_w(q) for q in flat):g}")
    started, dl = timer_gate(k)
    if started:
        show(flat, k, pre, topics, dl)
    c1, c2 = st.columns(2)
    if c1.button("🔄 محاولة جديدة"):
        S.gen += 1
        st.rerun()
    if c2.button("🗑️ احذف هذا الامتحان"):
        S.exams.pop(i)
        save_exams()
        S.gen += 1
        st.rerun()


def image_prompt(form):
    code = {"اختيار من متعدد": "mcq", "صح وخطأ": "tf", "كتابي": "written", "بطاقات": "flash"}.get(form)
    p = ("أرفقتُ صورة فيها أسئلة امتحان. اقرأ كل الأسئلة بدقة وحوّلها إلى JSON فقط بهذا الشكل:\n"
         '{"questions":[{"kind":"mcq","q":"نص السؤال","options":["أ","ب","ج","د"],"a":0,"why":"تفسير"},'
         '{"kind":"tf","q":"عبارة","a":true,"why":"تفسير"},{"kind":"written","q":"سؤال","model":"إجابة نموذجية"},'
         '{"kind":"fill","q":"جملة فيها ____","model":"الإجابة","accept":[""]},{"kind":"problem","q":"مسألة","model":"الحل"},'
         '{"kind":"flash","q":"سؤال","a":"جواب"}]}\n'
         "حافظ على نص الأسئلة وترتيبها كما في الصورة، ولا تضف أسئلة من عندك. ")
    p += ("اجعل نوع كل سؤال كما في الصورة. " if code is None else f"حوّل جميع الأسئلة إلى نوع واحد هو {code} مع الحفاظ على مضمونها. ")
    p += "إن لم تكن الإجابة مكتوبة في الصورة فاستنتج الإجابة الصحيحة بعناية. لا تكتب أي نص خارج JSON ولا علامات ```."
    if S.text:
        p += "\n\nيمكنك الاستعانة بالدرس التالي في الإجابات:\n" + S.text[:8000]
    return p


def level_info():
    i = max(j for j, (_, x) in enumerate(LEVELS) if S.xp >= x)
    nxt = LEVELS[i + 1] if i + 1 < len(LEVELS) else None
    return i, nxt


# ---------- الواجهة ----------
touch_streak()
with st.sidebar:
    st.title("🎓 رفيق الدراسة")
    with st.expander("🔑 إعدادات المفتاح (API Key)", expanded=not has_ai()):
        st.text_input("مفتاح OpenRouter", type="password", key="apikey")
        st.selectbox("النموذج", MODEL_OPTS, key="msel")
        if S.msel == CUSTOM:
            st.text_input("معرّف النموذج (slug)", key="mcustom")
        st.checkbox("جرّب نماذج بديلة تلقائياً عند الفشل", key="fb_on")
        st.checkbox("احفظ المفتاح على هذا الجهاز", key="save_key")
        if st.button("💾 حفظ الإعدادات"):
            save_cfg()
            st.success("تم الحفظ ✅")
        st.caption("النماذج المجانية قد تُسحب أو تُقيَّد؛ إن ظهر خطأ جرّب النموذج المدفوع الرخيص أو معرّفاً آخر.")
    st.checkbox("🌙 الوضع الليلي", key="dark")
    st.radio("مصدر الأسئلة", ["⚡ فوري (بدون ذكاء اصطناعي)", "🤖 ذكاء اصطناعي (أدق)", "📋 بنك الأسئلة"], index=1, key="src")
    st.radio("صعوبة الأسئلة", ["سهل", "متوسط", "صعب"], index=1, key="diff", horizontal=True)
    st.number_input("عدد الأسئلة في كل اختبار", 5, 200, 20, key="nq")
    st.slider("🔠 حجم الخط", 14, 36, key="fsize")
    page = st.radio("القسم", ["🏠 مساري", "📚 الدرس", "🤖 المعلم الذكي", "📝 الملخص", "🃏 بطاقات استذكارية",
                              "✅ صح وخطأ", "🔘 اختيار من متعدد", "🔤 أكمل الفراغ", "✍️ أسئلة كتابية", "🧮 مسائل",
                              "🎯 اختبار متنوع", "🏦 بنك الأسئلة", "📷 اختبار من صورة", "🎓 بناء امتحان وزاري",
                              "🏆 اختبار شامل"], key="page")
    _li, _nx = level_info()
    st.metric("المرحلة", LEVELS[_li][0], f"{S.xp} نقطة")
    st.progress(min(1.0, (S.xp - LEVELS[_li][1]) / (_nx[1] - LEVELS[_li][1])) if _nx else 1.0)
    st.caption(f"🔥 سلسلة الدراسة: {S.streak} يوم")
    if S.get("bank"):
        st.caption("البنك: " + "، ".join(f"{n} {sum(x['kind'] == k for x in S.bank)}" for n, k in KINDS.items()))
st.markdown(f"<style>.stApp p,.stApp li,.stApp label,.stApp textarea,.stApp [role=radiogroup] div{{font-size:{S.fsize}px !important;line-height:1.7}}.card{{font-size:{S.fsize * 1.4:.0f}px !important}}</style>", unsafe_allow_html=True)
st.markdown(f'<div class="hero">{S.quote}</div>', unsafe_allow_html=True)
p = page.split()[0]

if p == "🏠":
    st.header("🏠 مسار التعلم")
    c1, c2, c3 = st.columns(3)
    c1.metric("نقاط الخبرة XP", S.xp)
    c2.metric("أيام متتالية 🔥", S.streak)
    c3.metric("المرحلة الحالية", LEVELS[_li][0])
    st.markdown("".join(f'<span class="chip {"done" if j < _li else "cur" if j == _li else ""}">{"✔ " if j < _li else ""}{n}</span>'
                        for j, (n, _) in enumerate(LEVELS)), unsafe_allow_html=True)
    st.caption(f"باقي {_nx[1] - S.xp} نقطة للوصول إلى «{_nx[0]}»" if _nx else "🏆 وصلت إلى أعلى مرحلة!")
    st.info("مهام اليوم: لخّص درساً (+20) • حلّ اختباراً (+10 للإجابة الصحيحة) • راجع البطاقات (+5) • اختبار شامل (+نقاط حسب النتيجة)")
    if not has_ai():
        st.warning("أدخل مفتاح OpenRouter من الشريط الجانبي لتفعيل الذكاء الاصطناعي.")
    st.write(f"الدرس الحالي: **{S.subject or 'غير محدد'}** ({len(S.text):,} حرفاً)" if S.text else "ابدأ برفع درس من قسم 📚 الدرس.")
    st.stop()

if p == "📚":
    st.header("📚 الدرس")
    st.text_input("المادة / الصف (مدرسية أو جامعية)", key="subject")
    f = st.file_uploader("ارفع الدرس (PDF / Word / PowerPoint / صورة / نص)", type=["pdf", "docx", "pptx", "txt", "md", "png", "jpg", "jpeg"])
    t = st.text_area("أو الصق نص الدرس هنا", height=200)
    if not OCR_OK:
        st.caption("ℹ️ لقراءة الملفات الممسوحة ضوئياً والصور ثبّت: pytesseract وpillow وبرنامج Tesseract مع اللغة العربية.")
    if st.button("ابدأ الدراسة 🚀"):
        txt, ocr = t, False
        if f:
            with st.spinner("أقرأ الملف (الملفات الممسوحة تحتاج وقتاً)..."):
                try:
                    txt, ocr = read_file(f)
                except Exception as e:
                    st.error(f"تعذّرت قراءة الملف: {e}")
                    st.stop()
        if len(txt.strip()) < 50:
            st.warning("النص قصير جداً أو لم يُستخرج نص من الملف.")
        else:
            subj = S.subject
            reset()
            S.text = txt
            lib_save()
            st.success(f"تم تحميل الدرس ({len(txt):,} حرفاً" + (" عبر OCR" if ocr else "") + "). انتقل إلى أي قسم من القائمة 👈")
            with st.expander("معاينة النص المستخرج"):
                st.text(txt[:2000])
    saved = lib_list()
    if saved:
        st.subheader("📚 مكتبتي")
        for d in saved:
            c1, c2, c3 = st.columns([6, 1, 1])
            c1.write(f"**{d['title']}** — {d.get('subject', '')} — {len(d['text']):,} حرف")
            if c2.button("فتح", key="o" + d["id"]):
                S["_open"] = d
                st.rerun()
            if c3.button("🗑", key="x" + d["id"]):
                try:
                    (LIB / f"{d['id']}.json").unlink()
                except Exception:
                    pass
                st.rerun()
    st.stop()

if p == "📷":
    st.header("📷 اختبار من صورة")
    imgs = st.file_uploader("صور الأسئلة", type=["png", "jpg", "jpeg"], accept_multiple_files=True)
    for im in imgs or []:
        st.image(im)
    form = st.radio("شكل الأسئلة", ["نفس شكل الصورة", "اختيار من متعدد", "صح وخطأ", "كتابي", "بطاقات"], horizontal=True)
    if "img_items" not in S:
        if imgs and has_ai() and st.button("🤖 اقرأ الصور مباشرة (يلزم نموذج يدعم الصور)"):
            content = [{"type": "text", "text": image_prompt(form)}] + [
                {"type": "image_url", "image_url": {"url": f"data:{im.type};base64,{base64.b64encode(im.getvalue()).decode()}"}} for im in imgs]
            with st.spinner("أقرأ الصور..."):
                raw = call_ai([{"role": "user", "content": content}], tokens=6000)
            try:
                S.img_items = parse_bridge("image", raw)
                assert S.img_items
                st.rerun()
            except Exception:
                S.pop("img_items", None)
                st.error("لم أستطع قراءة الرد (قد لا يدعم النموذج الصور). جرّب نموذجاً يدعم الصور أو استخدم النسخ واللصق أدناه.")
        with st.expander("أو: النسخ واللصق من ذكاء اصطناعي خارجي"):
            st.write("1️⃣ انسخ النص التالي. 2️⃣ افتح ذكاءً اصطناعياً يقبل الصور، أرفق الصورة، ألصق النص وأرسل.")
            st.code(image_prompt(form), language=None)
            raw = st.text_area("3️⃣ ألصق إجابته هنا كما هي", key=f"imgraw{S.gen}", height=200)
            if st.button("4️⃣ ابنِ الاختبار"):
                try:
                    got = parse_bridge("image", raw)
                    assert got
                    S.img_items = got
                    st.rerun()
                except Exception:
                    st.error("لم أستطع قراءة الإجابة. اطلب منه: «أعد الإجابة كـ JSON فقط» ثم ألصقها.")
    else:
        its = S.img_items
        if all(i["kind"] == "flash" for i in its):
            flash(its)
        else:
            for i in its:
                if i["kind"] == "flash":
                    i.update(kind="written", model=i["a"])
            show(its, f"img{S.gen}_")
        if st.button("🔄 اختبار جديد"):
            S.pop("img_items", None)
            S.gen += 1
            S.fi, S.fk, S.fs = 0, 0, False
            st.rerun()
    st.stop()

if not S.text:
    st.info("ابدأ برفع درس من قسم 📚 الدرس.")
    st.stop()

if p == "🤖":
    st.header("🤖 المعلم الذكي")
    st.caption("لا يعطيك الحل مباشرة؛ يشرح خطوة خطوة ويسألك سؤالاً صغيراً بعد كل خطوة.")
    S.setdefault("chat", [])
    for m in S.chat:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
    c1, c2, c3 = st.columns(3)
    quick = None
    for c, lab in zip((c1, c2, c3), ("اشرح بأسلوب أبسط", "أعطني مثالاً عملياً", "اختبر فهمي")):
        if c.button(lab):
            quick = lab
    msg = st.chat_input("اسأل المعلم عن الدرس...") or quick
    if msg:
        S.chat.append({"role": "user", "content": msg})
        with st.chat_message("user"):
            st.markdown(msg)
        sysm = (f"أنت معلم ذكي ودود على طريقة سقراط في مادة «{S.get('subject') or 'عامة'}». اعتمد على نص الدرس التالي قدر الإمكان.\n"
                "قواعد صارمة: (1) لا تعطِ الحل النهائي مباشرة. (2) اشرح خطوة واحدة صغيرة فقط في كل رد. "
                "(3) اختم كل رد بسؤال قصير للتأكد من فهم الطالب. (4) صحّح الطالب بلطف وشجّعه. (5) تكلم بالعربية البسيطة.\n"
                "نص الدرس:\n" + ctx()[:14000])
        with st.chat_message("assistant"):
            with st.spinner("..."):
                rep = call_ai([{"role": "system", "content": sysm}] + S.chat[-12:], tokens=1200, temp=0.6)
            st.markdown(rep)
        S.chat.append({"role": "assistant", "content": rep})
        add_xp(2)
    st.stop()

if p == "🏦":
    load_bank()
    st.header("🏦 بنك الأسئلة")
    pick = st.multiselect("أنواع الأسئلة", list(KINDS), default=list(KINDS), key="types")
    target = st.selectbox("الهدف (عدد الأسئلة)", [100, 150, 200], key="target")
    st.text_input("أسلوب الأسئلة (اختياري، مثل: بنمط امتحانات الشهادة الثانوية)", key="style")
    cnt = Counter(x["kind"] for x in S.bank)
    st.progress(min(1.0, len(S.bank) / target))
    st.write(f"في البنك الآن **{len(S.bank)}** سؤالاً: " + "، ".join(f"{n} ({cnt[k]})" for n, k in KINDS.items()))
    if len(S.bank) >= target:
        st.success("وصلت إلى الهدف! اذهب إلى أي قسم أسئلة. ويمكنك إضافة دفعات أخرى متى شئت.")
    if not pick:
        st.warning("اختر نوعاً واحداً على الأقل.")
        st.stop()
    if has_ai() and st.button(f"🤖 ولّد الدفعة رقم {S.nb + 1} تلقائياً (40 سؤالاً)"):
        with st.spinner("أولّد الدفعة... قد تستغرق دقيقة"):
            raw = ask(batch_prompt(pick), tokens=8000)
        try:
            added = add_to_bank(parse_bridge("image", raw))
            assert added
            S.nb += 1
            save_bank()
            st.rerun()
        except Exception:
            st.error("لم أجد أسئلة صالحة جديدة. أعد المحاولة.")
    with st.expander("أو: النسخ واللصق من ذكاء اصطناعي خارجي"):
        st.code(batch_prompt(pick), language=None)
        raw = st.text_area("إجابة الذكاء الاصطناعي كما هي", key=f"braw{S.nb}", height=200)
        if st.button("➕ أضف الدفعة إلى البنك"):
            try:
                added = add_to_bank(parse_bridge("image", raw))
                assert added
                S.nb += 1
                save_bank()
                st.rerun()
            except Exception:
                st.error("لم أجد أسئلة صالحة جديدة (قد تكون مكررة أو بصيغة خاطئة).")
    if st.button("🗑️ امسح البنك"):
        S.bank, S.nb = [], 0
        save_bank()
        st.rerun()
    st.stop()

if p == "🎓":
    load_exams()
    st.header("🎓 بناء امتحان وزاري")
    subj = st.selectbox("المادة", list(SUBJECTS), key="subj")
    lvl = st.text_input("الصف والبلد/المنهج (مثل: الثالث الثانوي العلمي - سوريا)", key="grade_lvl")
    sample = st.text_area("نموذج وزاري سابق (اختياري، ألصق نص امتحان سابق ليقلّد أسلوبه)", key="sample", height=120)
    st.write(f"في المحفوظات **{len(S.exams)}** امتحان.")
    if has_ai() and st.button("🤖 ولّد الامتحان الآن"):
        with st.spinner("أضع الامتحان... قد يستغرق دقيقة أو أكثر"):
            raw = ask(exam_prompt(subj, lvl, sample), tokens=8000)
        try:
            S.exams.append(parse_exam(raw))
            save_exams()
            add_xp(10)
            st.success("تم حفظ الامتحان ✅ افتحه من 🏆 اختبار شامل (اختر مصدر «📋 بنك الأسئلة»).")
        except Exception as e:
            st.error(f"لم أستطع قراءة الامتحان ({type(e).__name__}: {e}). أعد التوليد.")
    with st.expander("أو: النسخ واللصق من ذكاء اصطناعي خارجي"):
        st.code(exam_prompt(subj, lvl, sample), language=None)
        raw = st.text_area("إجابة الذكاء الاصطناعي كما هي", key=f"eraw{len(S.exams)}", height=200)
        if st.button("➕ احفظ الامتحان"):
            try:
                S.exams.append(parse_exam(raw))
                save_exams()
                st.rerun()
            except Exception as e:
                st.error(f"لم أستطع قراءة الامتحان. سبب الخطأ: {type(e).__name__}: {e}")
    st.stop()

if p == "📝":
    how = st.radio("طريقة التلخيص", ["🤖 بالذكاء الاصطناعي (مفصّل ومنظم)", "⚡ سريع (بدون ذكاء اصطناعي)",
                                      "📋 نسخ ولصق من أي ذكاء اصطناعي"])
    if how.startswith("🤖"):
        s = S.get("sum_ai")
        if st.button("🔄 أعد التلخيص" if s else "✨ لخّص الدرس بصرياً"):
            with st.spinner("ألخّص الدرس... (الدروس الطويلة تُقرأ على أجزاء)"):
                S.sum_ai = ai_summary()
            lib_save()
            add_xp(20)
            s = S.sum_ai
        if s:
            summary_view(s)
            st.download_button("⬇️ حمّل الملخص", summary_md(s), "summary.md")
    elif how.startswith("📋"):
        st.write("1️⃣ انسخ النص التالي وألصقه في أي ذكاء اصطناعي، وانتظر إجابته.")
        st.code("لخّص الدرس التالي تلخيصاً كاملاً ودقيقاً بالعربية، بعناوين ونقاط وتعاريف وأمثلة، "
                "دون إضافة معلومات من خارجه ودون إهمال أي مفهوم مهم.\n\nالدرس:\n" + S.text[:20000], language=None)
        pasted = st.text_area("2️⃣ ألصق هنا إجابة الذكاء الاصطناعي", height=300)
        if pasted.strip():
            st.markdown(pasted)
            st.download_button("⬇️ حمّل الملخص", pasted, "summary.md")
    else:
        lv = st.select_slider("مستوى التفصيل", ["مختصر", "متوسط", "مفصّل"], "متوسط")
        key = "sum_fast" + lv
        if key not in S:
            S[key] = quick_summary(S.text, {"مختصر": 0.25, "متوسط": 0.4, "مفصّل": 0.65}[lv])
        st.markdown(S[key])
        st.download_button("⬇️ حمّل الملخص", S[key], "summary.md")
    st.stop()

if p == "🃏":
    flash(items("flash"))
    if st.button("🔄 بطاقات جديدة"):
        renew("flash")
    st.stop()

if p == "🎯":
    st.header("🎯 اختبار متنوع")
    names = {"mcq": "اختيار من متعدد", "tf": "صح أو خطأ", "fill": "أكمل الفراغ", "written": "كتابي (موضوع/تعليل)", "problem": "مسائل"}
    cols = st.columns(5)
    for c, (t, d) in zip(cols, MIXDEF.items()):
        c.number_input(names[t], 0, 15, d, key="mx_" + t)
    its = items("mix")
    show(its, f"mix{S.gen}_")
    if st.button("🔄 اختبار جديد"):
        renew("mix")
    st.stop()

kind, title = {"✅": ("tf", "صح أم خطأ؟"), "🔘": ("mcq", "اختر الإجابة الصحيحة"), "🔤": ("fill", "أكمل الفراغ"),
               "✍️": ("written", "أسئلة كتابية (مواضيع وتعليل)"), "🧮": ("problem", "مسائل وحلول خطوة بخطوة"),
               "🏆": ("exam", "الاختبار الشامل")}[p]
st.header(title)
if kind == "exam":
    if S.src.startswith("📋"):
        exam_page()
        st.stop()
    its = items("exam")
    k = f"exam{S.gen}_"
    started, dl = timer_gate(k, 30)
    if started:
        show(its, k, deadline=dl)
else:
    show(items(kind), f"{kind}{S.gen}_")
if st.button("🔄 أسئلة جديدة"):
    renew(kind)