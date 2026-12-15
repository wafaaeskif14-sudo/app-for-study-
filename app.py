import base64
import hashlib
import html
import json
import pathlib
import random
import re
import xml.etree.ElementTree as xml_et
from collections import Counter

import requests
import streamlit as st

st.set_page_config(page_title="رفيق الدراسة", page_icon="🎓", layout="wide")
st.markdown("""<style>
.stApp{direction:rtl}
.stMarkdown,.stRadio,.stTextArea label{text-align:right}
.hero{background:linear-gradient(135deg,#6a11cb,#2575fc);color:#fff;padding:18px;
border-radius:16px;font-size:1.2rem;text-align:center;margin-bottom:12px}
.card{background:#fff8e1;color:#222;border:2px solid #ffb300;border-radius:16px;
padding:40px 16px;text-align:center;font-size:1.4rem;margin-bottom:10px}
</style>""", unsafe_allow_html=True)

QUOTES = [
    "🔥 كل ساعة تدرسها اليوم هي خطوة نحو حلمك!",
    "🚀 لا تتوقف حين تتعب، توقف حين تنتهي!",
    "🌟 النجاح هو مجموع جهود صغيرة تتكرر كل يوم.",
    "💪 أنت أقوى مما تظن، وأقرب مما تتخيل!",
    "🎯 ركّز على التقدم لا على الكمال.",
]
S = st.session_state
S.setdefault("xp", 0)
S.setdefault("text", "")
S.setdefault("gen", 0)
S.setdefault("quote", random.choice(QUOTES))
OLLAMA = "http://localhost:11434/api/chat"


# ---------- أدوات مساعدة ----------
def is_cloud():
    return S.get("prov", "").startswith("☁")


def ask(prompt, json_mode=False, tokens=2000):
    msgs = [
        {"role": "system", "content": "أنت معلم خبير وموهوب تشرح بالعربية الفصحى المبسطة."},
        {"role": "user", "content": prompt},
    ]
    if is_cloud():
        extra = {"response_format": {"type": "json_object"}} if json_mode else {}
        try:
            r = requests.post(S.url.rstrip("/") + "/chat/completions",
                              headers={"Authorization": "Bearer " + S.apikey},
                              json={"model": S.cmodel, "messages": msgs, "temperature": 0.3,
                                    "max_tokens": max(tokens, 6000), **extra}, timeout=300)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            detail = getattr(getattr(e, "response", None), "text", "")[:300]
            st.error(f"فشل الاتصال بالـ API: {e}\n{detail}")
            st.stop()
    body = {
        "model": S.model, "stream": True, "keep_alive": "10m",
        "options": {"num_gpu": S.gpu, "num_thread": S.threads, "num_ctx": 4096, "num_predict": tokens, "temperature": 0.3},
        "messages": msgs,
    }
    if json_mode:
        body["format"] = "json"
    box, out = st.empty(), ""
    try:
        with requests.post(OLLAMA, json=body, stream=True, timeout=900) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line:
                    out += json.loads(line).get("message", {}).get("content", "")
                    box.caption(f"⏳ النموذج يعمل... كُتب {len(out)} حرفاً")
        box.empty()
        return out
    except Exception as e:
        box.empty()
        if "404" in str(e):
            st.error(f"النموذج «{S.model}» غير محمّل عندك. اخترْ نموذجاً من القائمة الجانبية أو نفّذ: ollama pull {S.model}")
        else:
            st.error(f"تعذر الاتصال بـ Ollama. تأكد أنه يعمل. التفاصيل: {e}")
        st.stop()


def installed():
    try:
        return [m["name"] for m in requests.get("http://localhost:11434/api/tags", timeout=3).json()["models"]]
    except Exception:
        return []


def jask(prompt):
    try:
        return json.loads(ask(prompt, True))
    except Exception:
        st.error("فشل التوليد، أعد المحاولة.")
        st.stop()


def read_file(f):
    n = f.name.lower()
    if n.endswith(".pdf"):
        import fitz
        return "\n".join(p.get_text() for p in fitz.open(stream=f.read(), filetype="pdf"))
    if n.endswith(".docx"):
        import docx
        return "\n".join(p.text for p in docx.Document(f).paragraphs)
    return f.read().decode("utf-8", errors="ignore")


