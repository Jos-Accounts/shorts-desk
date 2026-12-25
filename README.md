# Shorts Desk

Makes short videos with Quran recitations and authentic hadiths, and posts one a day through Buffer.

- `phone/` the app (GitHub Pages). Its buttons need the owner's GitHub key.
- `make-quran.yml`, `make-hadith.yml` make new videos; they wait for approval.
- `post.yml`, `hadith-buffer.yml` queue the approved videos.
- `phone-data.yml` pictures, follower numbers and the post check for the app.

## Standing rule of the owner (2026-12-23), never remove

**Quran and Hadith always have at least 5 videos ready to post.** `keep-ready.yml` checks every day (`maker/keep_ready.py`,
test: `python maker/test_keep_ready.py`):

- Stock running down to 5: one new video a day is made, two a day when it fell behind.
- 5 or fewer ready: a new video that waited 24 hours is approved by itself.
- More than 5 ready: a video always waits for the owner.

`nightly.yml` sends the owner a Telegram message at about 22:00 Riyadh: what went out today, how many are left, what needs a decision.
`maker/verify.py` compares every verse with Quran.com and every hadith with two book copies, and looks for black, frozen, silent or damaged videos. The makers use it before a video is handed over; `phone-data/checks.json` holds the result for the app. `python maker/test_verify.py` tests it.

`morning.yml` sends one at 09:00 Riyadh with the link in the secret `IDEAS_LINK` (`phone-data/morning.py`).
`alert.yml` sends one at once when a post did not go out (`phone-data/alert.py`, test: `phone-data/test_alert.py`).
`kahf-story.yml` posts a picture story on the Quran Instagram every Thursday at 20:00, the night of Friday: Surah Al-Kahf and the Friday prayer. Four pictures in `quran/stories` take turns (`quran-make/story.py`). Nothing goes out while `quran/stories.json` says `"approved": false`.
`occasions.yml` posts the picture stories for religious occasions (`quran-make/occasions.py`, pictures and dates in `quran/occasions.json`, test: `python quran-make/test_occasions.py`). Month starts are by Umm al-Qura; a Telegram message asks the owner for the official start, which is pressed on the Home page of the phone app, and pictures marked `sure` wait for it. The months are filled in until Muharram 1451 (May 2029).
Refusing a video on the phone page asks why. The reasons are in `refusals.json` and the makers read them: refused backgrounds and scenes are avoided, refused texts are shown to the writer as examples not to follow, and a Hadith refused for its voice gets a new recording.

Secrets needed: `BUFFER_QURAN_KEY`, `BUFFER_HADITH_KEY`, `ELEVEN_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT`.
