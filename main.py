# Dependencies to be pre-installed:
# - telethon: Telegram Library.
# - python-decouple: To load config vars from .env files or environment variables.

# GetRestrictedMessagesBot - Telegram Bot to copy messages from chats with forward restrictions.
# Author: @xditya @shabin-k

import asyncio
import logging
import os
import time

from decouple import config
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession
from telethon.tl.types import InputMessagesFilterPhotoVideo

# initializing logger
logging.basicConfig(
    level=logging.INFO, format="[%(levelname)s] %(asctime)s - %(message)s"
)
log = logging.getLogger("TelethonSnippets")

# fetching variales from env
try:
    API_ID = config("API_ID", cast=int)
    API_HASH = config("API_HASH")
    SESSION = config("SESSION")
    AUTHS = config("AUTHS")
    FROM_CHAT = config("FROM_CHAT", default="-1001489404978")
    #  FROM_CHAT = config("FROM_CHAT", default="-1003861216217")
    TO_CHAT = config("TO_CHAT", default="-5201734063")
    BATCH_SIZE = min(config("BATCH_SIZE", default=100, cast=int), 100)
except BaseException as ex:
    log.info(ex)

AUTH_USERS = [int(x) for x in AUTHS.split(" ")]

log.info("Connecting bot.")
try:
    client = TelegramClient(
        StringSession(SESSION), api_id=API_ID, api_hash=API_HASH
    ).start()
except BaseException as e:
    log.warning(e)
    exit(1)

# prime dialog cache so Telethon has access_hash for all joined chats
log.info("Loading dialogs...")
client.loop.run_until_complete(client.get_dialogs())


pending = {}  # user_id -> {"source": entity, "dest": entity, "total": int, "batches": int}


@client.on(events.NewMessage(from_users=AUTH_USERS, pattern="/dialogs"))
async def on_dialogs(event):
    lines = []
    async for d in client.iter_dialogs():
        lines.append(f"{d.id}\t{d.name}")
    out = "\n".join(lines[:200])
    await event.reply(f"Found {len(lines)} dialogs (showing first 200):\n\n{out}")


@client.on(events.NewMessage(from_users=AUTH_USERS, pattern="/forward"))
async def on_forward(event):
    try:
        source = await client.get_entity(int(FROM_CHAT))
        dest = await client.get_entity(int(TO_CHAT))
    except BaseException as e:
        return await event.reply(
            f"Couldn't resolve chats: {e}\n"
            "Make sure this account is a member of both, and open the chats once in Telegram."
        )

    total_media = (
        await client.get_messages(source, limit=0, filter=InputMessagesFilterPhotoVideo())
    ).total
    batches = (total_media + BATCH_SIZE - 1) // BATCH_SIZE

    pending[event.sender_id] = {
        "source": source,
        "dest": dest,
        "total": total_media,
        "batches": batches,
    }

    await event.reply(
        f"Ready to forward:\n"
        f"  From: {getattr(source, 'title', source.id)}\n"
        f"  To:   {getattr(dest, 'title', dest.id)}\n"
        f"  Media (photo/video): {total_media}\n"
        f"  Batches of {BATCH_SIZE}: {batches}\n\n"
        f"Send /confirm to start, or /cancel to abort."
    )


@client.on(events.NewMessage(from_users=AUTH_USERS, pattern="/cancel"))
async def on_cancel(event):
    if pending.pop(event.sender_id, None):
        await event.reply("Cancelled.")
    else:
        await event.reply("Nothing pending.")


@client.on(events.NewMessage(from_users=AUTH_USERS, pattern="/confirm"))
async def on_confirm(event):
    job = pending.pop(event.sender_id, None)
    if not job:
        return await event.reply("Nothing pending. Send /forward first.")

    source = job["source"]
    dest = job["dest"]
    total_batches = job["batches"]

    await event.reply(f"Starting forward of {job['total']} media in {total_batches} batches...")

    count = 0
    errors = 0
    batch_num = 0
    failed_batches = []  # list of (batch_num, [msg_ids], reason)

    async def flush(batch):
        nonlocal count, errors, batch_num
        if not batch:
            return
        batch_num += 1
        ids = [m.id for m in batch]
        try:
            await client.forward_messages(dest, batch, drop_author=True)
            count += len(batch)
        except FloodWaitError as e:
            log.warning("FloodWait: sleeping %ss", e.seconds)
            await asyncio.sleep(e.seconds + 1)
            try:
                await client.forward_messages(dest, batch, drop_author=True)
                count += len(batch)
            except BaseException as ex:
                errors += len(batch)
                failed_batches.append((batch_num, ids, str(ex)))
                log.warning("Batch %s failed after flood wait: %s", batch_num, ex)
        except BaseException as ex:
            errors += len(batch)
            failed_batches.append((batch_num, ids, str(ex)))
            log.warning("Batch %s failed: %s", batch_num, ex)
        batches_left = total_batches - batch_num
        files_left = job["total"] - count - errors
        await event.reply(
            f"Batch {batch_num}/{total_batches} done ({len(batch)} msgs).\n"
            f"Forwarded: {count} | Errors: {errors}\n"
            f"Batches left: {batches_left} | Files left: {files_left}"
        )

    batch = []
    async for message in client.iter_messages(
        source, reverse=True, filter=InputMessagesFilterPhotoVideo()
    ):
        batch.append(message)
        if len(batch) >= BATCH_SIZE:
            await flush(batch)
            batch = []
            await asyncio.sleep(1)

    await flush(batch)

    # retry failed batches, message-by-message so one bad apple doesn't kill the whole batch
    retry_recovered = 0
    still_failed = []  # list of (msg_id, reason)
    if failed_batches:
        total_to_retry = sum(len(ids) for _, ids, _ in failed_batches)
        await event.reply(
            f"Retrying {total_to_retry} failed message(s) from {len(failed_batches)} batch(es)..."
        )
        for b_num, ids, _ in failed_batches:
            for mid in ids:
                try:
                    await client.forward_messages(dest, mid, source, drop_author=True)
                    retry_recovered += 1
                except FloodWaitError as e:
                    await asyncio.sleep(e.seconds + 1)
                    try:
                        await client.forward_messages(dest, mid, source, drop_author=True)
                        retry_recovered += 1
                    except BaseException as ex:
                        still_failed.append((mid, str(ex)))
                except BaseException as ex:
                    still_failed.append((mid, str(ex)))
                await asyncio.sleep(0.3)

    # write a log of anything still failed so user can retry later
    log_path = None
    if still_failed:
        project_dir = os.path.dirname(os.path.abspath(__file__))
        log_dir = os.path.join(project_dir, "failed")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, f"failed_{source.id}_{int(time.time())}.txt")
        with open(log_path, "w") as f:
            f.write(f"source={source.id} dest={dest.id}\n")
            for mid, reason in still_failed:
                f.write(f"{mid}\t{reason}\n")

    final = (
        f"All done.\n"
        f"Forwarded on first pass: {count}\n"
        f"Recovered on retry: {retry_recovered}\n"
        f"Still failed: {len(still_failed)}"
    )
    if log_path:
        final += f"\nFailed IDs saved to: {log_path}"
    await event.reply(final)


ubot_self = client.loop.run_until_complete(client.get_me())
log.info(
    "\nClient has started as %d.\n\nJoin @codexbotz [ https://t.me/codexbotz ] for more cool bots :)",
    ubot_self.id,
)
client.run_until_disconnected()
