"""'Ask a Snowshoe Broker' videos: one buyer question, clean white layout, color-coded sides,
simple graphics. Used when a buildings/<slug>.yaml has `format: ask`.
Scenes (see buildings/ask-village-or-silver-creek.yaml): split, list, photo, bars, bill, cards, end.
Every scene, photo and item can start on a `cue` phrase from the script, in spoken order."""
import json, pathlib, re, subprocess
from PIL import Image, ImageDraw, ImageFont
import videobot as vb

W, H, FPS = 1920, 1080, 30
INK, WHITE, GREY, MUTE = (18, 30, 42), (248, 250, 251), (222, 229, 234), (84, 98, 110)
COLORS = {'orange': (255, 151, 31), 'blue': (28, 120, 190), 'green': (38, 120, 84), 'ink': INK}
PANEL = 1130      # width of the photo side in a list scene
TR = 0.40         # scene push, seconds
LEAD, TAIL = 0.5, 4.5
FD = vb.ROOT / 'assets' / 'fonts'
_f = {}


def hd(s):
    return _f.setdefault(('h', s), ImageFont.truetype(str(FD / 'BarlowCondensed-Bold.ttf'), s))


def bd(s):
    return _f.setdefault(('b', s), ImageFont.truetype(str(FD / 'Barlow-SemiBold.ttf'), s))


def on(c):
    return INK if c == COLORS['orange'] else WHITE


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def fit(text, size, width):
    """Largest headline size (in steps) at which the longest line fits."""
    while size > 60 and max(hd(size).getlength(l) for l in text.split('\n')) > width:
        size -= 4
    return hd(size)


def tag_img(text, color, size=54):
    f = hd(size)
    w, h = int(f.getlength(text)) + 48, size + 26
    im = Image.new('RGB', (w, h), color)
    ImageDraw.Draw(im).text((24, h / 2), text, font=f, fill=on(color), anchor='lm')
    return im