def reset():
    for k in list(S.keys()):
        if k not in ("xp", "quote", "model", "text", "mode", "gpu", "threads", "src", "fsize", "diff", "prov", "url", "apikey", "cmodel", "nq", "types", "target", "style", "sig"):
            del S[k]


def summarize(text):
    size = 12000 if is_cloud() else 3000
    pieces = [text[i:i + size] for i in range(0, len(text), size)][:10 if is_cloud() else (2 if S.mode == "سريع" else 6)]
    bar, parts = st.progress(0.0), []
    for n, p in enumerate(pieces):
        st.caption(f"الجزء {n + 1} من {len(pieces)}")
        parts.append(ask("لخّص هذا الجزء بعناوين ونقاط وتعاريف مهمة:\n" + p, tokens=1500 if is_cloud() else (300 if S.mode == "سريع" else 450)))
        bar.progress((n + 1) / len(pieces))
    if len(parts) == 1:
        return parts[0]
    return "\n\n---\n\n".join(parts)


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
    sc = {i: sum(freq[w] for w in _words(x)) / (len(_words(x)) ** 0.5)
          for i, x in enumerate(sents) if _words(x)}
    top = []
    for g in range(0, len(sents), 8):
        idx = sorted((i for i in range(g, min(g + 8, len(sents))) if i in sc), key=lambda i: -sc[i])
        top += idx[:max(1, round(len(idx) * ratio))]
    keys = "، ".join(w for w, _ in freq.most_common(12))
    return ("### 🔑 الكلمات المفتاحية\n" + keys + "\n\n### 📌 الملخص\n"
            + "\n".join("- " + sents[i] for i in sorted(top)))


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
        ctx = set(_words(x)) - {ans}

        def ok(w):
            return (w != ans and len(w) >= 4 and w not in x
                    and not any(w in W[k] and len(ctx & W[k]) >= 2 for k in range(len(sents))))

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
        it.update(kind=kind, src=x)
        out.append(it)
        if len(out) >= n:
            break
    return out


SPECS = {
    "flash": '{"items":[{"q":"سؤال","a":"جواب مختصر"}]}',
    "tf": '{"items":[{"q":"عبارة","a":true,"why":"تفسير قصير"}]}',
    "mcq": '{"items":[{"q":"سؤال","options":["أ","ب","ج","د"],"a":0,"why":"تفسير"}]}',
    "written": '{"items":[{"q":"سؤال مقالي","model":"إجابة نموذجية"}]}',
}


def gen(kind, n):
    d = jask(f"اعتماداً على الدرس التالي فقط، أنشئ {n} عنصراً بمستوى صعوبة: {S.diff}. أعد JSON فقط بهذه الصيغة:\n"
             f"{SPECS[kind]}\n\nالدرس:\n{S.text[:30000 if is_cloud() else 6000]}")
    its = d.get("items", [])
    for it in its:
        it["kind"] = kind
    return its


def image_prompt(form):
    code = {"اختيار من متعدد": "mcq", "صح وخطأ": "tf", "كتابي": "written", "بطاقات": "flash"}.get(form)
    p = ("أرفقتُ صورة فيها أسئلة امتحان. اقرأ كل الأسئلة بدقة وحوّلها إلى JSON فقط بهذا الشكل:\n"
         '{"questions":[{"kind":"mcq","q":"نص السؤال","options":["أ","ب","ج","د"],"a":0,"why":"تفسير"},'
         '{"kind":"tf","q":"عبارة","a":true,"why":"تفسير"},{"kind":"written","q":"سؤال","model":"إجابة نموذجية"},'
         '{"kind":"flash","q":"سؤال","a":"جواب"}]}\n'
         "حافظ على نص الأسئلة وترتيبها كما في الصورة، ولا تضف أسئلة من عندك. ")
    if code is None:
        p += "اجعل نوع كل سؤال كما في الصورة: اختيار من متعدد = mcq، صح وخطأ = tf، مقالي أو إكمال = written. "
    else:
        p += f"حوّل جميع الأسئلة إلى نوع واحد هو {code} حتى لو كانت في الصورة بنوع آخر، مع الحفاظ على مضمونها. "
    p += "إن لم تكن الإجابة مكتوبة في الصورة فاستنتج الإجابة الصحيحة بعناية. لا تكتب أي نص خارج JSON ولا تستخدم علامات ```."
    if S.text:
        p += "\n\nيمكنك الاستعانة بالدرس التالي في الإجابات:\n" + S.text[:8000]
    return p


