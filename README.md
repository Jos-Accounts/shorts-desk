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

Secrets needed: `BUFFER_QURAN_KEY`, `BUFFER_HADITH_KEY`, `ELEVEN_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT`.