def item_img(text, color, width):
    s = 50
    while bd(s).getlength(text) > width - 85 and s > 34:
        s -= 2
    im = Image.new('RGBA', (width, 64), (0, 0, 0, 0))
    big = Image.new('RGBA', (240, 240), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.ellipse([0, 0, 239, 239], fill=color)
    d.line([(64, 124), (108, 168), (180, 80)], fill=on(color), width=30, joint='curve')
    im.alpha_composite(big.resize((60, 60), Image.LANCZOS), (0, 2))
    ImageDraw.Draw(im).text((85, 32), text, font=bd(s), fill=INK, anchor='lm')
    return im


class Photo:
    """A still with a slow zoom. x/y (0-1) pick what stays in frame when cropped."""
    def __init__(self, path, w, h, x=.5, y=.5, note=None, zoom=0.07, flip=False, tight=1.0):
        im = Image.open(path).convert('RGB')
        s = max(w / im.width, h / im.height) * 1.25 * tight      # tight > 1 crops in closer
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        cw, ch = round(w * 1.25), round(h * 1.25)
        l, t = int((im.width - cw) * x), int((im.height - ch) * y)
        self.im, self.w, self.h = im.crop((l, t, l + cw, t + ch)), w, h
        self.zoom, self.flip, self.note = zoom, flip, note

    def frame(self, p):
        p = 1 - p if self.flip else p
        k = 1.25 / (1 + self.zoom * p)
        ox, oy = (self.im.width - self.w * k) / 2, (self.im.height - self.h * k) / 2
        im = self.im.transform((self.w, self.h), Image.AFFINE, (k, 0, ox, 0, k, oy), Image.BICUBIC)
        if self.note:
            d = ImageDraw.Draw(im)
            f = bd(30)
            d.rectangle([0, self.h - 52, f.getlength(self.note) + 40, self.h], fill=INK)
            d.text((20, self.h - 26), self.note, font=f, fill=WHITE, anchor='lm')
        return im


class Clock:
    """Finds cue phrases in spoken order."""
    def __init__(self, words):
        self.words = words
        self.flat = [(t, i) for i, w in enumerate(words) for t in vb.toks(w['text'])]
        self.pos = 0

    def at(self, cue, move=True):
        ct = vb.toks(cue)
        for k in range(self.pos, len(self.flat) - len(ct) + 1):
            if [t for t, _ in self.flat[k:k + len(ct)]] == ct:
                if move:
                    self.pos = k
                return self.words[self.flat[k][1]]['start'] + LEAD
        raise SystemExit(f'cue not found in order: {cue!r}')


class Scene:
    cap_x, cap_y = W // 2, 1010

    def __init__(self, s, t0, clock, path):
        self.s, self.t0, self.t1 = s, t0, None
        self.photos = []
        for i, p in enumerate(s.get('photos', [])):
            p = {'file': p} if isinstance(p, str) else p
            t = clock.at(p['cue']) if p.get('cue') and i else t0
            self.photos.append([t - (0.15 if i else 0), p, path(p['file'])])

    def load(self, w, h):
        for i, e in enumerate(self.photos):
            p = e[1]
            e.append(Photo(e[2], w, h, p.get('x', .5), p.get('y', .5), p.get('note'), flip=bool(i % 2), tight=p.get('tight', 1.0)))

    def unload(self):
        for e in self.photos:
            del e[3:]

    def photo_at(self, t):
        """Current photo; the next one wipes in over the last."""
        i = max(k for k, e in enumerate(self.photos) if k == 0 or t >= e[0])
        ends = [e[0] for e in self.photos[1:]] + [self.t1 + TR]
        prog = lambda k: (t - self.photos[k][0]) / max(.1, ends[k] + .3 - self.photos[k][0])
        im = self.photos[i][3].frame(min(1, max(0, prog(i))))
        q = ease((t - self.photos[i][0]) / .35)
        if i and q < 1:
            old = self.photos[i - 1][3].frame(min(1, prog(i - 1)))
            x = round(im.width * (1 - q))
            old.paste(im.crop((x, 0, im.width, im.height)), (x, 0))
            im = old
        return im


class Split(Scene):
    """Two or three sides, one question."""
    def __init__(self, *a):
        super().__init__(*a)
        self.cap_y = 1030
        self.shows = [a[2].at(p['show']) if p.get('show') else None for p in self.s['photos']]   # tag waits for `show`

    def load(self, *_):
        n = len(self.photos)
        self.pw = (W - 12 * (n - 1)) // n
        super().load(self.pw, 690)
        self.base = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        d.text((60, 712), self.s['title'], font=fit(self.s['title'], 180, W - 120), fill=INK)
        if self.s.get('series'):
            f = bd(42)
            d.text((W - 60, 735), self.s['series'], font=f, fill=MUTE, anchor='ra') \
                if hd(180).getlength(self.s['title']) < W - 200 - f.getlength(self.s['series']) else \
                d.text((64, 915), self.s['series'], font=f, fill=MUTE)

    def draw(self, t):
        im = self.base.copy()
        p = (t - self.t0) / (self.t1 + TR - self.t0)
        for i, e in enumerate(self.photos):
            x = i * (self.pw + 12)
            im.paste(e[3].frame(min(1, max(0, p))), (x, 0))
            g = tag_img(e[1]['tag'], COLORS[e[1]['color']], 64)
            q = ease((t - (self.shows[i] or self.t0 + .3 + .2 * i)) / .35)
            if q > 0:
                im.paste(g.crop((0, 0, max(1, round(g.width * q)), g.height)), (x + (60 if len(self.photos) < 3 else 36), 570))
        return im


class ListScene(Scene):
    """Photo on one side, headline and check items on the other."""
    def __init__(self, s, t0, clock, path):
        keep = clock.pos
        super().__init__(s, t0, clock, path)
        clock.pos = keep
        self.items = [(clock.at(i['cue']), i['text']) for i in s['items']]
        self.right = s.get('side', 'right') == 'right'
        self.cap_x = PANEL // 2 if self.right else W - PANEL // 2

    def load(self, *_):
        super().load(PANEL, H)
        c, pw = COLORS[self.s['color']], W - PANEL
        self.base = Image.new('RGB', (W, H), WHITE)
        self.x = (PANEL if self.right else 0) + 65
        d = ImageDraw.Draw(self.base)
        self.base.paste(tag_img(self.s['tag'], c), (self.x, 110))
        f = fit(self.s['title'], 132, pw - 125)
        d.multiline_text((self.x, 215), self.s['title'], font=f, fill=INK, spacing=4)
        self.y0 = d.multiline_textbbox((self.x, 215), self.s['title'], font=f, spacing=4)[3] + 60
        self.imgs = [item_img(x, c, pw - 110) for _, x in self.items]

    def draw(self, t):
        im = self.base.copy()
        im.paste(self.photo_at(t), (0 if self.right else W - PANEL, 0))
        step = min(100, (H - 70 - self.y0) // max(1, len(self.imgs)))
        for i, ((st, _), g) in enumerate(zip(self.items, self.imgs)):
            q = ease((t - st + .1) / .3)
            if q > 0:
                a = g if q >= 1 else Image.composite(g, Image.new('RGBA', g.size), g.getchannel('A').point(lambda v: int(v * q)))
                im.paste(a, (self.x + round(40 * (1 - q)), self.y0 + i * step), a)
        return im


class PhotoScene(Scene):
    """Full-width photo with a white headline bar."""
    def load(self, *_):
        super().load(W, 800)
        self.cap_y = 742
        self.base = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        d.rectangle([60, 856, 74, 1024], fill=COLORS[self.s.get('color', 'orange')])
        d.text((110, 940), self.s['title'], font=fit(self.s['title'], 160, W - 200), fill=INK, anchor='lm')

    def draw(self, t):
        im = self.base.copy()
        im.paste(self.photo_at(t), (0, 0))
        return im


class Bars(Scene):
    """Bars on a shared scale, e.g. season length. from/to are 0-1 along the scale."""
    def __init__(self, s, t0, clock, path):
        super().__init__(s, t0, clock, path)
        self.bars = [(clock.at(b['cue']), b) for b in s['bars']]
        self.adds = [clock.at(b['add']['cue']) if b.get('add') else None for _, b in self.bars]   # second piece on the end of a bar
        self.cap_y = 985

    def load(self, *_):
        self.base = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        d.text((120, 70), self.s['title'], font=fit(self.s['title'], 150, W - 240), fill=INK)
        for i, (_, b) in enumerate(self.bars):
            y = 310 + i * 260
            d.text((120, y), b['tag'], font=hd(64), fill=INK)
            d.rectangle([120, y + 85, 1800, y + 195], fill=GREY)
        y = 310 + len(self.bars) * 260 + 5
        l, r = self.s.get('ends', ['', ''])
        d.text((120, y), l, font=bd(38), fill=MUTE)
        d.text((1800, y), r, font=bd(38), fill=MUTE, anchor='ra')
        d.text((W / 2, y), self.s.get('note', ''), font=bd(38), fill=MUTE, anchor='ma')

    def draw(self, t):
        im = self.base.copy()
        d = ImageDraw.Draw(im)
        for i, (st, b) in enumerate(self.bars):
            q = ease((t - st + .1) / .8)
            if q <= 0:
                continue
            y, c = 395 + i * 260, COLORS[b['color']]
            x0, x1 = 120 + 1680 * b['from'], 120 + 1680 * b['to']
            d.rectangle([x0, y, x0 + (x1 - x0) * q, y + 110], fill=c)
            if q > .85:
                d.text(((x0 + x1) / 2, y + 55), b['text'], font=bd(52), fill=on(c), anchor='mm')
            if self.adds[i]:
                a, q = b['add'], ease((t - self.adds[i] + .1) / .6)
                if q > 0:
                    x2 = 120 + 1680 * a['to']
                    d.rectangle([x1 + 8, y, x1 + 8 + (x2 - x1 - 8) * q, y + 110], fill=COLORS[a['color']])
                    if q > .85:
                        d.text(((x1 + 8 + x2) / 2, y + 55), a['text'], font=bd(52), fill=on(COLORS[a['color']]), anchor='mm')
        return im


class Bill(Scene):
    """A guest's bill in blocks. Pass-through blocks fade to outlines at `drop`, leaving what counts."""
    def __init__(self, s, t0, clock, path):
        super().__init__(s, t0, clock, path)
        self.parts = [(clock.at(p['cue']) if p.get('cue') else t0 + .3, p) for p in s['parts']]
        self.drop, self.keep = clock.at(s['drop']), clock.at(s['keep'])
        self.then = clock.at(s['then']['cue']) if s.get('then') else None
        self.cap_y = 1000

    def load(self, *_):
        self.base = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        d.text((120, 70), self.s['title'], font=fit(self.s['title'], 150, W - 240), fill=INK)
        d.text((120, 860), self.s.get('note', ''), font=bd(36), fill=MUTE)

    def draw(self, t):
        im = self.base.copy()
        d = ImageDraw.Draw(im)
        gone, x, mix = ease((t - self.drop) / .6), 120, lambda a, b, q: tuple(round(m + (n - m) * q) for m, n in zip(a, b))
        for st, p in self.parts:
            w, q = round(1680 * p['share']), ease((t - st + .1) / .5)
            c, out = COLORS['orange'] if p.get('counts') else COLORS['blue'], 0 if p.get('counts') else gone
            if q > 0:
                box = [x, 330, x + max(1, round((w - 14) * q)), 600]
                d.rectangle(box, fill=mix(c, WHITE, out), outline=mix(c, MUTE, out), width=4)
                if q > .85:
                    f = fit(p['text'], 84, w - 60)
                    d.text((x + (w - 14) / 2, 465), p['text'], font=f, fill=mix(on(c), MUTE, out), anchor='mm')
                    if out > 0:
                        d.text((x + (w - 14) / 2, 545), 'In and right back out' if w > 500 else 'In and out', font=bd(32), fill=mix(WHITE, MUTE, out), anchor='mm')
            x += w
        q = ease((t - self.keep) / .4)
        if q > 0:
            w = round((1680 * self.parts[0][1]['share'] - 14) * q)
            d.rectangle([120, 630, 120 + w, 642], fill=INK)
            if q > .8:
                d.text((120, 665), self.s['answer'], font=fit(self.s['answer'], 130, 1680), fill=INK)
        if self.then and t > self.then:
            d.text((1800, 735), self.s['then']['text'], font=bd(52), fill=mix(WHITE, MUTE, ease((t - self.then) / .4)), anchor='rm')
        return im


class Cards(Scene):
    """Two photo cards, each with a line and the side it points to."""
    def __init__(self, s, t0, clock, path):
        super().__init__(s, t0, clock, path)
        self.tags_at = clock.at(s['tags_cue']) if s.get('tags_cue') else None     # side tags can come in before the text
        for i, e in enumerate(self.photos):       # photos show right away; text and side wait for `show`
            e[0] = t0 + .15 + .25 * i
            e[1] = {**e[1], 'at': clock.at(e[1]['show']) if e[1].get('show') else e[0]}

    def load(self, *_):
        super().load(860, 480)
        self.base = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        d.text((W / 2, 112), self.s['title'], font=fit(self.s['title'], 140, W - 200), fill=INK, anchor='mm')
        self.cap_y = 1025
        self.cards = []
        for e in self.photos:
            c = Image.new('RGB', (860, 760), WHITE)
            ImageDraw.Draw(c).text((0, 488), e[1]['text'], font=fit(e[1]['text'], 84, 850), fill=INK)
            c.paste(tag_img(e[1]['tag'], COLORS[e[1]['color']], 54), (0, 592))
            self.cards.append(c)

    def draw(self, t):
        im = self.base.copy()
        for i, (e, c) in enumerate(zip(self.photos, self.cards)):
            q = ease((t - e[0] + .1) / .4)
            if q <= 0:
                continue
            k = Image.new('RGB', c.size, WHITE)
            r = ease((t - e[1]['at'] + .1) / .3)
            if r > 0:
                k.paste(Image.blend(k, c, r))
            if self.tags_at and r < 1:
                g = ease((t - self.tags_at + .1) / .3)
                if g > 0:
                    b = (0, 592, 860, 760)
                    k.paste(Image.blend(Image.new('RGB', (860, 168), WHITE), c.crop(b), g), b[:2])
            k.paste(e[3].frame(min(1, max(0, (t - e[0]) / (self.t1 + TR - e[0])))), (0, 0))
            y = 205 + round(60 * (1 - q))
            box = (80 + i * 900, y)
            k = k.crop((0, 0, 860, 690))
            if q < 1:
                k = Image.blend(im.crop((*box, box[0] + 860, y + 690)), k, q)
            im.paste(k, box)
        return im


class End(Scene):
    """Contact card. WV REC 174CSR1 §17: company, broker name + "Broker", office address, phone."""
    captions = False

    def load(self, *_):
        c = {**vb.CONTACT, **(self.s.get('contact') or {})}
        im = Image.new('RGB', (W, H), WHITE)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 760, H], fill=INK)
        hs = vb.ROOT / 'assets' / 'headshot.png'
        lg = vb.logo_img()
        if lg:
            lw = 560
            lg = lg.resize((lw, round(lw * lg.height / lg.width)), Image.LANCZOS)
            im.paste(lg, ((760 - lw) // 2, 130), lg)
        if hs.exists():
            h = Image.open(hs).convert('RGBA').resize((440, 440), Image.LANCZOS)
            d.ellipse([150, 480, 610, 940], fill=COLORS['orange'])
            im.paste(h, (160, 490), h)
        x, parts = 850, c['address'].split(', ')
        d.text((x, 120), self.s.get('title', 'Have a Snowshoe question?'), font=fit(self.s.get('title', 'Have a Snowshoe question?'), 120, 980), fill=INK)
        d.rectangle([x, 285, x + 120, 295], fill=COLORS['orange'])
        y = 345
        for t, f, h in [(c['name'], hd(84), 96), (c['company'], hd(64), 100), (', '.join(parts[:-2]), bd(42), 58),
                        (', '.join(parts[-2:]), bd(42), 82), (f"Office: {c['phone']}", hd(84), 108),
                        (c['email'], bd(42), 58), (c['website'], bd(42), 58)]:
            d.text((x, y), t, font=f, fill=INK)
            y += h
        self.base = im

    def draw(self, t):
        return self.base.copy()


KINDS = {'split': Split, 'list': ListScene, 'photo': PhotoScene, 'bars': Bars, 'bill': Bill, 'cards': Cards, 'end': End}


def phrases(words):
    """Calm caption lines: short phrases, broken at punctuation."""
    sents, cur, out = [], [], []
    for w in words:
        cur.append(w)
        if re.search(r'[.?!:]$', w['text']):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    size = lambda c: len(' '.join(x['text'] for x in c))
    for c in sents:                      # split each sentence into even pieces, so no word is stranded
        while c:
            n = -(-size(c) // 38)
            if n <= 1:
                out.append(c)
                break
            goal = size(c) / n
            k = min(range(1, len(c)), key=lambda k: abs(size(c[:k]) - goal) - (6 if c[k - 1]['text'][-1] in ',;' else 0))
            out.append(c[:k])
            c = c[k:]
    res = []
    for i, c in enumerate(out):
        en = c[-1]['end'] + .25
        if i + 1 < len(out):
            en = min(en, out[i + 1][0]['start'])
        res.append((c[0]['start'] + LEAD, en + LEAD, ' '.join(x['text'] for x in c).replace("'", '\u2019')))
    return res


def caption_img(text, _c={}):
    if text not in _c:
        f = bd(42)
        im = Image.new('RGBA', (int(f.getlength(text)) + 56, 72), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, im.width - 1, 71], 12, fill=INK + (255,))
        d.text((im.width / 2, 36), text, font=f, fill=WHITE, anchor='mm')
        _c[text] = im
    return _c[text]


def thumbnail(cfg, work, out):
    """1280x720: two photos side by side, a tag on each, one short question underneath."""
    t = cfg['youtube']['thumbnail']
    vb.fetch_photos(cfg['imagekit_folder'], [p['file'] for p in t['photos']], work / 'photos')
    im = Image.new('RGB', (1280, 720), WHITE)
    for i, p in enumerate(t['photos']):
        ph = Photo(work / 'photos' / pathlib.Path(p['file']).name, 636, 490, p.get('x', .5), p.get('y', .5), tight=p.get('tight', 1.0))
        im.paste(ph.frame(0), (i * 644, 0))
        g = tag_img(p['tag'], COLORS[p['color']], 76)
        im.paste(g, (i * 644 + 28, 490 - g.height - 24))
    ImageDraw.Draw(im).text((640, 603), t['text'], font=fit(t['text'], 200, 1220), fill=INK, anchor='mm')
    im.save(out, quality=92)


def photo_names(cfg):
    return [p if isinstance(p, str) else p['file'] for s in cfg['scenes'] for p in s.get('photos', [])]


def build(slug, cfg, upload, stills=None):
    work = vb.ROOT / 'work' / slug
    work.mkdir(parents=True, exist_ok=True)
    text = '\n\n'.join(vb.norm(s['text']) for s in cfg['sections'])
    audio = work / 'voice.mp3'
    vb.get_audio(cfg, text, audio)
    words = vb.get_alignment(text, audio, work / 'alignment.json')
    adur = vb.probe_dur(audio)
    names = photo_names(cfg)
    for n in sorted({n for n in names if names.count(n) > 1}):
        print('WARNING photo used twice:', n, flush=True)
    vb.fetch_photos(cfg['imagekit_folder'], sorted(set(names)), work / 'photos')
    path = lambda n: work / 'photos' / pathlib.Path(n).name

    clock, scenes = Clock(words), []
    for i, s in enumerate(cfg['scenes']):
        t0 = clock.at(s['cue']) - .2 if i else 0.0
        scenes.append(KINDS[s['type']](s, t0, clock, path))
    total = LEAD + adur + TAIL
    for a, b in zip(scenes, scenes[1:] + [None]):
        a.t1 = b.t0 if b else total
        ts = [e[0] for e in a.photos] if a.s['type'] in ('list', 'photo') else []
        for p, q in zip(ts, ts[1:] + [a.t1]):
            if ts and q - p > 6.5:
                print(f'WARNING long hold: {q - p:.1f}s at {p:.1f}s', flush=True)
    for s in scenes:
        print(f"SCENE {s.t0:6.1f}-{s.t1:6.1f} {s.s['type']}: {s.s.get('title', '').strip()!r}", flush=True)
    caps = phrases(words)

    def frame(t):
        i = max(k for k, s in enumerate(scenes) if t >= s.t0)
        s = scenes[i]
        for j, o in enumerate(scenes):            # keep only what is on screen in memory
            want = j == i or (j == i - 1 and t < s.t0 + TR)
            if want and not getattr(o, 'ready', False):
                o.load()
                o.ready = True
            elif not want and getattr(o, 'ready', False):
                o.unload()
                o.ready = False
        im = s.draw(t)
        q = ease((t - s.t0) / TR)
        if i and q < 1:
            x = round(W * (1 - q))
            c = Image.new('RGB', (W, H), INK)
            c.paste(scenes[i - 1].draw(t), (x - W, 0))
            c.paste(im, (x, 0))
            im = c
        if getattr(s, 'captions', True):
            for a, b, txt in caps:
                if a <= t < b:
                    g = caption_img(txt)
                    im.paste(g, (round(s.cap_x - g.width / 2), s.cap_y - 36), g)
                    break
        return im

    if stills is not None:
        for t in stills:
            frame(t).save(work / f'still-{t:05.1f}.jpg', quality=90)
        return scenes, total

    out = vb.ROOT / 'out' / f'{slug}.mp4'
    out.parent.mkdir(exist_ok=True)
    music = vb.pick_music(cfg, slug)
    d = int(LEAD * 1000)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', FPS, '-i', '-', '-i', audio]
    fc = f'[1:a]adelay={d}|{d},apad[v]'
    if music:
        cmd += ['-stream_loop', '-1', '-i', music]
        end = LEAD + adur
        fc += (f";[2:a]volume='if(lt(t,{end:.2f}),0.07,0.07+0.18*min(1,(t-{end:.2f})/0.8))':eval=frame,"
               f'afade=t=out:st={total - 2:.2f}:d=2[m];[v][m]amix=inputs=2:duration=first:normalize=0[mx]')
    else:
        fc += ';[v]anull[mx]'
    fc += f';[mx]atrim=0:{total:.3f}[a]'
    cmd += ['-filter_complex', fc, '-map', '0:v', '-map', '[a]', '-t', f'{total:.3f}', '-c:v', 'libx264', '-preset', 'medium',
            '-crf', '19', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out]
    p = subprocess.Popen([str(c) for c in cmd], stdin=subprocess.PIPE)
    for n in range(round(total * FPS)):
        p.stdin.write(frame(n / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit('ffmpeg failed')
    print(f'DONE {out} ({vb.probe_dur(out):.1f}s)', flush=True)
    sheet = vb.ROOT / 'out' / f'{slug}-sheet.jpg'      # one frame every 3 s, for a quick visual check
    vb.run(['ffmpeg', '-y', '-v', 'error', '-i', out, '-vf', 'fps=1/3,scale=480:-1,tile=6x6:padding=6', '-frames:v', 1, '-q:v', 3, sheet])
    if upload:
        print('SHEET', vb.ik_upload(sheet, '/Videos/drafts'), flush=True)
        print('DRAFT URL', vb.ik_upload(out, '/Videos/drafts'), flush=True)