def parse_bridge(kind, raw):
    d = json.loads(re.search(r"\{.*}", raw, re.S).group(0))
    if kind == "image":
        pairs = [(it.get("kind"), it) for it in d["questions"]]
    elif kind == "exam":
        pairs = [(k, it) for k in ("tf", "mcq", "written") for it in d.get(k, [])]
    else:
        pairs = [(kind, it) for it in d["items"]]
    good = []
    for k, it in pairs:
        try:
            assert k in ("tf", "mcq", "written", "flash", "problem")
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
            elif k in ("written", "problem"):
                assert str(it["model"]).strip()
            else:
                assert str(it["a"]).strip()
            good.append(it)
        except Exception:
            continue
    return good


BANKS = pathlib.Path(__file__).with_name("banks")
KINDS = {"اختيار من متعدد": "mcq", "صح وخطأ": "tf", "كتابي": "written", "بطاقات": "flash"}


def _bpath():
    return BANKS / (hashlib.md5(S.text.encode("utf-8")).hexdigest()[:10] + ".json")


def load_bank():
    if "bank" not in S:
        try:
            d = json.loads(_bpath().read_text(encoding="utf-8"))
            S.bank, S.nb = d["items"], d["nb"]
        except Exception:
            S.bank, S.nb = [], 0


def save_bank():
    try:
        BANKS.mkdir(exist_ok=True)
        _bpath().write_text(json.dumps({"items": S.bank, "nb": S.nb}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        st.warning("تعذر حفظ البنك على القرص، وسيبقى في الذاكرة حتى تغلق التطبيق.")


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
        "- أسئلة جديدة بصياغتك، ولا تنسخ جملاً من الدرس حرفياً. اعتمد على الفهم والتطبيق والاستنتاج والمقارنة "
        "والسبب والنتيجة ومواقف جديدة.\n"
        "- الاختيار من متعدد (mcq): 4 خيارات بالضبط، واحد صحيح فقط، والثلاثة الأخرى خاطئة لكنها معقولة ومضلِّلة "
        "(أخطاء شائعة)، ولا تستخدم «كل ما سبق».\n"
        "- صح وخطأ (tf): نحو نصفها خطأ، والخطأ دقيق ومقنع وليس واضحاً.\n"
        "- الكتابي (written): سؤال يحتاج جملة أو فقرة قصيرة، مع إجابة نموذجية.\n"
        "- البطاقات (flash): سؤال قصير وجواب مختصر.\n"
        f"- غطِّ أجزاء الدرس المختلفة، بمستوى صعوبة: {S.diff}.\n"
        + (f"- الأسلوب المطلوب: {S.get('style')}.\n" if S.get("style") else "")
        + (f"- لا تكرر هذه الأسئلة السابقة: {prev}\n" if prev else "")
        + "- تأكد من صحة كل إجابة بالرجوع إلى الدرس.\n"
        'أعد JSON فقط بهذا الشكل ودون أي نص خارجه ولا علامات ```:\n'
        '{"questions":[{"kind":"mcq","q":"","options":["","","",""],"a":0,"why":""},'
        '{"kind":"tf","q":"","a":true,"why":""},{"kind":"written","q":"","model":""},'
        '{"kind":"flash","q":"","a":""}]}\n\nالدرس:\n' + S.text[start:start + 20000])


def bank_items(kind):
    load_bank()
    if not S.bank:
        st.info("ابنِ بنك الأسئلة أولاً من قسم 🏦 بنك الأسئلة (دفعات بالنسخ واللصق).")
        st.stop()
    pool = [x for x in S.bank if (x["kind"] != "flash" if kind == "exam" else x["kind"] == kind)]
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
    st.caption(f"في البنك {len(pool)} سؤالاً من هذا النوع، والمعروض الآن {len(S[ck])}. "
               "غيّر العدد من «عدد الأسئلة في كل اختبار» في الشريط الجانبي.")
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
    "مادة أخرى": (
        "قسّم الامتحان إلى 3 إلى 5 أقسام منطقية تناسب طبيعة المادة، وضع نصاً أو رسماً أو مسألة حيث يلزم، "
        "وتنوّع بين mcq وtf وwritten وproblem."),
}


