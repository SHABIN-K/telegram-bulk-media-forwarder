# Telegram Bulk Media Forwarder

A self-hosted Telegram userbot that forwards all photo and video messages from one chat to another, in batches, with progress updates and automatic retry for failures.

The session account must already be a member of both chats.

## What it does

- Scans a source chat (channel, supergroup, or basic group) for all photo/video messages.
- Forwards them into a destination chat, oldest first, preserving album groupings.

## Commands

All commands are sent via DM to the logged-in account (from a user ID listed in `AUTHS`).

| Command | What it does |
|---|---|
| `/forward` | Resolves source + destination, counts media, replies with a preview. Does not start forwarding. |
| `/confirm` | Starts forwarding based on the most recent `/forward` preview. |
| `/cancel` | Discards the pending `/forward` job. |
| `/dialogs` | Lists every chat the session account can see, with IDs. Useful for finding `FROM_CHAT` / `TO_CHAT` values. |


## Environment variables

Create a `.env` file in the project root:

```env
API_ID=123456
API_HASH=your_api_hash_here
SESSION=your_telethon_string_session
AUTHS=123456789 987654321
FROM_CHAT=-1001234567890
TO_CHAT=-1009876543210
BATCH_SIZE=100
```

| Variable | Purpose |
|---|---|
| `API_ID` | From [my.telegram.org](https://my.telegram.org). |
| `API_HASH` | From [my.telegram.org](https://my.telegram.org). |
| `SESSION` | Telethon `StringSession`. Generate with `python sessiongen.py`. |
| `AUTHS` | Space-separated Telegram user IDs allowed to command the bot. |
| `FROM_CHAT` | Source chat ID. |
| `TO_CHAT` | Destination chat ID. |
| `BATCH_SIZE` | Optional. Messages per forward call. Capped to 100 (Telegram limit). |


## Setup

```shell
git clone <this-repo>
cd GetRestrictedMessages
pip3 install -r requirements.txt
python3 sessiongen.py          # one-time, to get SESSION
# create .env with the values above
python3 main.py
```

The bot loads all your dialogs on startup so Telethon can resolve any chat you're a member of.

## Behavior notes

- **Sequential batches** — each batch fully completes before the next starts. No parallel forwards.
- **Flood waits** — `FloodWaitError` triggers a sleep for the requested duration plus 1 second, then one retry of the same batch.
- **Retry pass** — after the main loop, any batch that failed is retried message-by-message, so a single bad message doesn't tank a whole batch.
- **Failure log** — messages that fail both passes are appended to `failed/failed_<source_id>_<timestamp>.txt`.
- **State is in-memory** — a pending `/forward` job is lost if the bot restarts. Just run `/forward` again.

## Limitations

- Source chats with `noforwards=True` (protected content) will fail every time — Telegram-side restriction.
- Only forwards photos and videos. Documents, audio, voice, stickers, and text are skipped.


## License

[GNU AFFERO GENERAL PUBLIC LICENSE](./LICENSE)

Originally forked from [@xditya/GetRestrictedMessages](https://github.com/xditya/GetRestrictedMessages).
