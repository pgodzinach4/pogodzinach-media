"""Neon reel renderer for Po Godzinach (cairo + OpenCV, piped to ffmpeg).

Usage:  python render.py <module> <out_dir> key:instagram key:tiktok ...
Module defines REELS, TH, CTA_IG, CTA_TT (see reels template in README).
Scene: (spoken, caption_words, highlight_idx, icon, params)
params: lvl=[a,b] battery, run=1 timer, check=1 list ticks, cta=1 final scene.
"""
import sys, os, math, random, importlib, subprocess, tempfile, wave
import numpy as np, cv2, cairocffi as cairo
from tts import say

W, H, FPS = 1080, 1920, 30
GAP, LEAD, MIN, TAIL = 0.18, 0.3, 1.25, 0.6
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")
BG_TOP, BG_BOT = (5, 9, 22), (9, 16, 38)

def hx(c):
    c = c.lstrip("#"); return tuple(int(c[i:i+2], 16) / 255 for i in (0, 2, 4))

def ease(t): t = max(0, min(1, t)); return 1 - (1 - t) ** 3

# ---------- fonts (cairo toy API via fontconfig name) ----------
def _register_fonts():
    conf = os.path.expanduser("~/.fonts")
    os.makedirs(conf, exist_ok=True)
    for f in os.listdir(FONT_DIR):
        d = os.path.join(conf, f)
        if not os.path.exists(d): os.symlink(os.path.join(FONT_DIR, f), d)
    subprocess.run(["fc-cache", "-f"], capture_output=True)
_register_fonts()

class _E:
    def __init__(s, t): s.x_bearing, s.y_bearing, s.width, s.height, s.x_advance, s.y_advance = t
def ext(c, txt): return _E(c.text_extents(txt))

