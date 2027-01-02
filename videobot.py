#!/usr/bin/env python3
"""Snowshoe Premier Realty video builder.

  venv/bin/python videobot.py build mountain-lodge [--upload]
  venv/bin/python videobot.py check
  venv/bin/python videobot.py yt-auth            (one time, run by hand)
  venv/bin/python videobot.py upload mountain-lodge
  See PLAYBOOK.md for the full "make the next video" process.
"""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, time
import requests, yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30
SHORT = False  # vertical 1080x1920 Shorts mode (format: short in the building YAML)
XF = 0.6      # crossfade seconds
LEAD = 0.6    # silence before voice starts
OUTRO = 6.0   # end card seconds
EL = 'https://api.elevenlabs.io/v1'
IK = 'https://api.imagekit.io/v1'


def load_env():
    p = ROOT / '.env'
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def run(cmd):
    cmd = [str(c) for c in cmd]
    print('+', ' '.join(cmd)[:240], flush=True)
    subprocess.run(cmd, check=True)


def probe_dur(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


# ---------------- ElevenLabs ----------------
def elh():
    return {'xi-api-key': os.environ['ELEVENLABS_API_KEY']}


def voice_id(name):
    r = requests.get(f'{EL}/voices', headers=elh(), timeout=60)
    r.raise_for_status()
    for v in r.json()['voices']:
        if v['name'].strip().lower() == name.strip().lower():
            return v['voice_id']
    sys.exit(f'ElevenLabs voice {name!r} not found')


def pick_model(want):
    if want:
        return want
    r = requests.get(f'{EL}/models', headers=elh(), timeout=60)
    r.raise_for_status()
    ids = [m['model_id'] for m in r.json() if m.get('can_do_text_to_speech', True)]
    for pref in ('v4', 'v3', 'multilingual_v2'):
        for i in ids:
            if pref in i:
                return i
    return ids[0]


def get_audio(cfg, text, out):
    if out.exists():
        return
    vid = voice_id(cfg.get('voice', 'Chris 1'))
    hid = cfg.get('history_item_id')
    if hid:
        r = requests.get(f'{EL}/history/{hid}/audio', headers=elh(), timeout=300)
        r.raise_for_status()
        out.write_bytes(r.content)
        return
    model = pick_model(cfg.get('model_id'))
    print('Generating voice with model', model, flush=True)
    r = requests.post(f'{EL}/text-to-speech/{vid}', headers=elh(),
                      params={'output_format': 'mp3_44100_128'},
                      json={'text': text, 'model_id': model}, timeout=600)
    r.raise_for_status()
    out.write_bytes(r.content)


def get_alignment(text, audio, out):
    if out.exists():
        return json.loads(out.read_text())
    with open(audio, 'rb') as f:
        r = requests.post(f'{EL}/forced-alignment', headers=elh(),
                          files={'file': (audio.name, f, 'audio/mpeg')},
                          data={'text': text}, timeout=600)
    r.raise_for_status()
    words = [{'text': w['text'].strip(), 'start': w['start'], 'end': w['end']}
             for w in r.json()['words'] if w['text'].strip()]
    out.write_text(json.dumps(words, indent=1))
    return words


# ---------------- ImageKit ----------------
def ika():
    return (os.environ['IMAGEKIT_PRIVATE_KEY'], '')


def ik_list(folder):
    files, skip = [], 0
    while True:
        r = requests.get(f'{IK}/files', auth=ika(), timeout=60,
                         params={'path': folder, 'type': 'file', 'limit': 1000, 'skip': skip})
        r.raise_for_status()
        batch = r.json()
        files += batch
        if len(batch) < 1000:
            return files
        skip += 1000


# Photos Chris never wants in a video again
RETIRED = {
    'snowshoe-village-winter-walkway-to-slopes.jpg',   # bare pavement, patchy snow (2026-12-28)
    'snowshoe-winter-village-holiday-lights-evening.jpg',   # shows the power plant, not the Village (2026-12-28)
    'mountain-lodge-atrium-skating-rink.jpg',   # Mountain Lodge closed its Glice rink (2026-12-29)
}


def fetch_photos(folder, names, dest):
    """Download photos. A plain name comes from the building's folder; a name starting
    with / is a full ImageKit path, e.g. /Snowshoe/EDITED/snowshoe-village-winter-walkway-to-slopes.jpg"""
    bad = [n for n in names if n.rsplit('/', 1)[-1] in RETIRED]
    if bad:
        sys.exit(f'Retired photo (Chris does not want it used): {bad}. Pick another, see RETIRED in videobot.py')
    dest.mkdir(parents=True, exist_ok=True)
    groups = {}
    for n in names:
        d, b = n.rsplit('/', 1) if n.startswith('/') else (folder, n)
        if not (dest / b).exists():
            groups.setdefault(d, []).append(b)
    for d, need in groups.items():
        found = {f['name']: f for f in ik_list(d)}
        missing = [n for n in need if n not in found]
        if missing:
            sys.exit(f'Missing in ImageKit {d}: {missing}')
        for n in need:
            r = requests.get(found[n]['url'], timeout=300)
            r.raise_for_status()
            (dest / n).write_bytes(r.content)
            print('photo', n, flush=True)


def ik_upload(path, folder):
    with open(path, 'rb') as f:
        r = requests.post('https://upload.imagekit.io/api/v1/files/upload', auth=ika(), timeout=1800,
                          files={'file': (path.name, f)},
                          data={'fileName': path.name, 'folder': folder,
                                'useUniqueFileName': 'false', 'overwriteFile': 'true'})
    r.raise_for_status()
    url = r.json()['url']
    requests.post(f'{IK}/files/purge', auth=ika(), json={'url': url}, timeout=60)
    return f'{url}?tr=orig&v={int(path.stat().st_mtime)}'


# ---------------- graphics ----------------
def font(size, weight='Bold'):
    for p in (f'/usr/share/fonts/truetype/montserrat/Montserrat-{weight}.ttf',
              f'/usr/share/fonts/opentype/montserrat/Montserrat-{weight}.otf',
              '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def cover(img, w, h):
    img = img.convert('RGB')
    s = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    l, t = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((l, t, l + w, t + h))


def logo_img():
    p = ROOT / 'assets' / 'logo.png'
    return Image.open(p).convert('RGBA') if p.exists() else None


def shadow_text(d, xy, text, f, fill, anchor='la'):
    for dx, dy in ((3, 3), (2, 2)):
        d.text((xy[0] + dx, xy[1] + dy), text, font=f, fill=(0, 0, 0, 170), anchor=anchor)
    d.text(xy, text, font=f, fill=fill, anchor=anchor)


def make_title(cfg, out, logo=True):
    """Transparent lower-third shown over the opening shots."""
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    oy = 230 if SHORT else 0          # keep clear of the Shorts top bar
    band = Image.new('RGBA', (W, 260 + oy), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    for y in range(260 + oy):
        bd.line([(0, y), (W, y)], fill=(15, 22, 35, int(170 * (1 - y / (260 + oy)))))
    im.alpha_composite(band, (0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([90, 70 + oy, 98, 190 + oy], fill=(255, 151, 31, 255))
    shadow_text(d, (125, 62 + oy), cfg['title_card']['line1'], font(78), (255, 255, 255, 255))
    shadow_text(d, (128, 155 + oy), cfg['title_card']['line2'].upper(), font(34, 'SemiBold'), (255, 151, 31, 255))
    lg = logo_img() if (logo and not SHORT) else None
    if lg:
        lg = lg.resize((300, round(300 * lg.height / lg.width)), Image.LANCZOS)
        im.alpha_composite(lg, (W - 300 - 80, 60))
    im.save(out)


def make_endcard_mls(cfg, bg_path, out):
    """Unbranded end card for MLS: just the building name over the blurred photo."""
    bg = cover(Image.open(bg_path), W, H).filter(ImageFilter.GaussianBlur(6))
    im = Image.alpha_composite(bg.convert('RGBA'), Image.new('RGBA', (W, H), (12, 18, 30, 150)))
    d = ImageDraw.Draw(im)
    shadow_text(d, (W // 2, 430), cfg['name'], font(110), (255, 255, 255, 255), 'ma')
    d.rectangle([W // 2 - 70, 580, W // 2 + 70, 588], fill=ORANGE)
    shadow_text(d, (W // 2, 620), 'SNOWSHOE, WEST VIRGINIA', font(44, 'SemiBold'), (255, 255, 255, 235), 'ma')
    im.convert('RGB').save(out, quality=95)


CONTACT = {
    'name': 'Chris Dunavent, Broker',
    'company': 'Snowshoe Premier Realty',
    'address': '51 Leatherbark Lane, Suite 207A, Snowshoe, WV 26209',
    'phone': '301-501-7231',
    'email': 'chris@snowshoerealtor.com',
    'website': 'snowshoemtnhomes.com',
}


def make_endcard(cfg, bg_path, out):
    bg = cover(Image.open(bg_path), W, H).filter(ImageFilter.GaussianBlur(6))
    im = bg.convert('RGBA')
    im.alpha_composite(Image.new('RGBA', (W, H), (15, 22, 35, 150)))
    d = ImageDraw.Draw(im)
    lg = logo_img()
    y = 330 if SHORT else 90
    if lg:
        lg = lg.resize((520, round(520 * lg.height / lg.width)), Image.LANCZOS)
        im.alpha_composite(lg, ((W - lg.width) // 2, y))
        y += lg.height + 40
    # WV REC advertising rule (174CSR1 §17): company name, broker name + "Broker",
    # licensed office physical address, and phone number on every ad.
    c = {**CONTACT, **(cfg.get('contact') or {})}
    hs_path = ROOT / 'assets' / 'headshot.png'
    parts = c['address'].split(', ')
    street, town = ', '.join(parts[:-2]), ', '.join(parts[-2:])  # two lines
    lines = [(c['name'], font(64), 88), (c['company'], font(48), 105)] + \
            [(t, font(42, 'SemiBold'), 62) for t in
             (street, town, f"Office: {c['phone']}", c['email'], c['website'])]
    block_h = sum(h for _, _, h in lines)
    if SHORT:
        # Vertical: headshot centered above a centered contact block
        y += 60
        if hs_path.exists():
            hs_d = 340
            x0 = (W - hs_d) // 2
            d.ellipse([x0 - 8, y - 8, x0 + hs_d + 8, y + hs_d + 8], fill=ORANGE)
            im.alpha_composite(Image.open(hs_path).convert('RGBA').resize((hs_d, hs_d), Image.LANCZOS), (x0, y))
            y += hs_d + 70
        tx, anchor = W // 2, 'ma'
    elif hs_path.exists():
        # Headshot on the left, contact block left-aligned beside it
        hs_d = 340
        text_w = max(d.textlength(t, font=f) for t, f, _ in lines)
        x0 = int((W - (hs_d + 60 + text_w)) // 2)
        hy = y + (block_h - hs_d) // 2
        d.ellipse([x0 - 8, hy - 8, x0 + hs_d + 8, hy + hs_d + 8], fill=ORANGE)
        im.alpha_composite(Image.open(hs_path).convert('RGBA').resize((hs_d, hs_d), Image.LANCZOS), (x0, hy))
        tx, anchor = x0 + hs_d + 60, 'la'
    else:
        tx, anchor = W // 2, 'ma'
    for i, (t, f, h) in enumerate(lines):
        shadow_text(d, (tx, y), t, f, (255, 255, 255, 255), anchor)
        if i == 1:
            bx = tx if anchor == 'la' else W // 2 - 60
            d.rectangle([bx, y + 72, bx + 120, y + 78], fill=ORANGE)
        y += h
    shadow_text(d, (W // 2, y + 22), c.get('cta', 'Subscribe for more Snowshoe building tours').upper(),
                font(32, 'SemiBold'), ORANGE, 'ma')
    im.convert('RGB').save(out, quality=95)


ORANGE = (255, 151, 31, 255)
NAVY = (20, 28, 44, 230)


def make_pill(text, out, size=54):
    """Orange-edged label used for slide-in callouts."""
    f = font(size, 'ExtraBold')
    tw = f.getbbox(text)[2]
    w, h = tw + 80, size + 46
    im = Image.new('RGBA', (w + 20, h + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([10, 14, w + 10, h + 14], radius=14, fill=(0, 0, 0, 90))
    d.rounded_rectangle([0, 0, w, h], radius=14, fill=NAVY)
    d.rounded_rectangle([0, 0, 14, h], radius=7, fill=ORANGE)
    d.text((48, h // 2), text, font=f, fill=(255, 255, 255, 255), anchor='lm')
    im.save(out)


def make_hook_text(text, out):
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    g = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    for y in range(H):
        a = int(120 * (1 - abs(y - H / 2) / (H / 2)))
        gd.line([(0, y), (W, y)], fill=(10, 15, 25, a))
    im.alpha_composite(g)
    d = ImageDraw.Draw(im)
    lines = text.upper().split('\n')
    sz = 120
    while sz > 60 and max(font(sz, 'ExtraBold').getbbox(ln)[2] for ln in lines) > W - 120:
        sz -= 6
    f = font(sz, 'ExtraBold')
    y0 = H // 2 - (len(lines) - 1) * sz * 0.58
    for i, ln in enumerate(lines):
        shadow_text(d, (W // 2, y0 + i * sz * 1.16), ln, f, (255, 255, 255, 255) if i == 0 else ORANGE, 'mm')
    im.save(out)


# ---------------- captions ----------------
def ass_time(t):
    t = max(0, t)
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f'{h}:{m:02d}:{t % 60:05.2f}'


def make_ass(words, offset, out):
    """Bold word-by-word captions: the word being spoken lights up orange."""
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        txt = ' '.join(x['text'] for x in cur)
        if len(cur) >= 4 or len(txt) >= 24 or re.search(r'[.,?!;:]$', w['text']):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    lines = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {W}', f'PlayResY: {H}', '',
             '[V4+ Styles]',
             'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, '
             'Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, '
             'Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
             'Style: Cap,Montserrat ExtraBold,{},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,'
             '-1,0,0,0,100,100,1,0,1,5,3,2,{},{},{},1'.format(*((70, 70, 70, 560) if SHORT else (76, 120, 120, 95))), '',
             '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    clean = lambda s: s.replace('{', '(').replace('}', ')').upper()
    for i, c in enumerate(chunks):
        cend = c[-1]['end'] + offset
        if i + 1 < len(chunks):
            cend = min(max(cend, c[0]['start'] + offset + 0.6), chunks[i + 1][0]['start'] + offset)
        for j, w in enumerate(c):
            st = w['start'] + offset
            en = c[j + 1]['start'] + offset if j + 1 < len(c) else cend
            parts = [('{\\c&H1F97FF&}' + clean(x['text']) + '{\\c&HFFFFFF&}') if k == j else clean(x['text'])
                     for k, x in enumerate(c)]
            pop = '{\\fscx104\\fscy104\\t(0,90,\\fscx100\\fscy100)}' if j == 0 else ''
            lines.append(f'Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{pop}{" ".join(parts)}')
    out.write_text('\n'.join(lines) + '\n')


# ---------------- timeline ----------------
def section_times(paras, words, audio_dur):
    counts = [len(p.split()) for p in paras]
    total = sum(counts)
    starts, idx = [], 0
    for c in counts:
        j = min(round(idx * len(words) / total), len(words) - 1) if len(words) != total else idx
        starts.append(0.0 if not starts else words[j]['start'])
        idx += c
    ends = starts[1:] + [audio_dur]
    return list(zip(starts, ends))


def toks(s):
    return re.findall(r"[a-z0-9']+", s.lower().replace('’', "'"))


def section_word_ranges(paras, words):
    counts = [len(p.split()) for p in paras]
    total, idx, out = sum(counts), 0, []
    for c in counts:
        a = round(idx * len(words) / total)
        idx += c
        out.append((a, round(idx * len(words) / total)))
    return out


def cue_time(cue, words, a, b):
    """Start time of the first occurrence of the cue phrase among words[a:b] (with a little slack)."""
    flat = [(t, i) for i in range(max(0, a - 3), min(len(words), b + 3)) for t in toks(words[i]['text'])]
    ct = toks(cue)
    for k in range(len(flat) - len(ct) + 1):
        if [t for t, _ in flat[k:k + len(ct)]] == ct:
            return words[flat[k][1]]['start']
    return None


def photo_starts(photos, st, en, words, rng, warn):
    """Each photo with a cue starts when its phrase is spoken; the rest fill the gaps evenly."""
    n = len(photos)
    t = [None] * n
    for i, p in enumerate(photos):
        if isinstance(p, dict) and p.get('cue'):
            c = cue_time(p['cue'], words, *rng)
            if c is None:
                warn.append(f"cue not found: {p['cue']!r}")
            elif i > 0:
                t[i] = c - 0.25
    t[0] = st
    known = [i for i in range(n) if t[i] is not None] + [n]
    tt = t + [en]
    for j in range(len(known) - 1):
        i0, i1 = known[j], known[j + 1]
        for i in range(i0 + 1, i1):
            tt[i] = tt[i0] + (tt[i1] - tt[i0]) * (i - i0) / (i1 - i0)
    mn = 1.0  # shortest time any photo stays on screen
    if (en - st) < mn * n:
        warn.append('section too short for its photos; spacing evenly')
        return [st + (en - st) * i / n for i in range(n)]
    for i in range(1, n):                 # push later photos forward if crowded
        tt[i] = max(tt[i], tt[i - 1] + mn)
    tt[n] = en
    for i in range(n - 1, 0, -1):         # pull back if we ran past the section end
        tt[i] = min(tt[i], tt[i + 1] - mn)
    return tt[:n]


def pname(p):
    return p['file'] if isinstance(p, dict) else p


MOVES = ['in', 'pan_r', 'out', 'pan_l']


def render_clip(img, dur, move, out, fx=None):
    frames = max(2, round(dur * FPS))
    src = out.with_suffix('.src.jpg')
    im0 = Image.open(img)
    if SHORT and im0.width > im0.height * W / H * 1.05:
        # Wide photo in a vertical frame: slow pan across the middle of it instead of a hard crop
        hh = round(H * 1.06)
        ww = round(im0.width * hh / im0.height)
        im0.convert('RGB').resize((ww, hh), Image.LANCZOS).save(src, quality=93)
        span = (ww - W) * 0.4            # use the middle 40% of the travel
        a0 = (ww - W) / 2 - span / 2
        if fx is not None:               # `x` on the photo (0-1): keep this part of it centered, small drift
            span = (ww - W) * 0.06
            a0 = min(max(fx * ww - W / 2 - span / 2, 0), ww - W - span)
        sgn = -1 if move in ('pan_l', 'out') else 1
        xs = f'{a0:.1f}+{span:.1f}*t/{dur:.3f}' if sgn > 0 else f'{a0 + span:.1f}-{span:.1f}*t/{dur:.3f}'
        run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', FPS, '-i', src, '-vf',
             f"crop={W}:{H}:x='{xs}':y={(hh - H) // 2},format=yuv420p",
             '-frames:v', frames, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', out])
        src.unlink()
        return
    cover(Image.open(img), W * 2, H * 2).save(src, quality=93)
    n = frames - 1
    z = {'hold': '1', 'in': f'1+0.10*on/{n}', 'out': f'1.10-0.10*on/{n}', 'pan_r': '1.10', 'pan_l': '1.10'}[move]
    x = {'pan_r': f'(iw-iw/zoom)*on/{n}', 'pan_l': f'(iw-iw/zoom)*(1-on/{n})'}.get(move, 'iw/2-(iw/zoom/2)')
    y = 'ih/2-(ih/zoom/2)'
    run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vf',
         f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p",
         '-frames:v', frames, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', out])
    src.unlink()


TRANSITIONS = ['smoothleft', 'fade', 'smoothup', 'zoomin', 'slideleft', 'fade', 'smoothright', 'circleopen']
TD = 0.45  # transition seconds


def make_whoosh(out):
    if not out.exists():
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'anoisesrc=d=0.7:c=pink:a=0.6', '-af',
             'highpass=f=300,lowpass=f=4000,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35,volume=0.5',
             '-ar', '44100', '-ac', '2', out])


def build(slug, upload, mls=False):
    """mls=True makes the unbranded MLS version: no logo, no contact end card, and the closing
    section(s) (marked `branded: true`, default the last one) are cut from the voice."""
    cfg = yaml.safe_load((ROOT / 'buildings' / f'{slug}.yaml').read_text())
    if cfg.get('format') == 'ask':      # "Ask a Snowshoe Broker" series: separate look, see ask.py
        import ask
        return ask.build(slug, cfg, upload)
    global W, H, SHORT
    SHORT = cfg.get('format') == 'short'
    W, H = (1080, 1920) if SHORT else (1920, 1080)
    work = ROOT / 'work' / slug
    work.mkdir(parents=True, exist_ok=True)
    sections = cfg['sections']
    paras = [norm(s['text']) for s in sections]
    text = '\n\n'.join(paras)

    audio = work / 'voice.mp3'
    get_audio(cfg, text, audio)
    words = get_alignment(text, audio, work / 'alignment.json')
    adur = probe_dur(audio)
    if mls:
        flagged = [i for i, x in enumerate(sections) if x.get('branded')]
        k = min(flagged) if flagged else len(sections) - 1
        cut = section_times(paras, words, adur)[k][0]
        short = work / 'voice-mls.mp3'
        run(['ffmpeg', '-y', '-v', 'error', '-i', audio, '-t', f'{cut + 0.25:.3f}',
             '-af', f'afade=t=out:st={cut - 0.05:.3f}:d=0.3', '-b:a', '192k', short])
        audio, sections, paras = short, sections[:k], paras[:k]
        words = [w for w in words if w['start'] < cut]
        adur = probe_dur(audio)
        print(f'MLS version: cut at {cut:.1f}s (dropped {len(cfg["sections"]) - k} branded section)', flush=True)

    hook = cfg.get('hook') or {}
    hook_shots = hook.get('shots', [])
    names = [pname(p) for s in sections for p in s['photos']] + [cfg['endcard_photo']]
    names += [h['photo'] for h in hook_shots]
    photos = work / 'photos'
    fetch_photos(cfg['imagekit_folder'], sorted(set(names)), photos)

    hook_len = sum(h.get('seconds', 1.0) for h in hook_shots)
    lead = hook_len + (0.5 if hook_shots else LEAD)

    # Photo timing: cued photos appear when their phrase is spoken; others share the gaps.
    spans = section_times(paras, words, adur)
    ranges = section_word_ranges(paras, words)
    starts, warn, labels = [], [], []
    for (st, en), rng, s in zip(spans, ranges, sections):
        for p, t in zip(s['photos'], photo_starts(s['photos'], st, en, words, rng, warn)):
            starts.append((pname(p), t + lead))
            if isinstance(p, dict) and p.get('label'):
                labels.append((p['label'], t + lead + 0.35, len(starts) - 1))
    starts[0] = (starts[0][0], hook_len)
    ends = [t for _, t in starts[1:]] + [lead + adur + 0.8]
    plan = [[p, e - t, 'kb'] for (p, t), e in zip(starts, ends)]
    for p, d, _ in plan:
        if d > 6.5:
            print(f'WARNING long hold: {p} stays {d:.1f}s; add a photo with a cue', flush=True)
    plan = [[h['photo'], h.get('seconds', 1.0), 'hook'] for h in hook_shots] + plan
    for w in warn:
        print('WARNING', w, flush=True)

    crops = {pname(p): p['crop'] for s in sections for p in s['photos'] if isinstance(p, dict) and 'crop' in p}
    focus = {pname(p): p['x'] for s in sections for p in s['photos'] if isinstance(p, dict) and 'x' in p}
    clips = []
    for i, (p, d, kind) in enumerate(plan):
        c = work / f'clip{i:02d}.mp4'
        move = 'in' if kind == 'hook' else MOVES[i % len(MOVES)]
        img = photos / pathlib.Path(p).name
        if p in crops:                   # `crop: [left, top, size]` (0-1): show only that part of the photo
            cl, ct, cs = crops[p]
            full = Image.open(img).convert('RGB')
            img = work / f'crop{i:02d}.jpg'
            move = 'hold'                # already tight: no zoom, so nothing gets cut off
            full.crop((round(cl * full.width), round(ct * full.height), round((cl + cs) * full.width),
                       round((ct + cs) * full.height))).save(img, quality=95)
        render_clip(img, d + TD, move, c, focus.get(p))
        clips.append((c, d, kind))
    endcard = work / 'endcard.jpg'
    (make_endcard_mls if mls else make_endcard)(cfg, photos / pathlib.Path(cfg['endcard_photo']).name, endcard)
    ec = work / 'clip_end.mp4'
    render_clip(endcard, OUTRO, 'in', ec)
    clips.append((ec, OUTRO, 'end'))

    title = work / 'title.png'
    make_title(cfg, title, logo=not mls)
    ass = work / 'captions.ass'
    make_ass(words, lead, ass)
    overlays = []  # (png, start, end, label y-position or False)
    t0 = 0.0
    for i, h in enumerate(hook_shots):
        png = work / f'hook{i}.png'
        make_hook_text(h['text'], png)
        overlays.append((png, t0 + 0.05, t0 + h.get('seconds', 1.0), False))
        t0 += h.get('seconds', 1.0)
    tin = lead + 0.2
    tout = tin + cfg['title_card'].get('seconds', 6)
    overlays.append((title, tin, tout, False))
    for k, (lab, t, pi) in enumerate(labels):
        png = work / f'label{k}.png'
        make_pill(lab.upper(), png)
        end = min(t + 2.8, ends[pi] + TD / 2)  # never linger onto the next photo
        ly = (500 if t < tout + 0.3 else 330) if SHORT else (270 if t < tout + 0.3 else 110)
        overlays.append((png, t, end, ly))  # sit below the title card

    total = sum(d for _, d, _ in clips)
    args = ['ffmpeg', '-y', '-v', 'error']
    for c, _, _ in clips:
        args += ['-i', c]
    n = len(clips)
    for png, _, _, _ in overlays:
        args += ['-loop', '1', '-t', f'{total:.3f}', '-i', png]
    ai = n + len(overlays)
    args += ['-i', audio]
    music = [pick_music(cfg, slug)]
    music = [m for m in music if m]
    whoosh = ROOT / 'assets' / 'whoosh.wav'
    make_whoosh(whoosh)
    args += ['-i', whoosh]
    if music:
        args += ['-stream_loop', '-1', '-i', music[0]]

    f, prev, off, cuts = [], '[0:v]', 0.0, []
    for k in range(1, n):
        off += clips[k - 1][1]
        hooky = clips[k - 1][2] == 'hook'
        tr = 'fadewhite' if hooky else ('fade' if clips[k][2] == 'end' else TRANSITIONS[k % len(TRANSITIONS)])
        dur = 0.15 if hooky else TD
        f.append(f'{prev}[{k}:v]xfade=transition={tr}:duration={dur}:offset={off - dur:.3f}[v{k}]')
        prev = f'[v{k}]'
        if tr != 'fade':
            cuts.append(off - dur)
    for j, (png, st, en, slide) in enumerate(overlays):
        idx = n + j
        f.append(f'[{idx}:v]format=rgba,fade=t=in:st={st:.3f}:d=0.25:alpha=1,'
                 f'fade=t=out:st={en - 0.3:.3f}:d=0.3:alpha=1[o{j}]')
        if slide:
            x = f"'if(lt(t,{st:.3f}),-w,if(lt(t,{st + 0.3:.3f}),-w+(w+90)*(t-{st:.3f})/0.3,90))'"
            f.append(f"{prev}[o{j}]overlay=x={x}:y={slide}:enable='between(t,{st:.3f},{en:.3f})'[w{j}]")
        else:
            f.append(f"{prev}[o{j}]overlay=0:0:enable='between(t,{st:.3f},{en:.3f})'[w{j}]")
        prev = f'[w{j}]'
    subs = str(ass).replace(':', r'\:')
    f.append(f"{prev}subtitles='{subs}',format=yuv420p[vout]")

    delay = int(lead * 1000)
    f.append(f'[{ai}:a]adelay={delay}|{delay},apad[voice]')
    mix = ['[voice]']
    if cuts:
        f.append(f'[{ai + 1}:a]asplit={len(cuts)}' + ''.join(f'[ws{i}]' for i in range(len(cuts))))
        for i, c in enumerate(cuts):
            d = max(0, int((c - 0.15) * 1000))
            f.append(f'[ws{i}]adelay={d}|{d},volume={1.0 if c < hook_len + 0.5 else 0.45}[wd{i}]')
            mix.append(f'[wd{i}]')
    if music:
        vol = f"'if(lt(t,{lead - 0.3:.2f}),0.30,0.07)'"
        f.append(f'[{ai + 2}:a]volume={vol}:eval=frame,afade=t=out:st={total - 3:.2f}:d=3[mus]')
        mix.append('[mus]')
    f.append(''.join(mix) + f'amix=inputs={len(mix)}:duration=first:normalize=0,atrim=0:{total:.3f}[aout]')

    out = ROOT / 'out' / (f'{slug}-mls.mp4' if mls else f'{slug}.mp4')
    out.parent.mkdir(exist_ok=True)
    args += ['-filter_complex', ';'.join(f), '-map', '[vout]', '-map', '[aout]', '-t', f'{total:.3f}',
             '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-r', FPS,
             '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out]
    run(args)
    print(f'DONE {out} ({probe_dur(out):.1f}s)', flush=True)
    if upload:
        if mls:
            print('MLS URL', ik_upload(out, '/Videos/mls').split('?')[0] + '?tr=orig', flush=True)
        else:
            print('DRAFT URL', ik_upload(out, '/Videos/drafts'), flush=True)
            if SHORT:   # one frame every 2 s, to check labels and photos without ImageKit's video quota
                sheet = ROOT / 'out' / f'{slug}-sheet.jpg'
                run(['ffmpeg', '-y', '-v', 'error', '-i', out, '-vf', 'fps=1/2,scale=300:-1,tile=8x4:padding=6', '-frames:v', 1, '-q:v', 3, sheet])
                print('SHEET', ik_upload(sheet, '/Videos/drafts'), flush=True)


def patch(slug, old, new):
    """Swap one sentence of the approved voiceover for new words in the same voice.
    Leave new empty to just cut the sentence. Update the building's YAML text to match."""
    cfg = yaml.safe_load((ROOT / 'buildings' / f'{slug}.yaml').read_text())
    work = ROOT / 'work' / slug
    audio = work / 'voice.mp3'
    words = json.loads((work / 'alignment.json').read_text())
    flat = [(t, i) for i, w in enumerate(words) for t in toks(w['text'])]
    ot = toks(old)
    hit = next((k for k in range(len(flat) - len(ot) + 1) if [t for t, _ in flat[k:k + len(ot)]] == ot), None)
    if hit is None:
        sys.exit(f'Could not find in voiceover: {old!r}')
    i0, i1 = flat[hit][1], flat[hit + len(ot) - 1][1]
    a = max(0, words[i0]['start'] - 0.03)
    b = words[i1 + 1]['start'] - 0.03 if i1 + 1 < len(words) else probe_dur(audio)
    shutil.copy(audio, work / f'voice-before-patch-{int(time.time())}.mp3')
    src = work / 'patch-src.mp3'
    shutil.copy(audio, src)
    ins = ['-i', src]
    if new.strip():
        vid = voice_id(cfg.get('voice', 'Chris 1'))
        r = requests.post(f'{EL}/text-to-speech/{vid}', headers=elh(),
                          params={'output_format': 'mp3_44100_128'},
                          json={'text': new, 'model_id': pick_model(cfg.get('model_id'))}, timeout=600)
        r.raise_for_status()
        (work / 'patch-new.mp3').write_bytes(r.content)
        ins += ['-i', work / 'patch-new.mp3']
        fc = (f'[0:a]atrim=0:{a:.3f},asetpts=PTS-STARTPTS[h];'
              f'[1:a]aresample=44100,apad=pad_dur=0.35[m];'
              f'[0:a]atrim=start={b:.3f},asetpts=PTS-STARTPTS[t];[h][m][t]concat=n=3:v=0:a=1[o]')
    else:
        fc = (f'[0:a]atrim=0:{a:.3f},asetpts=PTS-STARTPTS[h];'
              f'[0:a]atrim=start={b:.3f},asetpts=PTS-STARTPTS[t];[h][t]concat=n=2:v=0:a=1[o]')
    run(['ffmpeg', '-y', '-v', 'error'] + ins + ['-filter_complex', fc, '-map', '[o]', '-b:a', '192k', audio])
    (work / 'alignment.json').unlink()
    print(f'PATCHED {a:.2f}-{b:.2f}s; now {probe_dur(audio):.1f}s. Rebuild to see it.', flush=True)


# ---------------- search: captions, chapters, description ----------------
def timeline(slug):
    """Where each section and word lands in the finished video (no rendering)."""
    cfg = yaml.safe_load((ROOT / 'buildings' / f'{slug}.yaml').read_text())
    work = ROOT / 'work' / slug
    paras = [norm(x['text']) for x in cfg['sections']]
    audio = work / 'voice.mp3'
    words = get_alignment('\n\n'.join(paras), audio, work / 'alignment.json')
    adur = probe_dur(audio)
    shots = (cfg.get('hook') or {}).get('shots', [])
    lead = sum(h.get('seconds', 1.0) for h in shots) + (0.5 if shots or cfg.get('format') == 'ask' else LEAD)
    spans = [(a + lead, b + lead) for a, b in section_times(paras, words, adur)]
    return cfg, words, lead, spans


def srt_time(t):
    ms = int(round(t * 1000))
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'


def make_srt(words, offset):
    """Plain sentence-case captions (what search engines read), max ~42 chars a line."""
    cues, cur = [], []
    for w in words:
        cur.append(w)
        txt = ' '.join(x['text'] for x in cur)
        if len(txt) >= 38 or re.search(r'[.?!]$', w['text']):
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    out = []
    for i, c in enumerate(cues):
        st = c[0]['start'] + offset
        en = c[-1]['end'] + offset
        if i + 1 < len(cues):
            en = min(max(en, st + 1.0), cues[i + 1][0]['start'] + offset)
        out.append(f"{i + 1}\n{srt_time(st)} --> {srt_time(en)}\n{' '.join(x['text'] for x in c)}\n")
    return '\n'.join(out)


def chapters(cfg, spans):
    """YouTube chapters: first at 0:00, each at least 10 s, at least 3 total."""
    marks = []
    for i, (sec, (st, en)) in enumerate(zip(cfg['sections'], spans)):
        title = sec.get('chapter')
        if not title:
            continue
        t = 0 if not marks else int(st)
        if marks and t - marks[-1][0] < 10:
            continue
        marks.append((t, title))
    return marks if len(marks) >= 3 else []


def fmt_ts(t):
    return f'{t // 60}:{t % 60:02}'


# ---------------- YouTube ----------------
GOOG_TOKEN = 'https://oauth2.googleapis.com/token'
YT = 'https://www.googleapis.com/youtube/v3'
YT_TOKEN_FILE = ROOT / 'youtube-token.json'
PLAYLIST = 'Snowshoe Condo & Community Tours'


def yt_auth():
    """One-time: approve this server for the YouTube channel (device code flow)."""
    cid = os.environ['YT_CLIENT_ID']
    r = requests.post('https://oauth2.googleapis.com/device/code', timeout=60,
                      data={'client_id': cid, 'scope': 'https://www.googleapis.com/auth/youtube'})
    r.raise_for_status()
    dc = r.json()
    print(f"\n  1. Open {dc['verification_url']}\n  2. Enter code:  {dc['user_code']}\n"
          f"  3. Pick the Snowshoe Premier Realty channel and allow.\n\n  Waiting...", flush=True)
    while True:
        time.sleep(dc.get('interval', 5))
        t = requests.post(GOOG_TOKEN, timeout=60, data={
            'client_id': cid, 'client_secret': os.environ['YT_CLIENT_SECRET'],
            'device_code': dc['device_code'],
            'grant_type': 'urn:ietf:params:oauth:grant-type:device_code'}).json()
        if 'refresh_token' in t:
            YT_TOKEN_FILE.write_text(json.dumps({'refresh_token': t['refresh_token']}))
            YT_TOKEN_FILE.chmod(0o600)
            ch = requests.get(f'{YT}/channels', params={'part': 'snippet', 'mine': 'true'},
                              headers={'Authorization': f"Bearer {t['access_token']}"}, timeout=60).json()
            names = [i['snippet']['title'] for i in ch.get('items', [])]
            print('YOUTUBE CONNECTED:', ', '.join(names) or '(no channel found)')
            return
        if t.get('error') not in ('authorization_pending', 'slow_down'):
            sys.exit(f"YouTube auth failed: {t}")


def yt_auth_desktop():
    """One-time sign-in with a 'Desktop app' OAuth client. Grants caption access too
    (the TV/device sign-in can't). Put that client's ID/secret in YT_CLIENT_ID/YT_CLIENT_SECRET."""
    import base64, hashlib, secrets, urllib.parse
    cid = os.environ['YT_CLIENT_ID']
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    redirect = 'http://localhost:8765/'
    url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urllib.parse.urlencode({
        'client_id': cid, 'redirect_uri': redirect, 'response_type': 'code',
        'scope': 'https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.force-ssl',
        'access_type': 'offline', 'prompt': 'consent',
        'code_challenge': challenge, 'code_challenge_method': 'S256'})
    print(f"\n  1. Open this link in your browser:\n\n{url}\n\n"
          "  2. Pick the Snowshoe Premier Realty channel and allow.\n"
          "  3. Your browser will then show an error page (that's expected).\n"
          "     Copy the whole address from the address bar and paste it here.\n", flush=True)
    back = input('  Paste the address: ').strip()
    code = urllib.parse.parse_qs(urllib.parse.urlparse(back).query).get('code', [back])[0]
    t = requests.post(GOOG_TOKEN, timeout=60, data={
        'client_id': cid, 'client_secret': os.environ['YT_CLIENT_SECRET'], 'code': code,
        'code_verifier': verifier, 'grant_type': 'authorization_code', 'redirect_uri': redirect}).json()
    if 'refresh_token' not in t:
        sys.exit(f'YouTube auth failed: {t}')
    YT_TOKEN_FILE.write_text(json.dumps({'refresh_token': t['refresh_token']}))
    YT_TOKEN_FILE.chmod(0o600)
    ch = requests.get(f'{YT}/channels', params={'part': 'snippet', 'mine': 'true'},
                      headers={'Authorization': f"Bearer {t['access_token']}"}, timeout=60).json()
    print('YOUTUBE CONNECTED (with captions):', ', '.join(i['snippet']['title'] for i in ch.get('items', [])))


def yth():
    tok = json.loads(YT_TOKEN_FILE.read_text())
    r = requests.post(GOOG_TOKEN, timeout=60, data={
        'client_id': os.environ['YT_CLIENT_ID'], 'client_secret': os.environ['YT_CLIENT_SECRET'],
        'refresh_token': tok['refresh_token'], 'grant_type': 'refresh_token'})
    r.raise_for_status()
    return {'Authorization': f"Bearer {r.json()['access_token']}"}


def yt_description(cfg, spans=None):
    y = cfg.get('youtube') or {}
    c = {**CONTACT, **(cfg.get('contact') or {})}
    parts = []
    if y.get('link_lines'):     # topic videos: several links instead of one building page
        parts.append('\n'.join(y['link_lines']))
    elif y.get('community_url'):  # first line: the video ends with "check the link below"
        parts.append(f"See what's for sale at {cfg['name']}: {y['community_url']}")
    parts.append(y.get('description', '').strip())
    ch = chapters(cfg, spans) if spans else []
    if ch:
        parts.append('Chapters:\n' + '\n'.join(f'{fmt_ts(t)} {title}' for t, title in ch))
    if y.get('faq'):
        parts.append(f"{cfg['name']} FAQ\n\n" + '\n\n'.join(f"Q: {q['q']}\nA: {q['a']}" for q in y['faq']))
    parts.append('\n'.join([c['name'], c['company'], c['address'], f"Office: {c['phone']}",
                            c['email'], f"https://www.{c['website']}"]))
    if y.get('hashtags'):
        parts.append(' '.join('#' + h.lstrip('#') for h in y['hashtags']))
    return '\n\n'.join(p for p in parts if p)


def make_thumbnail(cfg, work, out):
    y = cfg.get('youtube') or {}
    if cfg.get('format') == 'ask':
        import ask
        return ask.thumbnail(cfg, work, out)
    want = y.get('thumbnail_photo') or cfg['endcard_photo']
    fetch_photos(cfg['imagekit_folder'], [want], work / 'photos')  # may not be in the video itself
    photo = work / 'photos' / pathlib.Path(want).name
    im = cover(Image.open(photo), 1280, 720).convert('RGBA')
    shade = Image.new('RGBA', (1280, 720), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for x in range(1280):
        sd.line([(x, 0), (x, 720)], fill=(15, 22, 35, int(200 * max(0, 1 - x / 900))))
    im.alpha_composite(shade)
    d = ImageDraw.Draw(im)
    lines = (y.get('thumbnail_text') or cfg['name']).upper().split('\n')
    yy = 360 - len(lines) * 62
    d.rectangle([60, yy + 10, 72, yy + len(lines) * 124 - 20], fill=ORANGE)
    for ln in lines:
        shadow_text(d, (100, yy), ln, font(110, 'ExtraBold'), (255, 255, 255, 255))
        yy += 124
    shadow_text(d, (104, yy + 10), (y.get('thumbnail_sub') or 'Snowshoe, WV').upper(),
                font(44, 'ExtraBold'), ORANGE)
    lg = logo_img()
    if lg:
        lg = lg.resize((230, round(230 * lg.height / lg.width)), Image.LANCZOS)
        im.alpha_composite(lg, (1280 - 230 - 40, 720 - lg.height - 36))
    im.convert('RGB').save(out, quality=92)


def yt_playlist(h, name=PLAYLIST, about='Building-by-building video tours of Snowshoe, WV condos and communities.'):
    r = requests.get(f'{YT}/playlists', headers=h, timeout=60,
                     params={'part': 'snippet', 'mine': 'true', 'maxResults': 50}).json()
    for p in r.get('items', []):
        if p['snippet']['title'] == name:
            return p['id']
    r = requests.post(f'{YT}/playlists', headers=h, timeout=60, params={'part': 'snippet,status'},
                      json={'snippet': {'title': name, 'description': about},
                            'status': {'privacyStatus': 'public'}})
    r.raise_for_status()
    return r.json()['id']


def yt_upload(slug, force=False):
    """Upload out/<slug>.mp4 once. Records the result in out/<slug>.youtube.json."""
    cfg = yaml.safe_load((ROOT / 'buildings' / f'{slug}.yaml').read_text())
    y = cfg.get('youtube') or {}
    video = ROOT / 'out' / f'{slug}.mp4'
    rec = ROOT / 'out' / f'{slug}.youtube.json'
    if rec.exists() and not force:
        sys.exit(f'Already on YouTube: {json.loads(rec.read_text())["url"]}  (use --force to upload again)')
    if not y.get('community_url'):
        sys.exit('Add youtube: community_url to the building file first')
    cfg, words, lead, spans = timeline(slug)
    h = yth()
    body = {
        'snippet': {'title': y['title'][:100], 'description': yt_description(cfg, spans)[:5000],
                    'tags': y.get('tags', []), 'categoryId': str(y.get('category', 19)),
                    'defaultLanguage': 'en', 'defaultAudioLanguage': 'en'},
        # Narration is Chris's own cloned voice: YouTube exempts "cloning one's own voice to
        # create voice overs" from the altered/synthetic label (support answer 14328491).
        # Videos that show a realistic AI-made image need the label: set youtube: ai_label: true
        'status': {'privacyStatus': y.get('privacy', 'public'), 'selfDeclaredMadeForKids': False,
                   'containsSyntheticMedia': bool(y.get('ai_label', False)), 'embeddable': True},
    }
    size = video.stat().st_size
    r = requests.post('https://www.googleapis.com/upload/youtube/v3/videos', timeout=120,
                      params={'uploadType': 'resumable', 'part': 'snippet,status'},
                      headers={**h, 'X-Upload-Content-Type': 'video/mp4',
                               'X-Upload-Content-Length': str(size)}, json=body)
    r.raise_for_status()
    with open(video, 'rb') as f:
        r = requests.put(r.headers['Location'], data=f, timeout=3600,
                         headers={**h, 'Content-Type': 'video/mp4'})
    r.raise_for_status()
    v = r.json()
    vid, privacy = v['id'], v['status']['privacyStatus']
    url = f'https://youtu.be/{vid}'
    print('YOUTUBE UPLOADED', url, 'privacy:', privacy, flush=True)
    rec.write_text(json.dumps({'id': vid, 'url': url, 'privacy': privacy,
                               'time': time.strftime('%Y-%m-%d %H:%M')}))
    yt_captions(vid, make_srt(words, lead), yth())
    work = ROOT / 'work' / slug
    thumb = work / 'thumbnail.jpg'
    try:
        make_thumbnail(cfg, work, thumb)
        with open(thumb, 'rb') as f:
            t = requests.post('https://www.googleapis.com/upload/youtube/v3/thumbnails/set', params={'videoId': vid}, timeout=300,
                              headers={**yth(), 'Content-Type': 'image/jpeg'}, data=f)
        print('thumbnail:', 'set' if t.ok else f'NOT SET ({t.status_code}: {t.text[:200]})', flush=True)
    except Exception as e:
        print('thumbnail: NOT SET', e, flush=True)
    try:
        h = yth()
        requests.post(f'{YT}/playlistItems', headers=h, timeout=60, params={'part': 'snippet'},
                      json={'snippet': {'playlistId': yt_playlist(h, *([y['playlist'], y.get('playlist_about', '')] if y.get('playlist') else [])),
                                        'resourceId': {'kind': 'youtube#video', 'videoId': vid}}}
                      ).raise_for_status()
        print('playlist: added', flush=True)
    except Exception as e:
        print('playlist: NOT ADDED', e, flush=True)
    if privacy != y.get('privacy', 'public'):
        print('NOTE: YouTube kept it', privacy, '- unverified API apps upload as private until Google approves the app.')


def yt_captions(vid, srt_text, h):
    """Replace the English caption track with our exact script."""
    old = requests.get(f'{YT}/captions', headers=h, timeout=60,
                       params={'part': 'snippet', 'videoId': vid}).json().get('items', [])
    for cap in old:
        if cap['snippet'].get('language') == 'en' and cap['snippet'].get('trackKind') != 'asr':
            requests.delete(f'{YT}/captions', headers=h, params={'id': cap['id']}, timeout=60)
    meta = json.dumps({'snippet': {'videoId': vid, 'language': 'en', 'name': 'English',
                                   'isDraft': False}})
    boundary = 'vbcaptions'
    body = (f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n'
            f'--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n{srt_text}\r\n'
            f'--{boundary}--').encode()
    r = requests.post('https://www.googleapis.com/upload/youtube/v3/captions', timeout=120,
                      params={'uploadType': 'multipart', 'part': 'snippet'},
                      headers={**h, 'Content-Type': f'multipart/related; boundary={boundary}'}, data=body)
    print('captions:', 'uploaded' if r.ok else f'NOT UPLOADED ({r.status_code}: {r.text[:200]})', flush=True)


def yt_refresh(slug):
    """Push current title, description (chapters + FAQ), tags and captions to the posted video."""
    cfg, words, lead, spans = timeline(slug)
    y = cfg.get('youtube') or {}
    vid = json.loads((ROOT / 'out' / f'{slug}.youtube.json').read_text())['id']
    h = yth()
    r = requests.put(f'{YT}/videos', headers=h, timeout=60, params={'part': 'snippet'},
                     json={'id': vid, 'snippet': {
                         'title': y['title'][:100], 'description': yt_description(cfg, spans)[:5000],
                         'tags': y.get('tags', []), 'categoryId': str(y.get('category', 19)),
                         'defaultLanguage': 'en', 'defaultAudioLanguage': 'en'}})
    print('snippet:', 'updated' if r.ok else f'FAILED ({r.status_code}: {r.text[:300]})', flush=True)
    yt_captions(vid, make_srt(words, lead), h)
    print('CHAPTERS', ' | '.join(f'{fmt_ts(t)} {x}' for t, x in chapters(cfg, spans)) or 'none')


def yt_set_thumbnail(slug):
    """Make and set the custom thumbnail on an already-posted video."""
    cfg = yaml.safe_load((ROOT / 'buildings' / f'{slug}.yaml').read_text())
    vid = json.loads((ROOT / 'out' / f'{slug}.youtube.json').read_text())['id']
    work = ROOT / 'work' / slug
    thumb = work / 'thumbnail.jpg'
    make_thumbnail(cfg, work, thumb)
    with open(thumb, 'rb') as f:
        t = requests.post('https://www.googleapis.com/upload/youtube/v3/thumbnails/set',
                          params={'videoId': vid}, timeout=300,
                          headers={**yth(), 'Content-Type': 'image/jpeg'}, data=f)
    print('thumbnail:', 'SET' if t.ok else f'NOT SET ({t.status_code}: {t.text[:200]})', flush=True)
    h = yth()
    y = cfg.get('youtube') or {}
    pl = yt_playlist(h, *([y['playlist'], y.get('playlist_about', '')] if y.get('playlist') else []))
    have = requests.get(f'{YT}/playlistItems', headers=h, timeout=60,
                        params={'part': 'snippet', 'playlistId': pl, 'videoId': vid}).json().get('items')
    if not have:
        r = requests.post(f'{YT}/playlistItems', headers=h, timeout=60, params={'part': 'snippet'},
                          json={'snippet': {'playlistId': pl, 'resourceId': {'kind': 'youtube#video', 'videoId': vid}}})
        print('playlist:', 'added' if r.ok else f'NOT ADDED ({r.status_code})', flush=True)
    else:
        print('playlist: already in it', flush=True)
    print('THUMB', ik_upload(thumb, '/Videos/drafts').split('?')[0])


def yt_delete(slug, vid):
    """Permanently delete an old, replaced YouTube video. Refuses to delete the building's current one."""
    cur = json.loads((ROOT / 'out' / f'{slug}.youtube.json').read_text())['id']
    if not vid or vid == cur:
        sys.exit(f'Refusing: {vid!r} is the current video for {slug} (or empty)')
    r = requests.delete(f'{YT}/videos', headers=yth(), params={'id': vid}, timeout=60)
    print('DELETED' if r.status_code == 204 else f'DELETE FAILED ({r.status_code}: {r.text[:200]})', vid, flush=True)


def yt_unlist(slug, vid):
    """Set an old, replaced YouTube video to unlisted (old links keep working). Refuses the building's current one."""
    cur = json.loads((ROOT / 'out' / f'{slug}.youtube.json').read_text())['id']
    if not vid or vid == cur:
        sys.exit(f'Refusing: {vid!r} is the current video for {slug} (or empty)')
    h = yth()
    items = requests.get(f'{YT}/videos', headers=h, timeout=60,
                         params={'part': 'status,snippet', 'id': vid}).json().get('items', [])
    if not items:
        sys.exit(f'Video not found: {vid}')
    st = items[0]['status']
    keep = ('embeddable', 'license', 'publicStatsViewable', 'selfDeclaredMadeForKids', 'containsSyntheticMedia')
    body = {'id': vid, 'status': {**{k: st[k] for k in keep if k in st}, 'privacyStatus': 'unlisted'}}
    r = requests.put(f'{YT}/videos', headers=h, params={'part': 'status'}, json=body, timeout=60)
    r.raise_for_status()
    print('UNLISTED', vid, items[0]['snippet']['title'], '->', r.json()['status']['privacyStatus'], flush=True)
    # Unlisted videos still show in public playlists, so take the old one out of ours
    page = None
    while True:
        pl = requests.get(f'{YT}/playlists', headers=h, timeout=60,
                          params={'part': 'snippet', 'mine': 'true', 'maxResults': 50, **({'pageToken': page} if page else {})})
        pl.raise_for_status()
        for x in pl.json().get('items', []):
            q = requests.get(f'{YT}/playlistItems', headers=h, timeout=60,
                             params={'part': 'id', 'playlistId': x['id'], 'videoId': vid, 'maxResults': 50})
            for it in q.json().get('items', []) if q.ok else []:
                d = requests.delete(f'{YT}/playlistItems', headers=h, params={'id': it['id']}, timeout=60)
                print('playlist:', x['snippet']['title'], 'removed' if d.status_code == 204 else f'NOT REMOVED ({d.status_code})', flush=True)
        page = pl.json().get('nextPageToken')
        if not page:
            break
    print('playlist check done', flush=True)


def yt_unlabel(slug, on=False):
    """Turn the AI/altered-content label off (or on) for an already-uploaded video."""
    vid = json.loads((ROOT / 'out' / f'{slug}.youtube.json').read_text())['id']
    h = yth()
    st = requests.get(f'{YT}/videos', headers=h, timeout=60,
                      params={'part': 'status', 'id': vid}).json()['items'][0]['status']
    st['containsSyntheticMedia'] = on
    keep = {k: st[k] for k in ('privacyStatus', 'embeddable', 'license', 'publicStatsViewable',
                               'selfDeclaredMadeForKids', 'containsSyntheticMedia') if k in st}
    r = requests.put(f'{YT}/videos', headers=h, timeout=60, params={'part': 'status'},
                     json={'id': vid, 'status': keep})
    r.raise_for_status()
    print('AI LABEL', 'ON' if on else 'OFF', vid, r.json()['status'].get('containsSyntheticMedia'), 'privacy:', r.json()['status'].get('privacyStatus'))


def make_avatars():
    """Channel profile picture options (800x800). Uploads previews to /Videos/drafts/avatar."""
    lg = logo_img()
    a = lg.split()[-1]
    rows = [any(a.getpixel((x, y)) > 40 for x in range(0, a.width, 2)) for y in range(a.height)]
    top = rows.index(True)
    bot = top
    while bot < len(rows) and rows[bot]:
        bot += 1
    icon = lg.crop((0, top, lg.width, bot))
    icon = icon.crop(icon.split()[-1].getbbox())
    navy = (20, 28, 44, 255)
    out = []

    def circle_base(bg):
        im = Image.new('RGBA', (800, 800), bg)
        return im, ImageDraw.Draw(im)

    # A: mountain mark only, big, on navy with orange ring
    im, d = circle_base(navy)
    ic = icon.resize((600, round(600 * icon.height / icon.width)), Image.LANCZOS)
    im.alpha_composite(ic, ((800 - ic.width) // 2, (800 - ic.height) // 2 - 10))
    d.ellipse([18, 18, 782, 782], outline=ORANGE, width=22)
    out.append(('avatar-a-mark.png', im))
    # B: mark + SNOWSHOE wordmark, stacked, large
    im, d = circle_base(navy)
    ic = icon.resize((470, round(470 * icon.height / icon.width)), Image.LANCZOS)
    y0 = 400 - (ic.height + 150) // 2
    im.alpha_composite(ic, ((800 - ic.width) // 2, y0))
    d.text((400, y0 + ic.height + 30), 'SNOWSHOE', font=font(104, 'ExtraBold'), fill=(255, 255, 255, 255), anchor='ma')
    d.text((400, y0 + ic.height + 140), 'PREMIER REALTY', font=font(50, 'Bold'), fill=ORANGE, anchor='ma')
    d.ellipse([18, 18, 782, 782], outline=ORANGE, width=22)
    out.append(('avatar-b-mark-words.png', im))
    # C: Chris's headshot with orange ring
    hs = ROOT / 'assets' / 'headshot.png'
    if hs.exists():
        im, d = circle_base(navy)
        im.alpha_composite(Image.open(hs).convert('RGBA').resize((740, 740), Image.LANCZOS), (30, 30))
        d.ellipse([10, 10, 790, 790], outline=ORANGE, width=22)
        out.append(('avatar-c-headshot.png', im))
    dest = ROOT / 'out'
    dest.mkdir(exist_ok=True)
    for name, im in out:
        # preview as YouTube shows it: round crop, plus a small 98px copy at the corner
        m = Image.new('L', (800, 800), 0)
        ImageDraw.Draw(m).ellipse([0, 0, 799, 799], fill=255)
        prev = Image.new('RGBA', (1000, 800), (255, 255, 255, 255))
        rim = im.copy(); rim.putalpha(m)
        prev.alpha_composite(rim, (0, 0))
        prev.alpha_composite(rim.resize((98, 98), Image.LANCZOS), (860, 40))
        prev.alpha_composite(rim.resize((40, 40), Image.LANCZOS), (889, 170))
        im.convert('RGB').save(dest / name)
        pv = dest / name.replace('.png', '-preview.png')
        prev.convert('RGB').save(pv)
        print('AVATAR', name, ik_upload(pv, '/Videos/drafts/avatar').split('?')[0])
        ik_upload(dest / name, '/Videos/drafts/avatar')


def logo_icon():
    """Just the mountain mark from the logo (no wordmark)."""
    lg = logo_img()
    a = lg.split()[-1]
    rows = [any(a.getpixel((x, y)) > 40 for x in range(0, a.width, 2)) for y in range(a.height)]
    top = rows.index(True)
    bot = top
    while bot < len(rows) and rows[bot]:
        bot += 1
    icon = lg.crop((0, top, lg.width, bot))
    return icon.crop(icon.split()[-1].getbbox())


def make_banners():
    """Channel banner options (2560x1440; text kept in YouTube's 1546x423 safe area)."""
    files = {f['name']: f for f in ik_list('/Snowshoe/EDITED')}
    want = ['village-winter-aerial', 'village-pool-courtyard-and-ballhooter-winter-aerial',
            'snowy-village-and-ballhooter-direction-sign']
    picks = []
    for w in want:
        m = [n for n in files if w in n]
        if m:
            picks.append(sorted(m, key=len)[0])
    dest = ROOT / 'out'
    dest.mkdir(exist_ok=True)
    BW, BH, SW, SH = 2560, 1440, 1546, 423
    sx, sy = (BW - SW) // 2, (BH - SH) // 2
    for i, name in enumerate(picks[:3]):
        src = dest / name
        if not src.exists():
            src.write_bytes(requests.get(files[name]['url'], timeout=300).content)
        im = cover(Image.open(src), BW, BH).convert('RGBA')
        band = Image.new('RGBA', (BW, BH), (0, 0, 0, 0))
        bd = ImageDraw.Draw(band)
        for y in range(BH):  # darken the middle strip where the text sits
            a = max(0, 1 - abs(y - BH / 2) / 420)
            bd.line([(0, y), (BW, y)], fill=(15, 22, 35, int(205 * a)))
        im.alpha_composite(band)
        d = ImageDraw.Draw(im)
        icon = logo_icon()
        l = icon.resize((330, round(330 * icon.height / icon.width)), Image.LANCZOS)
        im.alpha_composite(l, (sx + 30, (BH - l.height) // 2))
        x = sx + 30 + 330 + 45
        d.rectangle([x, sy + 70, x + 8, sy + SH - 70], fill=ORANGE)
        x += 45
        room = sx + SW - 20 - x

        def fit(text, size, weight):
            while size > 20 and d.textlength(text, font=font(size, weight)) > room:
                size -= 2
            return font(size, weight)
        for txt, yy, size, weight, col in (
                ('Snowshoe Premier Realty', 80, 96, 'ExtraBold', (255, 255, 255, 255)),
                ('Everything Snowshoe, WV', 205, 62, 'Bold', ORANGE),
                ('Real estate, rentals, skiing, dining & mountain life', 295, 38, 'SemiBold', (255, 255, 255, 235))):
            shadow_text(d, (x + (0 if yy == 80 else 3), sy + yy), txt, fit(txt, size, weight), col)
        out = dest / f'banner-{"abc"[i]}.jpg'
        im.convert('RGB').save(out, quality=92)
        # preview: full banner with the TV/desktop/phone crops outlined
        pv = im.copy()
        pd = ImageDraw.Draw(pv)
        pd.rectangle([0, (BH - 423) // 2 - 260, BW - 1, (BH + 423) // 2 + 260], outline=(80, 200, 255, 255), width=6)
        pd.rectangle([sx, sy, sx + SW, sy + SH], outline=(255, 60, 60, 255), width=6)
        pv = pv.convert('RGB').resize((1280, 720), Image.LANCZOS)
        pvp = dest / f'banner-{"abc"[i]}-preview.jpg'
        pv.save(pvp, quality=85)
        print('BANNER', name, ik_upload(pvp, '/Videos/drafts/banner').split('?')[0])
        ik_upload(out, '/Videos/drafts/banner')


def pick_music(cfg, slug):
    """The building's chosen track (music: <name>), else a steady rotation by building."""
    lib = sorted((ROOT / 'assets' / 'music').glob('*.mp3'))
    if not lib:
        return None
    want = cfg.get('music')
    if want:
        m = [f for f in lib if want in f.stem]
        if m:
            print('music:', m[0].stem, flush=True)
            return m[0]
        print('WARNING: music not found:', want, flush=True)
    pick = lib[sum(map(ord, slug)) % len(lib)]
    print('music:', pick.stem, flush=True)
    return pick


def get_music():
    lib = yaml.safe_load((ROOT / 'music.yaml').read_text())['tracks']
    d = ROOT / 'assets' / 'music'
    d.mkdir(parents=True, exist_ok=True)
    for t in lib:
        f = d / f"{t['name']}.mp3"
        if f.exists() or not t.get('url'):
            print('have', f.name)
            continue
        r = requests.get(t['url'], timeout=300, headers={'User-Agent': 'Mozilla/5.0'})
        if r.ok and len(r.content) > 100000:
            f.write_bytes(r.content)
            print('got', f.name, len(r.content) // 1024, 'KB', round(probe_dur(f)), 's')
        else:
            print('FAILED', t['name'], r.status_code)


def contact_sheet(folder):
    """One labeled grid of every photo in an ImageKit folder, for picking shots quickly."""
    files = sorted(ik_list(folder), key=lambda f: f['name'])
    cols, tw, th = 6, 320, 213
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * (th + 26)), (25, 25, 25))
    d = ImageDraw.Draw(sheet)
    for i, f in enumerate(files):
        try:
            r = requests.get(f['url'] + '?tr=w-320,h-213,c-at_max', timeout=60)
            im = Image.open(__import__('io').BytesIO(r.content)).convert('RGB')
            im = cover(im, tw, th)
        except Exception:
            im = Image.new('RGB', (tw, th), (60, 0, 0))
        x, y = (i % cols) * tw, (i // cols) * (th + 26)
        sheet.paste(im, (x, y))
        name = re.sub(r'^[a-z]+-[a-z]+-', '', f['name'].rsplit('.', 1)[0])[:30]
        d.text((x + 4, y + th + 4), f'{i + 1}. {name}', font=font(15, 'SemiBold'), fill=(255, 255, 255))
    out = ROOT / 'out' / f"contact-{folder.strip('/').replace('/EDITED', '').replace('/', '-').lower()}.jpg"
    out.parent.mkdir(exist_ok=True)
    sheet.save(out, quality=80)
    print('CONTACT', ik_upload(out, '/Videos/drafts').split('?')[0])
    print('NAMES ' + ' | '.join(f"{i + 1}. {f['name']}" for i, f in enumerate(files)))


def webshot(url, folder, name):
    """Screenshot a web page (1920x1080) with headless Chromium and save it to ImageKit."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        subprocess.run([sys.executable, '-m', 'pip', '-q', 'install', 'playwright'], check=True)
        from playwright.sync_api import sync_playwright
    subprocess.run([sys.executable, '-m', 'playwright', 'install', '--with-deps', 'chromium'], check=True,
                   stdout=subprocess.DEVNULL)
    out = ROOT / 'out' / name
    out.parent.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={'width': 1920, 'height': 1080})
        pg.goto(url, wait_until='networkidle', timeout=90000)
        pg.wait_for_timeout(4000)
        png = out.with_suffix('.png')
        pg.screenshot(path=str(png))
        b.close()
    Image.open(png).convert('RGB').save(out, quality=92)
    print('WEBSHOT', ik_upload(out, folder).split('?')[0])


def check():
    ok = True
    for k in ('ELEVENLABS_API_KEY', 'IMAGEKIT_PRIVATE_KEY'):
        v = os.environ.get(k, '')
        print(k, 'set' if v and 'PASTE' not in v else 'MISSING')
        ok &= bool(v) and 'PASTE' not in v
    if ok:
        print('ElevenLabs voice Chris 1:', voice_id('Chris 1'))
        print('ImageKit files in /Mountain-Lodge/EDITED:', len(ik_list('/Mountain-Lodge/EDITED')))


if __name__ == '__main__':
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['build', 'check', 'patch', 'yt-auth', 'upload', 'thumb', 'unlabel', 'avatars', 'banners', 'refresh', 'yt-auth2', 'setthumb', 'retake', 'list', 'getmusic', 'contact', 'ytdelete', 'ytunlist', 'mls', 'webshot', 'fbcopy', 'putimg'])
    ap.add_argument('--on', action='store_true', help='with unlabel: turn the AI label ON instead of off')
    ap.add_argument('slug', nargs='?')
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--force', action='store_true', help='upload: upload again even if already posted')
    ap.add_argument('--mls', action='store_true', help='build: unbranded MLS version')
    ap.add_argument('--refetch', action='store_true', help='build: re-download all photos (after replacing one in ImageKit)')
    ap.add_argument('--old', help='patch: sentence to replace (as spoken)')
    ap.add_argument('--new', default='', help='patch: replacement sentence (empty = cut)')
    a = ap.parse_args()
    if a.cmd == 'check':
        check()
    elif a.cmd == 'yt-auth2':
        yt_auth_desktop()
    elif a.cmd == 'yt-auth':
        yt_auth()
    elif a.cmd == 'mls':
        build(a.slug, True, mls=True)
    elif a.cmd == 'ytdelete':
        yt_delete(a.slug, a.old)
    elif a.cmd == 'ytunlist':
        yt_unlist(a.slug, a.old)
    elif a.cmd == 'webshot':
        # slug = url ; --old = ImageKit folder ; --new = file name
        webshot(a.slug, a.old or '/Snowshoe/EDITED', a.new or 'website.jpg')
    elif a.cmd == 'contact':
        contact_sheet(a.slug)
    elif a.cmd == 'getmusic':
        get_music()
    elif a.cmd == 'list':
        # list ImageKit folders/files; slug = comma-separated folder paths ('/' = top level)
        for folder in (a.slug or '/').split(','):
            folder, _, pat = folder.partition('|')   # optional '|word' filter, e.g. /Snowshoe/EDITED|shavers
            if folder == '*':                        # whole library: '*|kid' finds kid in any path or tag
                lib = lib if 'lib' in globals() else ik_list(None)
                hits = [f for f in lib if pat.lower() in (f['filePath'] + ' ' + ' '.join(f.get('tags') or [])
                        + ' ' + ' '.join(t.get('name', '') for t in f.get('AITags') or [])).lower()]
                print(f'== *|{pat}: {len(hits)} of {len(lib)}')
                for f in hits[:40]:
                    print('  ' + f['filePath'])
                continue
            r = requests.get(f'{IK}/files', auth=ika(), timeout=60,
                             params={'path': folder, 'limit': 1000, 'type': 'all'})
            print(f'== {folder} ({r.status_code})')
            items = r.json() if r.ok else []
            items = [f for f in items if pat.lower() in f.get('name', '').lower()]
            for f in sorted(items, key=lambda f: (f.get('type') != 'folder', f.get('name', ''))):
                print(('[DIR] ' if f.get('type') == 'folder' else '  ') + f.get('name', ''))
    elif a.cmd == 'fbcopy':
        # Small (~3.3 MB) 720x1280 copies of finished Shorts for Facebook Reels: slug = comma-separated slugs
        for sl in a.slug.split(','):
            src = ROOT / 'out' / f'{sl}.mp4'
            if not src.exists():
                print('MISSING', src, flush=True)
                continue
            dst = ROOT / 'out' / f'{sl}-fb.mp4'
            d = probe_dur(src)
            vb = int(3.3 * 8 * 1000 * 1000 / d - 96000)
            common = ['-vf', 'scale=720:1280', '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', vb,
                      '-maxrate', vb, '-bufsize', vb * 2, '-passlogfile', str(ROOT / 'work' / 'fbpass')]
            run(['ffmpeg', '-y', '-v', 'error', '-i', src] + common + ['-pass', 1, '-an', '-f', 'null', '/dev/null'])
            run(['ffmpeg', '-y', '-v', 'error', '-i', src] + common + ['-pass', 2, '-c:a', 'aac', '-b:a', '96k',
                 '-movflags', '+faststart', dst])
            print('FB', sl, dst.stat().st_size, ik_upload(dst, '/Videos/fb').split('?')[0], flush=True)
    elif a.cmd == 'retake':
        # Fresh voiceover from the current script (old take kept as a backup), then rebuild + upload draft
        w = ROOT / 'work' / a.slug
        stamp = time.strftime('%Y%m%d-%H%M%S')
        for f in ('voice.mp3', 'alignment.json'):
            if (w / f).exists():
                (w / f).rename(w / f'{f}.{stamp}.bak')
        build(a.slug, True)
    elif a.cmd == 'setthumb':
        for sl in a.slug.split(','):
            print('=====', sl, flush=True)
            try:
                yt_set_thumbnail(sl)
                vid = json.loads((ROOT / 'out' / f'{sl}.youtube.json').read_text())['id']
                st = requests.get(f'{YT}/videos', headers=yth(), timeout=60,
                                  params={'part': 'status', 'id': vid}).json()['items'][0]['status']
                print('privacy:', st.get('privacyStatus'), st.get('uploadStatus'), flush=True)
            except Exception as e:
                print('ERROR', sl, e, flush=True)
    elif a.cmd == 'refresh':
        yt_refresh(a.slug)
    elif a.cmd == 'putimg':
        # Copy a photo from assets/social/ to ImageKit drafts, so a social post can use it
        print('IMAGE', ik_upload(ROOT / 'assets' / 'social' / pathlib.Path(a.slug).name, '/Videos/drafts'))
    elif a.cmd == 'banners':
        make_banners()
    elif a.cmd == 'avatars':
        make_avatars()
    elif a.cmd == 'unlabel':
        yt_unlabel(a.slug, on=a.on)
    elif a.cmd == 'upload':
        yt_upload(a.slug, a.force)
        if yaml.safe_load((ROOT / 'buildings' / f'{a.slug}.yaml').read_text()).get('format') not in ('short', 'ask'):
            build(a.slug, True, mls=True)  # unbranded copy for the MLS, from the same approved version
    elif a.cmd == 'thumb':
        cfg = yaml.safe_load((ROOT / 'buildings' / f'{a.slug}.yaml').read_text())
        t = ROOT / 'work' / a.slug / f'{a.slug}-thumbnail.jpg'
        make_thumbnail(cfg, ROOT / 'work' / a.slug, t)
        print('THUMB', ik_upload(t, '/Videos/drafts'))
    elif a.cmd == 'patch':
        patch(a.slug, a.old, a.new)
    else:
        if a.refetch:
            shutil.rmtree(ROOT / 'work' / a.slug / 'photos', ignore_errors=True)
            print('photos cleared; re-downloading', flush=True)
        build(a.slug, a.upload, a.mls)
