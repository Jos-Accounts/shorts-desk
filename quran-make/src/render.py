"""Text cards (Arabic via real shaping in headless Chromium) and ffmpeg compositing helpers.

Arabic is never drawn with ffmpeg drawtext. Each card is an HTML page rendered by
Chromium with the Amiri Quran font (OFL), screenshotted with a transparent background.
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FONT_FILE, H, W  # noqa: E402

SAFE_TOP = int(H * 0.12)        # 230 px: nothing above (TikTok UI)
SAFE_BOTTOM = int(H * 0.80)     # 1536 px: nothing below (TikTok UI)

CSS = """
@font-face { font-family: 'AmiriQ'; src: url("file:///{font}") format('truetype'); }
html, body { margin: 0; padding: 0; background: transparent; width: {w}px; height: {h}px; overflow: hidden; }
#wrap { position: absolute; left: 0; right: 0; top: {top}px; height: {zone}px;
        display: flex; flex-direction: column; justify-content: center; align-items: center; }
#ar { font-family: 'AmiriQ', serif; color: #ffffff; text-align: center; direction: rtl;
      font-size: {ar_size}px; line-height: 1.75; width: 960px;
      text-shadow: 0 4px 18px rgba(0,0,0,0.85), 0 0 6px rgba(0,0,0,0.6); }
#en { font-family: Georgia, Gelasio, 'Times New Roman', serif; color: #cfd2d6; text-align: center;
      font-size: {en_size}px; line-height: 1.35; width: 900px; margin-top: 46px;
      text-shadow: 0 2px 10px rgba(0,0,0,0.9); }
"""

CARD_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head>
<body><div id="wrap"><div id="ar">{arabic}</div><div id="en">{english}</div></div>
<script>
(function () {{
  const zone = {zone};
  const ar = document.getElementById('ar'), en = document.getElementById('en'), wrap = document.getElementById('wrap');
  let arS = {ar_size}, enS = {en_size};
  function h() {{ return wrap.scrollHeight; }}
  // shrink until the whole block fits inside the safe zone
  for (let i = 0; i < 60; i++) {{
    ar.style.fontSize = arS + 'px'; en.style.fontSize = enS + 'px';
    if (ar.getBoundingClientRect().height + en.getBoundingClientRect().height + 46 <= zone - 40) break;
    arS -= 3; enS -= 1.5;
  }}
  document.body.dataset.ready = '1';
}})();
</script></body></html>"""

CREDIT_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
@font-face { font-family: 'AmiriQ'; src: url("file:///{font}") format('truetype'); }
html, body { margin:0; padding:0; background: transparent; width:{w}px; height:{h}px; overflow:hidden; }
#c { position:absolute; left:0; right:0; top:{top}px; text-align:center; color:#e6e1d3;
      text-shadow: 0 2px 10px rgba(0,0,0,0.95); }