def font(ctx, size, weight="Black"):
    ctx.select_font_face("Lato " + weight if weight != "Bold" else "Lato", cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(size)

# ---------- icons (drawn in a 300x300 box centred at 0,0) ----------
def _rr(c, x, y, w, h, r):
    c.new_sub_path(); c.arc(x+w-r, y+r, r, -math.pi/2, 0); c.arc(x+w-r, y+h-r, r, 0, math.pi/2)
    c.arc(x+r, y+h-r, r, math.pi/2, math.pi); c.arc(x+r, y+r, r, math.pi, 1.5*math.pi); c.close_path()

def icon(c, name, p, t):
    """t = 0..1 progress inside the scene (for small animations)."""
    if name == "question":
        c.arc(0, 0, 130, 0, 2*math.pi); c.stroke()
        c.move_to(-40, -40); c.curve_to(-40, -95, 45, -95, 45, -40); c.curve_to(45, -5, 0, 0, 0, 35); c.stroke()
        c.arc(0, 78, 9, 0, 2*math.pi); c.fill()
    elif name == "sofa":
        _rr(c, -120, -60, 240, 80, 22); c.stroke()
        _rr(c, -150, -20, 300, 70, 25); c.stroke()
        for x in (-130, 130): c.move_to(x, 50); c.line_to(x, 80); c.stroke()
    elif name == "calendar":
        _rr(c, -125, -105, 250, 230, 24); c.stroke()
        c.move_to(-125, -40); c.line_to(125, -40); c.stroke()
        for x in (-60, 60): c.move_to(x, -135); c.line_to(x, -80); c.stroke()
        n = 6 if not p.get("check") else int(1 + 5*ease(t*1.4))
        for i in range(n):
            cx, cy = -75 + (i % 3) * 75, 5 + (i // 3) * 60
            c.arc(cx, cy, 9, 0, 2*math.pi); c.fill()
    elif name == "cloud":
        c.move_to(-110, 40); c.curve_to(-170, 40, -160, -45, -95, -35)
        c.curve_to(-80, -110, 40, -115, 55, -45); c.curve_to(130, -70, 160, 40, 90, 40); c.close_path(); c.stroke()
        for r, x, y in ((10, -60, 85), (7, -90, 120)): c.arc(x, y, r, 0, 2*math.pi); c.stroke()
    elif name == "list":
        _rr(c, -110, -140, 220, 280, 22); c.stroke()
        k = 3 if not p.get("check") else int(ease(t*1.3) * 3.99)
        for i in range(3):
            y = -75 + i * 70
            _rr(c, -75, y-18, 36, 36, 6); c.stroke()
            c.move_to(-15, y); c.line_to(75, y); c.stroke()
            if i < k:
                c.move_to(-68, y); c.line_to(-58, y+10); c.line_to(-42, y-12); c.stroke()
    elif name == "timer":
        c.arc(0, 20, 125, 0, 2*math.pi); c.stroke()
        _rr(c, -28, -150, 56, 30, 8); c.stroke()
        a = -math.pi/2 + 2*math.pi*(ease(t) if p.get("run") else 0.75)
        c.save(); c.set_line_width(c.get_line_width()*1.6)
        c.arc(0, 20, 95, -math.pi/2, a); c.stroke(); c.restore()
        font(c, 72); txt = "15"
        e = ext(c, txt); c.move_to(-e.width/2 - e.x_bearing, 20 + e.height/2); c.show_text(txt)
    elif name == "check":
        prog = ease(t*2.2)
        c.arc(0, 0, 130, -math.pi/2, -math.pi/2 + 2*math.pi*max(0.05, prog)); c.stroke()
        c.move_to(-55, 0); c.line_to(-15, 40); c.line_to(60, -45); c.stroke()
    elif name == "arrow":
        c.move_to(-150, 90); c.line_to(-60, 0); c.line_to(-10, 40); c.line_to(130, -90); c.stroke()
        c.move_to(60, -95); c.line_to(135, -95); c.line_to(135, -20); c.stroke()
    elif name == "battery":
        _rr(c, -140, -75, 260, 150, 24); c.stroke()
        _rr(c, 125, -30, 25, 60, 6); c.fill()
        a, b = p.get("lvl", [0.3, 0.9]); v = a + (b - a) * ease(t*1.3)
        _rr(c, -120, -55, max(8, 220*v), 110, 12); c.fill()
    elif name == "phone":
        _rr(c, -85, -150, 170, 300, 28); c.stroke()
        c.move_to(-25, 120); c.line_to(25, 120); c.stroke()
        for i in range(3): c.move_to(-50, -80 + i*45); c.line_to(50 - i*25, -80 + i*45); c.stroke()
    elif name == "moon":
        r1, (cx2, cy2), r2 = 125, (62, -52), 105
        d = math.hypot(cx2, cy2); a_ = (r1*r1 - r2*r2 + d*d) / (2*d); h_ = math.sqrt(max(0, r1*r1 - a_*a_))
        bx, by = a_*cx2/d, a_*cy2/d
        p1 = (bx + h_*cy2/d, by - h_*cx2/d); p2 = (bx - h_*cy2/d, by + h_*cx2/d)
        t1 = math.atan2(p1[1], p1[0]); t2 = math.atan2(p2[1], p2[0])
        c.new_path(); c.arc(0, 0, r1, t2, t1 + 2*math.pi)
        c.arc_negative(cx2, cy2, r2, math.atan2(p1[1]-cy2, p1[0]-cx2), math.atan2(p2[1]-cy2, p2[0]-cx2)); c.close_path(); c.stroke()
        for x, y, r in ((120, -125, 9), (150, -70, 6), (80, -160, 5)):
            c.arc(x, y, r * (0.7 + 0.3*math.sin(t*12 + x)), 0, 2*math.pi); c.fill()
    elif name == "clock":
        c.arc(0, 0, 130, 0, 2*math.pi); c.stroke()
        a = -math.pi/2 + t * math.pi * 1.5
        c.move_to(0, 0); c.line_to(0, -85); c.stroke()
        c.move_to(0, 0); c.line_to(70*math.cos(a), 70*math.sin(a)); c.stroke()
    elif name == "plans":
        for i, h in enumerate((70, 120, 180)):
            hh = h * ease(t*1.5 - i*0.15)
            _rr(c, -120 + i*85, 110 - hh, 60, max(4, hh), 10); c.stroke()
        c.move_to(-130, 130); c.line_to(130, 130); c.stroke()
    else:
        c.arc(0, 0, 120, 0, 2*math.pi); c.stroke()

# ---------- layout ----------
def layout_words(c, words, size, maxw=940):
    font(c, size); sp = ext(c, " ").x_advance * 1.6
    lines, cur, w = [], [], 0
    for i, wd in enumerate(words):
        ww = ext(c, wd).x_advance
        if cur and w + sp + ww > maxw: lines.append(cur); cur, w = [], 0
        cur.append((i, wd, ww)); w += (sp if len(cur) > 1 else 0) + ww
    if cur: lines.append(cur)
    return lines, sp

STARS = [(random.Random(i).random()*W, random.Random(i+999).random()*H, random.Random(i+7).random()) for i in range(110)]

def bg_layer(pal, t, seed):
    """Small aurora canvas (quarter size), returned as float32 BGR 0..1 at quarter res."""
    w, h = W//4, H//4
    img = np.zeros((h, w, 3), np.float32)
    r = random.Random(seed)
    spots = [(pal[0], 0.25, 0.30), (pal[1], 0.75, 0.55), (pal[0], 0.35, 0.80), (pal[1], 0.15, 0.10)]
    for k, (col, x, y) in enumerate(spots):
        dx = math.sin(t*0.35 + k*1.7 + seed) * 0.08; dy = math.cos(t*0.25 + k) * 0.05
        cx, cy = int((x+dx)*w), int((y+dy)*h)
        rgb = hx(col); bgr = (rgb[2], rgb[1], rgb[0])
        cv2.ellipse(img, (cx, cy), (int(w*0.22), int(h*0.18)), 0, 0, 360, [v*0.55 for v in bgr], -1)
    img = cv2.GaussianBlur(img, (0, 0), 28)
    # vertical light streaks
    for k in range(3):
        x = int((0.2 + 0.3*k + 0.05*math.sin(t*0.3+k)) * w)
        cv2.line(img, (x, 0), (x, h), (0.10, 0.07, 0.04), 10)
    return cv2.GaussianBlur(img, (0, 0), 6)

def base_bg():
    g = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top = np.array(BG_TOP[::-1], np.float32)/255; bot = np.array(BG_BOT[::-1], np.float32)/255
    return np.repeat((top*(1-g) + bot*g)[:, None, :].reshape(H, 1, 3), W, axis=1)

BASE = None

def glow(layer, strength=1.4):
    small = cv2.resize(layer, (W//4, H//4), interpolation=cv2.INTER_AREA)
    g = cv2.GaussianBlur(small, (0, 0), 9) * strength + cv2.GaussianBlur(small, (0, 0), 3) * 0.6
    return cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)

def surf_to_np(s):
    a = np.ndarray((H, W, 4), np.uint8, s.get_data()).astype(np.float32) / 255
    return a[..., :3], a[..., 3:4]   # premultiplied BGR, alpha

# ---------- build one reel ----------
def build(mod, key, variant, outdir):
    global BASE
    if BASE is None: BASE = base_bg()
    R = mod.REELS[key]; TH = mod.TH
    pal = TH[R["theme"]]
    cta = mod.CTA_TT if variant == "tiktok" else mod.CTA_IG
    scenes = [list(s) for s in R["scenes"]]
    last = scenes[-1]; last[0], last[1], last[2] = cta[0], cta[1], cta[2]; pill = ''.join(ch for ch in cta[3] if ord(ch) < 0x2000).strip()
    tmp = tempfile.mkdtemp()
    # TTS per scene + timing
    t0, timeline, audio_parts = LEAD, [], []
    for i, sc in enumerate(scenes):
        wav = os.path.join(tmp, f"s{i}.wav"); d = say(sc[0], wav)
        dur = max(MIN, d + GAP) + (TAIL if i == len(scenes)-1 else 0)
        timeline.append((t0, dur, d)); audio_parts.append((wav, t0)); t0 += dur
    total = t0
    # mix audio
    mix = np.zeros((int(total*44100)+44100, 2), np.float32)
    for wav, st in audio_parts:
        with wave.open(wav) as w: a = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2) / 32768
        i0 = int(st*44100); mix[i0:i0+len(a)] += a
    mix = (np.clip(mix[:int(total*44100)], -1, 1) * 32767).astype(np.int16)
    aw = os.path.join(tmp, "mix.wav")
    with wave.open(aw, "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes(mix.tobytes())
    # encoder
    out = os.path.join(outdir, f"rolka_{key}_{variant}.mp4"); tmpout = out + ".tmp.mp4"
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
        "-r", str(FPS), "-i", "-", "-i", aw, "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-preset", "medium",
        "-crf", "20", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest", "-movflags", "+faststart", tmpout],
        stdin=subprocess.PIPE)
    seed = sum(map(ord, key)) % 97
    nf = int(total * FPS)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    bg_cache = {}
    for f in range(nf):
        t = f / FPS
        si = 0
        for i, (st, du, _) in enumerate(timeline):
            if t >= st: si = i
        st, du, sd = timeline[si]; lt = t - st
        cpal = pal[si % len(pal)]
        # background with crossfade from previous scene palette
        bk = (si, f // 2)
        if bk not in bg_cache:
            bg_cache.clear()
            b = bg_layer(cpal, t, seed)
            if si > 0 and lt < 0.4:
                pb = bg_layer(pal[(si-1) % len(pal)], t, seed); a = ease(lt/0.4); b = pb*(1-a) + b*a
            bg_cache[bk] = cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)
        frame = BASE + bg_cache[bk]
        # scene fade
        fin = ease(lt / 0.25); fout = 1.0 if si == len(scenes)-1 else min(1, max(0, (du - lt) / 0.22))
        vis = fin * fout
        sc = scenes[si]; words, hl, ic, prm = sc[1], sc[2], sc[3], sc[4]
        col = hx(cpal[0])
        # --- draw sharp layer (text + icon) and a glow-source layer
        surf.flush(); c = cairo.Context(surf)
        c.set_operator(cairo.OPERATOR_CLEAR); c.paint(); c.set_operator(cairo.OPERATOR_OVER)
        glow_s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); g = cairo.Context(glow_s)
        # stars
        for (x, y, k) in STARS:
            a = 0.25 + 0.35 * (0.5 + 0.5*math.sin(t*1.5 + k*20))
            c.set_source_rgba(1, 1, 1, a); c.arc(x, y, 1.2 + k*1.3, 0, 2*math.pi); c.fill()
        # label
        font(c, 30, "Bold"); lab = "P O   G O D Z I N A C H"
        e = ext(c, lab); c.set_source_rgba(1, 1, 1, 0.55); c.move_to(W/2 - e.x_advance/2, 175); c.show_text(lab)
        # caption words, revealed over speech
        size = 96 if len(" ".join(words)) < 22 else 84
        lines, sp = layout_words(c, words, size)
        nw = max(1, len(words)); span = max(0.3, sd * 0.85)
        lens = [len(w_)+2 for w_ in words]; acc = np.cumsum([0]+lens[:-1]) / sum(lens)
        y = 360
        for line in lines:
            lw = sum(ww for _, _, ww in line) + sp*(len(line)-1); x = W/2 - lw/2
            for (i, wd, ww) in line:
                wt = ease((lt - acc[i]*span) / 0.18)
                if wt > 0:
                    a = wt * vis; dy = (1 - wt) * 18
                    if i in hl:
                        for ctx_ in (c, g):
                            font(ctx_, size); ctx_.set_source_rgba(*col, a if ctx_ is c else a*0.45); ctx_.move_to(x, y + dy); ctx_.show_text(wd)
                    else:
                        font(c, size); c.set_source_rgba(1, 1, 1, a); c.move_to(x, y + dy); c.show_text(wd)
                x += ww + sp
            y += size * 1.18
        # icon
        it = ease(lt / 0.35); ia = it * vis
        if ia > 0:
            pulse = 1 + 0.025*math.sin(t*3)
            for ctx_ in (c, g):
                ctx_.save(); ctx_.translate(W/2, 1150); ctx_.scale((0.8 + 0.2*it)*pulse*1.25, (0.8 + 0.2*it)*pulse*1.25)
                ctx_.set_line_width(11); ctx_.set_line_cap(cairo.LINE_CAP_ROUND); ctx_.set_line_join(cairo.LINE_JOIN_ROUND)
                ctx_.new_path(); ctx_.set_source_rgba(*col, ia); icon(ctx_, ic, prm, lt / max(0.6, du)); ctx_.restore()
        # CTA pill
        if prm.get("cta"):
            pa = ease((lt - 0.4) / 0.35)
            if pa > 0:
                font(c, 44, "Black"); e = ext(c, pill); pw = e.x_advance + 110; ph = 104
                px, py = W/2 - pw/2, 1640 + (1-pa)*30
                for ctx_ in (c, g):
                    ctx_.new_path(); ctx_.set_line_width(5); _rr(ctx_, px, py, pw, ph, ph/2); ctx_.set_source_rgba(*col, pa); ctx_.stroke()
                _rr(c, px, py, pw, ph, ph/2); c.set_source_rgba(0.02, 0.05, 0.12, 0.55*pa); c.fill()
                c.set_source_rgba(*col, pa); c.move_to(W/2 - e.x_advance/2, py + ph/2 + 16); c.show_text(pill)
        surf.flush(); glow_s.flush()
        sharp, alpha = surf_to_np(surf)
        gsrc, _ = surf_to_np(glow_s)
        frame = frame * (1 - alpha) + sharp
        frame = frame + glow(gsrc, 1.6)
        ff.stdin.write((np.clip(frame, 0, 1) * 255).astype(np.uint8).tobytes())
    ff.stdin.close(); ff.wait()
    os.replace(tmpout, out)
    print(key, variant, f"{total:.1f}s", flush=True)
    return out

if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    mod = importlib.import_module(sys.argv[1]); outd = sys.argv[2]; os.makedirs(outd, exist_ok=True)
    for job in sys.argv[3:]:
        k, v = job.split(":"); build(mod, k, v, outd)
