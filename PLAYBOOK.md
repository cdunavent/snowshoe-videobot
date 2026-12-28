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
1. **Facts first.** Ask Chris for building facts and confirm every one. Positives only: never stress a negative (no "no central A/C"; turn parking and similar points into strengths).
   - Use "next to" or "adjacent to" Snowshoe Village unless the building really is in it.
   - Don't say a building was "renovated" when only the common areas were; units are individually owned.
   - Never give prices. Never link snowshoemtn.com.
   - Write for skiers AND snowboarders ("skiers and riders", "skiing and riding"), never skiers alone.
   - Don't lean on one word: read the script aloud and vary repeats (e.g. "right" next to/in/on).
2. **Photos.** List `/<Building>/EDITED` in ImageKit. Any other ImageKit photo can be used by its full path, e.g. `/Snowshoe/EDITED/...`.
   - Every spoken item needs a matching photo, brought in by a `cue` phrase. No photo should hold longer than about 6 seconds (the build prints `WARNING long hold`), so give the long closing section 5–6 cued photos.
   - Never reuse a photo (or a near-identical shot) anywhere in the video, hook and end card included, and never put two drone/aerial shots back to back (Chris's rule).
   - Winter Village shots must look magical: fresh snow on trees and roofs, or warm lights at dusk. Never bare pavement or patchy, melting snow (Chris's rule, all videos). Good ones: `/Snowshoe/EDITED/snowshoe-village-winter-aerial.jpg`, `/Seneca/EDITED/seneca-winter-village-aerial.jpg`, `/Snowshoe/EDITED/snowshoe-winter-village-holiday-lights-evening.jpg`. Photos he has rejected are listed in `RETIRED` in `videobot.py`, and the build refuses them.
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
7. **Later edits to a posted video's text:** `refresh` re-pushes the title, description and captions. `setthumb` redoes the thumbnail.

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