#ar { font-family:'AmiriQ', serif; font-size:50px; direction:rtl; }
#en { font-family: Georgia, Gelasio, serif; font-size:34px; margin-top:12px; color:#cfd2d6; }
</style></head><body><div id="c">
<div id="ar">{surah_ar}</div>
<div id="en">{line}</div>
</div></body></html>"""


def _fill(template: str, **kw) -> str:
    """Replace {key} tokens only (CSS/JS braces are left alone)."""
    out = template
    for k, v in kw.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def _screenshot_html(page, html_text: str, out: Path) -> None:
    page.set_viewport_size({"width": W, "height": H})
    page.set_content(html_text, wait_until="load")
    page.evaluate("document.fonts.ready")
    page.wait_for_function("document.fonts.status === 'loaded'")
    try:
        page.wait_for_function("document.body.dataset.ready === '1'", timeout=3000)
    except Exception:
        pass
    page.screenshot(path=str(out), omit_background=True, full_page=False,
                    clip={"x": 0, "y": 0, "width": W, "height": H})


def render_cards(ayat: list[dict], out_dir: Path) -> list[Path]:
    """One transparent 1080x1920 PNG per ayah (Arabic + English, centred in the safe zone)."""
    from playwright.sync_api import sync_playwright
    out_dir.mkdir(parents=True, exist_ok=True)
    font_url = FONT_FILE.as_posix()
    zone = SAFE_BOTTOM - SAFE_TOP
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        for i, a in enumerate(ayat):
            # Caption-style ornate brackets around the Arabic verse.
            ar_text = f"﴾{a['arabic']}﴿"
            css = _fill(CSS, font=font_url, w=W, h=H, top=SAFE_TOP, zone=zone, ar_size=112, en_size=46)
            doc = _fill(CARD_HTML, css=css, arabic=html.escape(ar_text), english=html.escape(a["english"]),
                        zone=zone, ar_size=112, en_size=46)
            out = out_dir / f"card_{i:02d}.png"
            _screenshot_html(page, doc, out)
            paths.append(out)
        browser.close()
    return paths


# ---------- cinematic style (one phrase at a time, low on the frame, like a film subtitle) ----------

PHRASE_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
@font-face { font-family: 'Hafs'; src: url("{font_quran}"); }
@font-face { font-family: 'UiAr'; src: url("{font_ui}"); }
html, body { margin:0; padding:0; background:transparent; width:{w}px; height:{h}px; overflow:hidden; }
#box { position:absolute; left:0; right:0; top:{cy}px; transform:translateY(-50%);
       display:flex; flex-direction:column; align-items:center; }
#t { font-family:'Hafs'; color:#ffffff; direction:rtl; text-align:center; white-space:nowrap;
     font-size:{size}px; line-height:1.75; max-width:{maxw}px;
     text-shadow: 0 2px 6px rgba(0,0,0,0.75), 0 0 18px rgba(0,0,0,0.45); }
#t.wrap { white-space:normal; }
#c1 { font-family:'UiAr', serif; color:#f2efe6; direction:rtl; font-size:{c1}px; line-height:1.6;
      text-shadow: 0 2px 8px rgba(0,0,0,0.85); }
#c2 { font-family: Georgia, Gelasio, serif; color:#c9ccd1; font-size:{c2}px; margin-top:14px; letter-spacing:0.5px;
      text-shadow: 0 2px 8px rgba(0,0,0,0.85); }
</style></head><body><div id="box">{body}</div>
<script>
window.fit = function () {
  const t = document.getElementById('t');
  if (t) {
    let s = {size};
    while (t.scrollWidth > {maxw} && s > {minsize}) { s -= 2; t.style.fontSize = s + 'px'; }
    if (t.scrollWidth > {maxw}) { t.classList.add('wrap'); }
  }
  document.body.dataset.ready = '1';
};
</script></body></html>"""


def _data_url(p: Path) -> str:
    import base64
    return "data:font/ttf;base64," + base64.b64encode(p.read_bytes()).decode()


def phrase_layout(w: int, h: int, layout: str | None = None) -> dict:
    if layout == "owner":   # owner style: Arabic centred in the lower half, room for the English line below
        if h > w:
            return dict(cy=int(h * 0.62), size=80, minsize=56, maxw=w - 100, c1=46, c2=30)
        return dict(cy=int(h * 0.70), size=72, minsize=54, maxw=int(w * 0.8), c1=46, c2=30)
    if h > w:   # 9:16 — keep clear of TikTok's bottom 20 % UI
        return dict(cy=int(h * 0.70), size=80, minsize=56, maxw=w - 100, c1=46, c2=30)
    return dict(cy=int(h * 0.885), size=72, minsize=54, maxw=int(w * 0.8), c1=46, c2=30)  # 16:9 film subtitle


def render_phrases(texts: list[str], out_dir: Path, w: int, h: int, layout: str | None = None) -> list[Path]:
    """One transparent PNG per phrase (Quran text in the KFGQPC Uthmanic Hafs font, real shaping in Chromium)."""
    from playwright.sync_api import sync_playwright
    from common import FONT_QURAN, FONT_UI
    out_dir.mkdir(parents=True, exist_ok=True)
    lay = phrase_layout(w, h, layout)
    fq, fu = _data_url(FONT_QURAN), _data_url(FONT_UI)
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w, "height": h})
        for i, t in enumerate(texts):
            doc = _fill(PHRASE_HTML, font_quran=fq, font_ui=fu, w=w, h=h, body=f'<div id="t">{html.escape(t)}</div>', **lay)
            out = out_dir / f"phrase_{i:02d}.png"
            _shot(page, doc, out, w, h)
            paths.append(out)
        browser.close()
    return paths


