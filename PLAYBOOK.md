# Snowshoe Premier Realty: making the next video

Channel: **Snowshoe Premier Realty** (@SnowshoePremierRealty): everything Snowshoe, WV, including real estate.
Building videos: about 90 seconds of narration (about 1:50 with the opener and end card), photos from ImageKit, Chris's cloned voice.

## How it runs (no console needed)
- Code lives in this repo. The server (`/opt/videobot`) pulls GitHub every minute.
- To run a job: add a new file `queue/<YYYYMMDD-HHMM>-<what>.yaml` containing `args: [...]`, commit, and push. Every queued job runs once, oldest first, so parallel sessions never overwrite each other. (Editing `request.yaml` still works but is single-slot: two sessions can collide.)
- Allowed jobs: `build`, `retake`, `patch`, `upload`, `refresh`, `setthumb`, `thumb`, `unlabel`, `check`, `list` (ImageKit folders, comma-separated), `getmusic`, `avatars`, `banners`.
- Result: `https://ik.imagekit.io/SPR/Videos/drafts/status/status-<id>.txt?tr=orig` (for queue jobs, `<id>` is the file name without `.yaml`) (fresh name per job, so the CDN never serves a stale copy).
  Read it in the browser with `fetch()`. Strip `?...` query strings from the output, because the browser tool blocks them.
- Draft video: `https://ik.imagekit.io/SPR/Videos/drafts/<slug>.mp4?tr=orig&v=<n>`. Always use `?tr=orig`, because the free ImageKit plan's video transformation limit is used up.

## Steps for a new building
1. **Facts first.** Ask Chris for building facts and confirm every one. Positives only: never stress a negative (no "no central A/C"; turn parking and similar points into strengths). Mountain Lodge's Glice skating rink is closed (Chris, 2026-12-29): never mention or show it.
   - Use "next to" or "adjacent to" Snowshoe Village unless the building really is in it.
   - Don't say a building was "renovated" when only the common areas were; units are individually owned.
   - Never give prices. Never link snowshoemtn.com.
   - Write for skiers AND snowboarders ("skiers and riders", "skiing and riding"), never skiers alone.
   - Don't lean on one word: read the script aloud and vary repeats (e.g. "right" next to/in/on).