def _epath():
    return BANKS / (hashlib.md5(S.text.encode("utf-8")).hexdigest()[:10] + "_exams.json")


def load_exams():
    if "exams" not in S:
        try:
            S.exams = json.loads(_epath().read_text(encoding="utf-8"))
        except Exception:
            S.exams = []


def save_exams():
    try:
        BANKS.mkdir(exist_ok=True)
        _epath().write_text(json.dumps(S.exams, ensure_ascii=False), encoding="utf-8")
    except Exception:
        st.warning("تعذر حفظ الامتحانات على القرص، وستبقى في الذاكرة حتى تغلق التطبيق.")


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
         "- في why وmodel اكتب التفسير أو الإجابة النموذجية بدقة، وتأكد من صحة كل إجابة وكل حساب.\n"
         "- للرسم: ضع في svg كود SVG كاملاً وصالحاً في سطر واحد (استعمل علامات الاقتباس المفردة ' داخل SVG ولا تستعمل \" أبداً، viewBox='0 0 400 300' وخلفية بيضاء وخطوط واضحة)، "
         "وضع أرقاماً أو أحرفاً على الأجزاء المطلوب تسميتها ولا تكتب أسماءها في الرسم. "
         "إن لم تستطع فاترك svg فارغاً واكتب وصفاً دقيقاً للشكل في figure_desc. بدون رسم اترك الحقلين فارغين.\n"
         "- أنواع الأسئلة المسموحة فقط: mcq وtf وwritten وproblem.\n")
    if sample.strip():
        p += "- قلّد أسلوب وتوزيع وصياغة هذا النموذج الوزاري السابق دون نسخ أسئلته:\n" + sample.strip()[:4000] + "\n"
    p += ('\nأعد JSON فقط ودون أي نص خارجه ولا علامات ```:\n'
          '{"subject":"","sections":[{"title":"","passage":"","svg":"","figure_desc":"","questions":['
          '{"kind":"mcq","q":"","options":["","","",""],"a":0,"why":"","marks":2},'
          '{"kind":"tf","q":"","a":true,"why":"","marks":1},'
          '{"kind":"written","q":"","model":"","marks":4},'
          '{"kind":"problem","q":"","model":"","marks":8}]}]}\n\nالدرس:\n' + S.text[start:start + 20000])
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
    d = {"subject": subject}
    secs = []
    for s in raw_secs:
        qlist = []
        for q in s.get("questions", []):
            if isinstance(q, dict):
                if q.get("kind") == "flash":
                    q = {**q, "kind": "written", "model": q.get("a", "")}
                qlist.append(q)
        qs = parse_bridge("image", json.dumps({"questions": qlist}))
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
        secs.append({"title": str(s.get("title") or ""), "passage": str(s.get("passage") or ""),
                     "svg": svg, "figure_desc": str(s.get("figure_desc") or ""), "questions": qs})
    assert secs, "لا توجد أسئلة صالحة"
    return {"subject": str(d.get("subject") or "امتحان"), "sections": secs}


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


