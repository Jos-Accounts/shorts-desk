# Shorts Desk

Makes short videos with Quran recitations and authentic hadiths, and posts one a day through Buffer.

- `phone/` the app (GitHub Pages). Its buttons need the owner's GitHub key.
- `make-quran.yml`, `make-hadith.yml` make new videos; they wait for approval.
- `post.yml`, `hadith-buffer.yml` queue the approved videos.
- `phone-data.yml` pictures, follower numbers and the post check for the app.

Secrets needed: `BUFFER_API_KEY`, `BUFFER_API_KEY_HADITH`, `ELEVENLABS_API_KEY`.