2. **Photos.** List `/<Building>/EDITED` in ImageKit. Any other ImageKit photo can be used by its full path, e.g. `/Snowshoe/EDITED/...`.
   - Every spoken item needs a matching photo, brought in by a `cue` phrase. No photo should hold longer than about 6 seconds (the build prints `WARNING long hold`), so give the long closing section 5–6 cued photos.
   - Never reuse a photo (or a near-identical shot) anywhere in the video, hook and end card included, and never put two drone/aerial shots back to back (Chris's rule).
   - Winter Village shots must look magical: fresh snow on trees and roofs, or warm lights at dusk. Never bare pavement or patchy, melting snow (Chris's rule, all videos). Good ones: `/Snowshoe/EDITED/snowshoe-village-winter-aerial.jpg`, `/Seneca/EDITED/seneca-winter-village-aerial.jpg`. When the script names a building, show that building: look at the photo itself, not just its file name. Photos he has rejected are listed in `RETIRED` in `videobot.py`, and the build refuses them.
   - Don't overuse aerials of the same lift. If a needed photo is missing, ask Chris to upload it.
3. **Script and YAML.** Copy `buildings/mountain-lodge.yaml` to `buildings/<slug>.yaml`.
   - Write about 230 words across 6–7 sections, each with a `chapter`.
   - Include a hook (3 quick shots), title_card, endcard_photo, and a `youtube` block: search-first title (100 characters max), `community_url` (snowshoemtnhomes.com/<slug>/), description, FAQ (confirmed facts only), tags, hashtags, thumbnail_text and thumbnail_sub.
   - Closing section (ease into the rental angle, don't jump to it): "In addition to real estate sales, I'm also the broker for Mountaintop Condos, a local vacation rental management company that operates in most of the buildings across the resort, so I can tell you how these condos perform as rentals and what kind of rental income they can generate. To see what's for sale at <Building>, check the link below. I'm Chris, broker with Snowshoe Premier Realty. Questions? Call me at 301-501-7231." 
   - Chris approves the script before any voice is made.
   - Pick background music: `music: <name>` from `music.yaml`. Use a different track from the last few videos. New tracks must be instrumental, NOT Content ID registered and NOT AI-generated (check the Pixabay page). Add them to `music.yaml`, then run the `getmusic` job.
4. **Build the draft:** `args: [build, <slug>, --upload]`. With no `voice.mp3` yet, ElevenLabs (voice "Chris 1") makes a new take. Chris reviews the draft with timestamps.
5. **Fixes.**
   - Photo, label or timing changes: edit the YAML, then `build` again.
   - Small wording change: `args: [patch, <slug>, --old, "<sentence as spoken>", --new, "<new sentence>"]`, and update the YAML text to match. To cut a sentence, leave `--new` empty.
   - Whole new take: `args: [retake, <slug>]`.
6. **Publish (only when Chris approves):** `args: [upload, <slug>]`. This posts once, as public, with:
   - description, chapters, FAQ and the WV REC contact block
   - exact captions
   - thumbnail
   - the "Snowshoe Condo & Community Tours" playlist
   - no AI label (YouTube exempts cloning your own voice)
   - Check the status report for `privacy: public`.
   - **Embed on the community page** (Sierra, in the browser): client6.sierrainteractivedev.com → Content → Content Pages → the building → Edit. Append to the end of the **top** content area (the one with the H1), so the video sits right above the listings: an `<h2><Building> Video Tour</h2>` plus a responsive 16:9 `youtube.com/embed/<id>` iframe with a descriptive `title`. Save, then check the live page.
   - **Post it to Substack** (Chris's standing rule: every new video goes on All Things Snowshoe). In the browser: allthingssnowshoe.substack.com/publish/post?type=newsletter. Title like "<Building> Video Tour: <hook>", a 2–3 sentence intro of confirmed facts, the building name linked to its snowshoemtnhomes.com community page (body links are followed, so this is a real backlink), then the YouTube URL on its own line (paste it into an empty paragraph and it becomes a player), then the closing call-to-action and the WV REC sign-off line: *Chris Dunavent, Broker · Snowshoe Premier Realty · 51 Leatherbark Lane, Suite 207A, Snowshoe, WV 26209 · Office 301-501-7231*. Get Chris's OK, then publish to the web; don't email subscribers unless he says to (Continue → uncheck "Send via email and the Substack app" → Publish now → "Publish on web only"). Paste the YouTube URL into an empty paragraph after the intro; pasting text while the video is selected replaces it. First post (2026-12-11): "Every Snowshoe Building, One Video at a Time" rounds up the first seven.
   - **Post it to r/snowshoemountain** (Chris owns the subreddit). A short, casual post in Chris's own voice, like a local sharing something, not an ad: a plain title (e.g. "Made a quick video tour of Timbers, the log homes by Soaring Eagle"), 2–4 conversational sentences with one or two real details, and the YouTube link. No sign-off block, no hashtags, no sales pitch. Reddit blocks Claude, so give Chris the title, link and body to paste. When he sends back the post URL, add under the video on the community page: `<p>Questions about <Building>? <a href="<reddit url>" target="_blank" rel="noopener">Join the conversation on r/snowshoemountain</a>.</p>`
   - **Unbranded MLS copy:** `upload` also builds it automatically: no logo, no contact end card, and the closing (rental/contact) section is cut. Link: `https://ik.imagekit.io/SPR/Videos/mls/<slug>-mls.mp4?tr=orig`. To make one on its own: `args: [mls, <slug>]`. Mark any extra branded section with `branded: true` so it's cut too.
7. **Later edits to a posted video's text:** `refresh` re-pushes the title, description and captions. `setthumb` redoes the thumbnail. `args: [unlabel, <slug>, --on]` turns YouTube's AI label on for a live video (leave off `--on` to turn it off). To replace a posted video: `upload` with `--force`, swap the link everywhere, then `args: [ytunlist, <slug>, --old, "<old video id>"]` so old links keep working but it leaves search. The first `build` reuses the old recording: run `patch` or `retake` first when words change.

## Compliance (WV Real Estate Commission, 174CSR1 §17)
The end card and every description must show:
- Chris Dunavent, Broker
- Snowshoe Premier Realty
- 51 Leatherbark Lane, Suite 207A, Snowshoe, WV 26209
- Office 301-501-7231

This is set once in `CONTACT` in `videobot.py`.

## One-time setup already done
- VPS, venv and fonts are installed; keys are in `/opt/videobot/.env`. Chris enters keys himself; never handle them.
- The auto-builder runs as a systemd timer (`install-autobuild.sh`).
- YouTube is connected with the desktop OAuth client (`yt-auth2`), so caption uploads work.
- Channel phone-verified (custom thumbnails). Advanced features (clickable links) requested 2026-12-09.

## "Ask a Snowshoe Broker" videos (one buyer question each)
Separate series with its own look (`format: ask`, drawn by `ask.py`). Template: `buildings/ask-village-or-silver-creek.yaml` (first one, live 2026-12-28: https://youtu.be/yeLQeS5Agis). Copy it to `buildings/ask-<slug>.yaml`.
- **Look:** white background, big condensed headlines, calm phrase captions. Each side of a comparison keeps one color (orange, blue, green). No word-by-word captions, no whooshes.
- **Script:** 230-290 words, 5-6 sections with a `chapter` each. Answer the question in the first 15 seconds. It must include Chris's own take, in his words: ask him for it before drafting. Same fact rules as building videos (confirmed facts, positives, no prices, skiers AND riders). An honest comparison is fine when Chris gave it.
- **Fair housing:** describe what there is to do, never who should live there. "So much for kids to do", not "best for families".
- **Scenes:** `split` (two or three photos + question), `photo` (headline bar), `list` (check items beside photos), `bars` (shared scale; `add` puts a second piece on a bar), `bill` (guest bill where cleaning and fees drop out), `cards` (two choices), `end` (contact card, starts at "I'm Chris"). Put quotes around any text with a `?`, `:` or comma. Every `cue` must be a phrase from the script, in spoken order, or the build stops.
  - Nothing may sit empty while Chris talks: put photos up right away and reveal text with `show`/`cue`.
  - Photo options: `x`/`y` (0-1, what stays in frame), `tight` (crop closer), `note` (on-photo label; use "Virtually staged" when the photo is, since cropping can cut its own label).
- **Finding photos:** `args: [list, "*|word"]` searches the whole ImageKit library by path; `contact` makes a photo sheet of one folder.
- **Build:** `args: [build, ask-<slug>, --upload]`. The report links the draft and a SHEET (one frame every 3 s): check every frame for empty screens, near-duplicate photos, bare snow and cut-off text before sending Chris the draft. New wording needs `retake`; photo or layout changes only need `build`.
- **YouTube block:** `link_lines` (listing search and community pages), `playlist: Ask a Snowshoe Broker`, `thumbnail` (two photos + question), and `ai_label: true` if any photo has realistic AI or virtually staged people. Show Chris the title, description and thumbnail and get his yes before `upload`. No MLS copy is made for this series.
- **After upload:** (1) add the video to each building page it names (Sierra: Mountain Lodge id 122521, Highland House 122520, Expedition Station 122519, Silver Creek 122524), right under that building's own tour. Most pages use a `<div class="spr-video-lite">` play button in the main content area: copy that block, change the link to `https://www.youtube.com/watch?v=<id>` and the button text, and put an `<h2>` question above it. (2) Post on Substack, web only. Get Chris's yes on both first.
- **Live episodes:** Village or Silver Creek https://youtu.be/yeLQeS5Agis ; Best condos for rental income https://youtu.be/fX96ACxfoGE ; Cost of owning a condo https://youtu.be/fgJAr7L_T7k (embedded in the MTA blog post, Sierra blog id 27512, as a normal YouTube iframe) ; What to check before buying https://youtu.be/jTkcP2I4CmU (on the Buyers page, Sierra id 122430) ; Best ski-in/ski-out condos https://youtu.be/sZnV2RC_4qE (live 2026-12-30)
- **Substack check:** click the box that says "Title" (its position moves with window size) and confirm the title is not in the subtitle box before Continue.

## Cropping people out
`crop: [left, top, size]` (fractions 0-1) on a photo shows only that part of it, e.g. to leave out AI-added people. It lowers resolution, so keep `size` at 0.38 or more.

## Shorts (`format: short`)
Wide photos are cropped to a vertical strip, so check the frames for cut-off signs. Add `x: 0.0-1.0` to a photo to keep that part of it centered (e.g. `x: 0.68` for the Shamrock trail sign). The people in Shamrock's summer photos were added with AI (Chris, 2026-12-30), so any video using them needs `ai_label: true`. Before drafting, zoom into both bottom corners of every photo: some with a small "Virtually Staged" mark have AI-added people (e.g. the swimmers in silver-creek-15). Skip photos marked "Virtually Staged": the crop can cut the label off.