def exam_page():
    load_exams()
    if not S.exams:
        st.info("لا توجد امتحانات محفوظة بعد. ابنِ واحداً من قسم 🎓 بناء امتحان وزاري.")
        st.stop()
    labels = [f"{i + 1}. {e['subject']} ({sum(len(s['questions']) for s in e['sections'])} سؤالاً)"
              for i, e in enumerate(S.exams)]
    i = labels.index(st.selectbox("اختر الامتحان", labels, key="exsel"))
    ex = S.exams[i]
    flat, pre = [], {}
    for s in ex["sections"]:
        pre[len(flat)] = (lambda s=s: render_section(s))
        flat += s["questions"]
    show(flat, f"ex{i}_{S.gen}_", pre)
    c1, c2 = st.columns(2)
    if c1.button("🔄 محاولة جديدة"):
        S.gen += 1
        st.rerun()
    if c2.button("🗑️ احذف هذا الامتحان"):
        S.exams.pop(i)
        save_exams()
        S.gen += 1
        st.rerun()


def items(kind, n=8):
    ck = kind + S.src[:1] + S.diff[:1]
    fast = S.src.startswith("⚡")
    if S.src.startswith("📋"):
        return bank_items(kind)
    if ck not in S:
        with st.spinner("أجهّز الأسئلة..."):
            if fast and kind == "exam":
                S[ck] = quick_items("tf", 12) + quick_items("mcq", 20) + quick_items("written", 8)
            elif fast:
                S[ck] = quick_items(kind, 40)
            elif is_cloud() and kind == "exam":
                S[ck] = gen("tf", 12) + gen("mcq", 20) + gen("written", 8)
            elif is_cloud():
                S[ck] = gen(kind, 40)
            elif kind == "exam":
                S[ck] = (gen("tf", 3) + gen("mcq", 4) + gen("written", 1)) if S.mode == "سريع" \
                    else gen("tf", 5) + gen("mcq", 8) + gen("written", 3)
            else:
                S[ck] = gen(kind, 4 if S.mode == "سريع" else n)
    if fast and len(S[ck]) < 40:
        st.warning(f"الدرس قصير فتوفّر {len(S[ck])} سؤالاً فقط. أضف نصاً أطول للحصول على 40 سؤالاً.")
    if fast and kind == "tf" and S[ck] and sum(not t["a"] for t in S[ck]) < len(S[ck]) * 0.25:
        st.warning("الدرس قصير فمعظم العبارات صحيحة. لأسئلة خطأ أكثر استخدم الدرس الأطول أو الأسئلة المتعددة.")
    return S[ck]


def renew(kind):
    S.pop(kind + S.src[:1] + S.diff[:1], None)
    S.gen += 1
    S.fi, S.fk, S.fs = 0, 0, False
    st.rerun()


def grade(it, a):
    if not a.strip():
        return {"score": 0, "feedback": "لم تكتب إجابة."}
    if S.src.startswith(("⚡", "📋")) or S.get("img_mode"):
        ks = set(_words(it["model"]))
        hit = len(ks & set(_words(a))) / max(1, len(ks))
        return {"score": min(10, round(hit * {"سهل": 14, "متوسط": 12, "صعب": 10}[S.diff])), "feedback": f"غطّيت {hit * 100:.0f}% من الكلمات المفتاحية."}
    return jask(f"قيّم إجابة الطالب من 0 إلى 10 مقارنة بالإجابة النموذجية.\nالسؤال: {it['q']}\n"
                f"النموذجية: {it['model']}\nإجابة الطالب: {a}\n"
                'أعد JSON فقط: {"score":0,"feedback":"ملاحظة قصيرة"}')


def _w(it):
    try:
        return max(0.1, float(it.get("marks") or 1))
    except Exception:
        return 1.0


