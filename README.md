# Telegram Multi-Channel Video Manager + Quality Post + File Store

Python 3.11 · aiogram 3.13 · SQLite · Render-ready.

This project keeps the existing Video Manager, Batch Publisher, caption templates, scheduled publishing, channel library and progress cards. It adds two independent modules:

- **Quality Post** — groups 480p / 720p / 1080p / 2160p versions of an episode into one channel post with locked/ready buttons, a progress count, preview, one-use poster and Finish action.
- **File Store** — saves files in a private DB channel, creates bot deep links, supports configurable messages and buttons, force-subscribe, protect-content, download limits, link expiry, persistent auto-delete, user management, broadcast and statistics.

## 1. Setup

1. Create a bot with @BotFather and copy its token.
2. Get your numeric Telegram user ID.
3. Add the bot as administrator to your publishing channel(s), with **Post Messages**. Enable **Delete Messages** if you want the old progress cards to be deleted on completion.
4. Create a separate **private channel** for File Store. Add the bot as administrator with **Post Messages** and **Delete Messages**.
5. Copy the private channel ID (usually begins with `-100`).

## 2. Deploy

- Build command: `pip install -r requirements.txt`
- Start command: `python bot.py`
- Set environment variables:
  - `BOT_TOKEN`
  - `OWNER_ID`
  - `PYTHON_VERSION=3.11.9`
  - `TIMEZONE=Asia/Kolkata`
  - `DB_PATH=data/bot.db`
  - `BACKUP_HOURS=6`

For persistent SQLite storage on Render, attach a persistent disk and set `DB_PATH` to a path on that disk, e.g. `/var/data/bot.db`. Without a persistent disk, use the built-in backup/restore feature because free ephemeral storage can be lost on redeploy.

## Deploy troubleshooting and reply test

- The Render service must be a **Web Service** using the included `render.yaml` (not a static site).
- Required environment variables are `BOT_TOKEN` (from BotFather) and `OWNER_ID` (your numeric Telegram user ID). Do not include `@` in OWNER_ID.
- Use exactly `pip install -r requirements.txt` as the build command and `python bot.py` as the start command.
- Keep only **one running instance** of this bot token. Two instances polling the same token can cause Telegram `Conflict: terminated by other getUpdates request` errors.
- After startup, the owner receives an online message. Send `/ping`; the bot should reply `Bot is online and responding.`
- If it still does not reply, open Render → service → Logs and share the first red traceback/error. Do not share your bot token or `.env` file.

## 3. First-time File Store setup

1. Open `/menu` and tap **File Store Admin Panel**, or send `/filestore` directly to the bot.
2. Select **Set DB Channel** and send the private channel ID.
3. Use **Message Customizer** to edit all File Store messages. Telegram HTML is supported.
4. Use **Button Customizer** to change button labels, quality labels, custom URL buttons and button row width.
5. Use **File Settings** to set auto-delete minutes, link expiry minutes, download limit, protect content and force-subscribe.
6. Use **Force-Subscribe Channels** to add channels in the format `chat_id | title | join_url`.
7. Use **Upload File** to store a file and generate its deep link.

A value of `0` disables auto-delete, link expiry or download limits. The auto-delete schedule is stored in SQLite and resumes after restart.

## 4. Quality Post

1. Add the bot as admin to the destination channel and set a default publishing channel in the old Video Manager.
2. In File Store Control Panel → File Settings, set **Quality Post Auto Mode** to `1`.
3. Optionally use **Save Next Poster** and send a poster photo. It will be used once, on the next new episode post.
4. Send each quality video to the bot with metadata in its caption or filename, for example:

   `[S01] [EP-58] Apothecary Diaries [480p] [SUB]`

5. The bot stores each quality in the private DB channel, updates the episode post and unlocks its download button.
6. Use **Preview** to receive a private preview, or **Finish** to remove qualities that were not uploaded.

Supported quality labels: `480p`, `720p`, `1080p`, `2160p`. Season and episode markers such as `S01`, `Season 1`, `EP-58`, `Episode 58` and `E58` are recognized. Audio labels `SUB` and `DUB` are recognized. If metadata is not detected, the video continues through the original Video Manager flow.

**Auto Mode defaults to OFF** so existing video handling is not silently changed. Turn it ON only after configuring the DB channel and default publishing channel.

## 5. Existing Video Manager

The original multi-channel publishing, batch handling, caption manager, scheduled posts, channel library, progress service, statistics and backup/restore are retained. The source tree is arranged into the Python packages expected by the original imports (`handlers/`, `keyboards/`, `services/`, `utils/`).

## 6. Local run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit BOT_TOKEN and OWNER_ID in .env
python bot.py
```

## Important notes

- File Store deep links use the bot's `/start file_<token>` payload. Users must be able to open the bot.
- Force-subscribe checks work best when the bot is also an administrator in the required channels.
- The quality progress count reflects the number of successfully stored quality versions (not a byte-level upload percentage; Telegram's `copyMessage` does not expose transfer progress).
- Keep the bot token private. Never commit `.env` or the SQLite database to a public repository.

## Template-based Quality Post workflow

1. Add the bot as an administrator in the publishing channel and private File Store DB channel. Set the publishing channel as the default channel.
2. Open **File Store** in the bot's admin panel and press **Save Channel Post Template**.
3. Forward (or copy and send) the designed post from your channel to the bot. The bot saves that message as the active reusable template.
4. Turn **Quality Post Auto Mode** ON in File Store settings.
5. Send each episode video to the bot in private chat with anime name, season, episode, quality and SUB/DUB in its caption or filename. Example: `[S01] [EP-58] Apothecary Diaries [480p] [SUB]`.
6. The bot stores the video in the private DB channel, creates a fresh copy of the saved template in the publishing channel for that episode, runs the channel progress card underneath it, and adds the quality's File Store button when processing completes. Send the remaining qualities with the same episode metadata; they are added to that same episode post.
7. Use **Finish** under the post when no more qualities will be added. Unavailable quality buttons are removed.

The saved template is retained in the bot database and reused for future episodes. Each episode is published as a new channel post; existing episode posts are not edited or overwritten. The legacy Video Manager remains available when Quality Post Auto Mode is OFF or the video caption/filename does not match the quality + episode pattern.

### Quality Post progress-card behavior

After a quality file finishes its progress sequence, the bot attempts to delete only the temporary progress message from the target channel. The episode post and its quality buttons/File Store links remain. The bot needs Telegram permission to delete its own channel messages; if deletion is denied, the progress message may remain, but publishing continues.