def render_credit_line(surah_ar: str, line: str, out: Path, w: int, h: int, layout: str | None = None) -> Path:
    from playwright.sync_api import sync_playwright
    from common import FONT_QURAN, FONT_UI
    lay = phrase_layout(w, h, layout)
    body = f'<div id="c1">{html.escape(surah_ar)}</div><div id="c2">{html.escape(line)}</div>'
    doc = _fill(PHRASE_HTML, font_quran=_data_url(FONT_QURAN), font_ui=_data_url(FONT_UI), w=w, h=h, body=body, **lay)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w, "height": h})
        _shot(page, doc, out, w, h)
        browser.close()
    return out


ENGLISH_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body { margin:0; padding:0; background:transparent; width:{w}px; height:{h}px; overflow:hidden; }
#e { position:absolute; left:50%; top:{top}px; transform:translateX(-50%); width:{maxw}px; text-align:center;
     font-family: Georgia, Gelasio, 'Times New Roman', serif; font-size:{size}px; line-height:1.42; color:#e4e4e0;
     opacity:0.82; letter-spacing:0.2px; text-shadow: 0 2px 6px rgba(0,0,0,0.8), 0 0 14px rgba(0,0,0,0.5); }
</style></head><body><div id="e">{text}</div>
<script>
window.fit = function () {
  const e = document.getElementById('e'); let s = {size};
  const lh = () => parseFloat(getComputedStyle(e).lineHeight);
  while (e.scrollHeight > lh() * 2.2 && s > {minsize}) { s -= 1; e.style.fontSize = s + 'px'; }  // at most 2 lines
  document.body.dataset.ready = '1';
};
</script></body></html>"""


def render_english(texts: list[str], out_dir: Path, w: int, h: int) -> list[Path]:
    """Owner style: one transparent PNG per ayah with the English translation, small and light, just under the
    Arabic line (phrase_layout 'owner')."""
    from playwright.sync_api import sync_playwright
    lay = phrase_layout(w, h, "owner")
    size, minsize = (30, 22) if w > h else (34, 24)
    maxw = int(w * 0.72) if w > h else w - 140
    top = lay["cy"] + int(lay["size"] * 1.05)
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w, "height": h})
        for i, t in enumerate(texts):
            doc = _fill(ENGLISH_HTML, w=w, h=h, top=top, maxw=maxw, size=size, minsize=minsize, text=html.escape(t))
            out = out_dir / f"english_{i:02d}.png"
            page.set_viewport_size({"width": w, "height": h})
            page.set_content(doc, wait_until="load")
            page.evaluate("document.fonts.ready")
            page.evaluate("window.fit()")
            page.screenshot(path=str(out), omit_background=True, clip={"x": 0, "y": 0, "width": w, "height": h})
            paths.append(out)
        browser.close()
    return paths


def _shot(page, doc: str, out: Path, w: int, h: int) -> None:
    page.set_viewport_size({"width": w, "height": h})
    page.set_content(doc, wait_until="load")
    page.evaluate("Promise.all([document.fonts.load('40px Hafs'), document.fonts.load('40px UiAr')])")
    page.evaluate("document.fonts.ready")
    page.wait_for_function("[...document.fonts].every(f => f.status === 'loaded')")
    page.evaluate("window.fit()")  # fit only after the real fonts are in, so widths are measured correctly
    page.screenshot(path=str(out), omit_background=True, clip={"x": 0, "y": 0, "width": w, "height": h})


def render_credit(surah_ar: str, line: str, out: Path) -> Path:
    from playwright.sync_api import sync_playwright
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = _fill(CREDIT_HTML, font=FONT_FILE.as_posix(), w=W, h=H, top=1330,
                surah_ar=html.escape(surah_ar), line=html.escape(line))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        _screenshot_html(page, doc, out)
        browser.close()
    return out