def show(its, k, pre=None):
    done = S.get(k + "done", False)
    got = tot = 0.0
    for i, it in enumerate(its):
        if pre and i in pre:
            pre[i]()
        key = f"{k}{i}"
        w = _w(it)
        tot += w
        st.markdown(f"**{i + 1}. {it['q']}**" + (f"  ({w:g} درجة)" if it.get("marks") else ""))
        if it["kind"] == "tf":
            a = st.radio("ج", ["صح", "خطأ"], index=None, key=key, horizontal=True,
                         label_visibility="collapsed", disabled=done)
            pts = float(a is not None and (a == "صح") == bool(it["a"]))
            note = it.get("why", "")
        elif it["kind"] == "mcq":
            a = st.radio("ج", it["options"], index=None, key=key,
                         label_visibility="collapsed", disabled=done)
            right = it["options"][int(it["a"]) % len(it["options"])]
            pts = float(a == right)
            note = f"الصحيح: {right}. {it.get('why', '')}"
        elif it["kind"] == "problem":
            a = st.text_area("حلّك (المعطيات، القانون، الخطوات، النتيجة)", key=key, disabled=done, height=160)
            pts, note = 0.0, ""
            if done:
                s = st.select_slider("قيّم حلّك بعد مقارنته بالحل النموذجي (%)", [0, 25, 50, 75, 100], 0, key=key + "s")
                pts = s / 100
                note = f"الحل النموذجي:\n\n{it['model']}"
        else:
            a = st.text_area("إجابتك", key=key, disabled=done)
            pts, note = 0.0, ""
            if done:
                if key + "g" not in S:
                    with st.spinner("أصحّح إجابتك..."):
                        S[key + "g"] = grade(it, a)
                g = S[key + "g"]
                pts = float(g.get("score", 0)) / 10
                note = f"{g.get('feedback', '')}\n\nالإجابة النموذجية: {it['model']}"
        if done:
            got += pts * w
            (st.success if pts >= 0.7 else st.error)(("✅ " if pts >= 0.7 else "❌ ") + note + (f"\n\n📖 من الدرس: {it['src']}" if it.get("src") else ""))
    if done:
        pct = got / tot * 100
        st.metric("درجتك من 100", f"{pct:.0f}")
        if not S.get(k + "paid"):
            S[k + "paid"] = True
            S.xp += round(got / tot * len(its) * 10)
            if pct >= 80:
                st.balloons()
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
    txt = html.escape(str(it["a"] if S.get("fs") else it["q"]))
    st.markdown(f'<div class="card">{txt}</div>', unsafe_allow_html=True)
    if not S.get("fs"):
        if st.button("اعرض الجواب 👀"):
            S.fs = True
            st.rerun()
    else:
        c1, c2 = st.columns(2)
        if c1.button("✅ عرفتها"):
            S.fk, S.xp, S.fi, S.fs = S.get("fk", 0) + 1, S.xp + 5, i + 1, False
            st.rerun()
        if c2.button("🔁 أعدها لاحقاً"):
            its.append(it)
            S.fi, S.fs = i + 1, False
            st.rerun()


# ---------- الواجهة ----------
with st.sidebar:
    st.title("🎓 رفيق الدراسة")
    st.radio("مصدر النموذج", ["💻 Ollama (محلي)", "☁️ API سحابي (أسرع وأدق)"], key="prov")
    if S.prov.startswith("☁"):
        st.text_input("عنوان API", "https://api.groq.com/openai/v1", key="url")
        st.text_input("مفتاح API", type="password", key="apikey")
        st.text_input("اسم النموذج", "llama-3.3-70b-versatile", key="cmodel")
        st.caption("اختر في الأسفل: مصدر الأسئلة = 🤖 ذكاء اصطناعي")
    else:
        names = installed()
        if names:
            pref = [n for n in ("qwen2.5:3b", "qwen2.5:1.5b", "llama3.2:1b") if n in names]
            st.selectbox("نموذج Ollama (المحمّلة عندك)", names, names.index(pref[0]) if pref else 0, key="model")
        else:
            st.text_input("نموذج Ollama", "qwen2.5:3b", key="model")
            st.warning("لم أجد Ollama يعمل. افتحه من شريط المهام.")
    st.radio("السرعة", ["سريع", "كامل"], key="mode", horizontal=True)
    st.radio("مصدر الأسئلة", ["⚡ فوري (40 سؤالاً أو أكثر)", "🤖 ذكاء اصطناعي (بطيء)", "📋 بنك الأسئلة (100+ سؤال بالنسخ واللصق)"],
             index=2, key="src")
    st.radio("صعوبة الأسئلة", ["سهل", "متوسط", "صعب"], index=1, key="diff", horizontal=True)
    st.number_input("عدد الأسئلة في كل اختبار", 5, 200, 20, key="nq")
    st.number_input("طبقات كرت الشاشة (0 = رام فقط)", 0, 40, 0, key="gpu")
    st.number_input("أنوية المعالج (أقل = حرارة أقل وبطء أكثر)", 1, 16, 4, key="threads")
    st.slider("🔠 حجم الخط", 14, 36, 18, key="fsize")
    page = st.radio("القسم", ["📚 الدرس", "📷 اختبار من صورة", "🏦 بنك الأسئلة", "📝 الملخص", "🃏 بطاقات استذكارية",
                              "✅ صح وخطأ", "🔘 اختيار من متعدد", "✍️ أسئلة كتابية",
                              "🎓 بناء امتحان وزاري", "🏆 اختبار شامل"])
    st.metric("المستوى", S.xp // 100 + 1, f"{S.xp} نقطة")
    st.progress((S.xp % 100) / 100)
    st.caption("نسخة التطبيق: 13")
    if S.get("bank"):
        st.caption("البنك: " + "، ".join(f"{n} {sum(x['kind'] == k for x in S.bank)}" for n, k in KINDS.items()))
st.markdown(f"<style>.stApp p,.stApp li,.stApp label,.stApp textarea,.stApp [role=radiogroup] div{{font-size:{S.fsize}px !important;line-height:1.7}}.card{{font-size:{S.fsize * 1.4:.0f}px !important}}</style>", unsafe_allow_html=True)
S.img_mode = page.startswith("📷")
st.markdown(f'<div class="hero">{S.quote}</div>', unsafe_allow_html=True)

if page.startswith("📚"):
    f = st.file_uploader("ارفع الدرس (PDF / Word / نص)", type=["pdf", "docx", "txt"])
    t = st.text_area("أو الصق نص الدرس هنا", height=200)
    if st.button("ابدأ الدراسة 🚀"):
        txt = read_file(f) if f else t
        if len(txt.strip()) < 50:
            st.warning("النص قصير جداً.")
        else:
            reset()
            S.text = txt
            st.success(f"تم تحميل الدرس ({len(txt)} حرفاً). انتقل إلى أي قسم من القائمة 👈")
    st.stop()

if page.startswith("📷"):
    st.header("📷 اختبار من صورة")
    imgs = st.file_uploader("صور الأسئلة (اختياري، للعرض هنا فقط)", type=["png", "jpg", "jpeg"],
                            accept_multiple_files=True)
    for im in imgs or []:
        st.image(im)
    form = st.radio("شكل الأسئلة", ["نفس شكل الصورة", "اختيار من متعدد", "صح وخطأ", "كتابي", "بطاقات"], horizontal=True)
    if "img_items" not in S:
        st.write("1️⃣ انسخ النص التالي. 2️⃣ افتح ذكاءً اصطناعياً يقبل الصور، أرفق صورة الأسئلة، ألصق النص وأرسل.")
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

if page.startswith("🏦"):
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
    st.write(f"**الدفعة رقم {S.nb + 1}** (40 سؤالاً): 1️⃣ انسخ النص التالي. 2️⃣ ألصقه في ذكاء اصطناعي وانتظر "
             "إجابته (قد تأخذ دقيقة). 3️⃣ ألصق إجابته في الأسفل.")
    st.code(batch_prompt(pick), language=None)
    raw = st.text_area("إجابة الذكاء الاصطناعي كما هي", key=f"braw{S.nb}", height=200)
    c1, c2 = st.columns(2)
    if c1.button("➕ أضف الدفعة إلى البنك"):
        try:
            got = parse_bridge("image", raw)
            assert got
            added = add_to_bank(got)
            assert added
            S.nb += 1
            save_bank()
            st.rerun()
        except AssertionError:
            st.error("لم أجد أسئلة صالحة جديدة (قد تكون مكررة أو بصيغة خاطئة). اطلب منه: «أعد الإجابة كـ JSON فقط».")
        except Exception:
            st.error("لم أستطع قراءة الإجابة. اطلب منه: «أعد الإجابة كـ JSON فقط» ثم ألصقها.")
    if c2.button("🗑️ امسح البنك"):
        S.bank, S.nb = [], 0
        save_bank()
        st.rerun()
    st.stop()

if page.startswith("🎓"):
    load_exams()
    st.header("🎓 بناء امتحان وزاري")
    subj = st.selectbox("المادة", list(SUBJECTS), key="subj")
    lvl = st.text_input("الصف والبلد/المنهج (مثل: السادس العلمي - العراق)", key="grade_lvl")
    sample = st.text_area("نموذج وزاري سابق (اختياري، ألصق نص امتحان سابق ليقلّد أسلوبه)", key="sample", height=120)
    st.write(f"في المحفوظات **{len(S.exams)}** امتحان. الامتحان القادم: 1️⃣ انسخ النص. 2️⃣ ألصقه في ذكاء اصطناعي "
             "(ويمكنك إرفاق صورة امتحان وزاري سابق معه). 3️⃣ ألصق إجابته هنا.")
    st.code(exam_prompt(subj, lvl, sample), language=None)
    raw = st.text_area("إجابة الذكاء الاصطناعي كما هي", key=f"eraw{len(S.exams)}", height=200)
    if st.button("➕ احفظ الامتحان"):
        try:
            S.exams.append(parse_exam(raw))
            save_exams()
            st.rerun()
        except Exception as e:
            st.error("لم أستطع قراءة الامتحان. اطلب منه: «أعد الامتحان كاملاً كـ JSON فقط» ثم ألصقه.\n"
                     f"سبب الخطأ: {type(e).__name__}: {e}")
    st.stop()

if page.startswith("📝"):
    how = st.radio("طريقة التلخيص", ["📋 نسخ ولصق من أي ذكاء اصطناعي (الأدق)", "⚡ سريع (بدون ذكاء اصطناعي، ثوانٍ)",
                                       "🤖 بالذكاء الاصطناعي (بطيء)"])
    if how.startswith("📋"):
        st.write("1️⃣ انسخ النص التالي وألصقه في أي ذكاء اصطناعي تستطيع فتحه، وانتظر إجابته.")
        st.code("لخّص الدرس التالي تلخيصاً كاملاً ودقيقاً بالعربية، بعناوين ونقاط وتعاريف وأمثلة، "
                "دون إضافة معلومات من خارجه ودون إهمال أي مفهوم مهم.\n\nالدرس:\n" + S.text[:20000], language=None)
        pasted = st.text_area("2️⃣ ألصق هنا إجابة الذكاء الاصطناعي", height=300)
        if pasted.strip():
            st.markdown(pasted)
            st.download_button("⬇️ حمّل الملخص", pasted, "summary.md")
        st.stop()
    lvl = st.select_slider("مستوى التفصيل (للتلخيص السريع)", ["مختصر", "متوسط", "مفصّل"], "متوسط")
    key = ("sum_fast" + lvl) if how.startswith("⚡") else "sum_ai"
    if key not in S:
        if key.startswith("sum_fast"):
            S[key] = quick_summary(S.text, {"مختصر": 0.25, "متوسط": 0.4, "مفصّل": 0.65}[lvl])
        elif st.button("ابدأ التلخيص بالذكاء الاصطناعي"):
            S[key] = summarize(S.text)
    if key in S:
        st.markdown(S[key])
        st.download_button("⬇️ حمّل الملخص", S[key], "summary.md")

elif page.startswith("🃏"):
    flash(items("flash", 10))
    if st.button("🔄 بطاقات جديدة"):
        renew("flash")

else:
    kind, title = {"✅": ("tf", "صح أم خطأ؟"), "🔘": ("mcq", "اختر الإجابة الصحيحة"),
                   "✍️": ("written", "أسئلة كتابية"), "🏆": ("exam", "الاختبار الشامل")}[page.split()[0]]
    st.header(title)
    if kind == "exam" and S.src.startswith("📋"):
        exam_page()
        st.stop()
    show(items(kind), f"{kind}{S.gen}_")
    if st.button("🔄 أسئلة جديدة"):
        renew(kind)
