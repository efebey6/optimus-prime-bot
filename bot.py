import asyncio
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
import random
import sqlite3
import sys
from threading import Thread
import time

import discord
import speedtest
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("optimus-prime-bot")

TOKEN = os.getenv("DISCORD_TOKEN")
STARTED_AT = time.monotonic()
SLASH_COMMANDS_SYNCED = False
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
PUBLIC_COMMANDS = {"xp", "siralamaxp", "yardim", "yazitura", "ilk10"}


class OptimusCommandTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await bot_command_access_check(interaction)


bot = commands.Bot(command_prefix="!", intents=intents, tree_cls=OptimusCommandTree)
PENDING_COIN_GAMES: dict[int, dict[str, int | str]] = {}
RECENT_CONVERSATIONS = defaultdict(lambda: deque(maxlen=12))
SHIP_COOLDOWNS: dict[tuple[int, int, int], float] = {}
TEMP_BAN_TASKS: dict[tuple[int, int], asyncio.Task] = {}
TEMP_BANS_RESTORED = False
ACTIVE_GIVEAWAYS: dict[tuple[int, int], dict] = {}
LAST_GIVEAWAYS: dict[tuple[int, int], dict] = {}
GIVEAWAY_TASKS: dict[tuple[int, int], asyncio.Task] = {}
XP_PER_MESSAGE = 17
XP_DB_PATH = os.getenv("XP_DB_PATH", "xp.sqlite3")
XP_ROLE_TIERS = (
    (2_500, "Sohbet 5+"),
    (8_500, "Sohbet 10+"),
    (25_000, "Sohbet 20+"),
    (45_000, "📶 Sohbet 25+"),
    (200_000, "⚔️ Sohbet 60+"),
    (550_000, "⚡ Sohbet 100+"),
    (1_200_000, "🔥 Sohbet 150+"),
    (2_200_000, "🌌 Sohbet 200+"),
    (3_500_000, "🏆 Sohbet Patronu"),
)
XP_ROLE_NAMES = {name for _, name in XP_ROLE_TIERS}
PRIMUS_ROLE = "👑 primus"
FULL_BOT_ACCESS_ROLES = {
    PRIMUS_ROLE,
    "🔱 lord megatron",
    "💠 ultra magnus",
    "🧨 ironhide",
    "🎧 jazz",
}
MODERATOR_CANDIDATE_ROLES = {
    "prime adayı",
    "moderatör adayı",
}
MODERATOR_PERMISSIONS = {
    "moderate_members",
    "ban_members",
    "kick_members",
    "manage_messages",
    "manage_channels",
}
MODERATOR_PLUS_PERMISSIONS = MODERATOR_PERMISSIONS | {"manage_guild"}
_NO_LOCK_STATE = object()


async def bot_command_access_check(interaction: discord.Interaction) -> bool:
    command = interaction.command
    command_name = command.qualified_name.split()[0] if command is not None else ""
    if command_name in PUBLIC_COMMANDS:
        return True

    user = interaction.user
    if (
        interaction.guild is not None
        and isinstance(user, discord.Member)
        and user.guild_permissions.administrator
    ):
        return True

    raise app_commands.CheckFailure(
        "Bu bot komutunu yalnızca Administrator yetkisine sahip kişiler kullanabilir."
    )


def init_xp_db() -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_xp (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                xp INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS temporary_bans (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                unban_at REAL NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS channel_lock_states (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER PRIMARY KEY,
                previous_send_messages INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS giveaway_entries (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (message_id, user_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS xp_disabled_users (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        connection.commit()


def change_xp(guild_id: int, user_id: int, amount: int) -> int:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "INSERT INTO user_xp (guild_id, user_id, xp) VALUES (?, ?, MAX(0, ?)) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp = MAX(0, user_xp.xp + excluded.xp)",
            (guild_id, user_id, amount),
        )
        row = connection.execute(
            "SELECT xp FROM user_xp WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()
    return int(row[0]) if row else 0


def set_user_xp(guild_id: int, user_id: int, xp: int) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "INSERT INTO user_xp (guild_id, user_id, xp) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp = excluded.xp",
            (guild_id, user_id, max(0, xp)),
        )
        connection.commit()


def get_user_xp(guild_id: int, user_id: int) -> int:
    with sqlite3.connect(XP_DB_PATH) as connection:
        row = connection.execute(
            "SELECT xp FROM user_xp WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()
    return int(row[0]) if row else 0


def is_xp_disabled(guild_id: int, user_id: int) -> bool:
    with sqlite3.connect(XP_DB_PATH) as connection:
        row = connection.execute(
            "SELECT 1 FROM xp_disabled_users WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()
    return row is not None


def set_xp_disabled(guild_id: int, user_id: int, disabled: bool) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        if disabled:
            connection.execute(
                "INSERT OR IGNORE INTO xp_disabled_users (guild_id, user_id) VALUES (?, ?)",
                (guild_id, user_id),
            )
        else:
            connection.execute(
                "DELETE FROM xp_disabled_users WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
        connection.commit()


def get_xp_leaderboard(guild_id: int, limit: int = 10) -> list[tuple[int, int]]:
    with sqlite3.connect(XP_DB_PATH) as connection:
        rows = connection.execute(
            "SELECT user_id, xp FROM user_xp WHERE guild_id = ? AND xp > 0 "
            "ORDER BY xp DESC, user_id ASC LIMIT ?",
            (guild_id, limit),
        ).fetchall()
    return [(int(user_id), int(xp)) for user_id, xp in rows]


def save_temporary_ban(guild_id: int, user_id: int, unban_at: float) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "INSERT INTO temporary_bans (guild_id, user_id, unban_at) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET unban_at = excluded.unban_at",
            (guild_id, user_id, unban_at),
        )
        connection.commit()


def remove_temporary_ban(guild_id: int, user_id: int) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "DELETE FROM temporary_bans WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        connection.commit()


def save_channel_lock_state(guild_id: int, channel_id: int, previous_send_messages: bool | None) -> None:
    encoded = -1 if previous_send_messages is None else int(previous_send_messages)
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO channel_lock_states (guild_id, channel_id, previous_send_messages) VALUES (?, ?, ?)",
            (guild_id, channel_id, encoded),
        )
        connection.commit()


def get_channel_lock_state(channel_id: int) -> bool | None | object:
    with sqlite3.connect(XP_DB_PATH) as connection:
        row = connection.execute(
            "SELECT previous_send_messages FROM channel_lock_states WHERE channel_id = ?",
            (channel_id,),
        ).fetchone()
    if row is None:
        return _NO_LOCK_STATE
    return None if row[0] == -1 else bool(row[0])


def remove_channel_lock_state(channel_id: int) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute("DELETE FROM channel_lock_states WHERE channel_id = ?", (channel_id,))
        connection.commit()


def save_giveaway_entry(guild_id: int, channel_id: int, message_id: int, user_id: int) -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO giveaway_entries (guild_id, channel_id, message_id, user_id) VALUES (?, ?, ?, ?)",
            (guild_id, channel_id, message_id, user_id),
        )
        connection.commit()


def get_giveaway_entries(message_id: int) -> set[int]:
    with sqlite3.connect(XP_DB_PATH) as connection:
        rows = connection.execute(
            "SELECT user_id FROM giveaway_entries WHERE message_id = ?",
            (message_id,),
        ).fetchall()
    return {int(row[0]) for row in rows}


async def unban_after_delay(guild_id: int, user_id: int, unban_at: float) -> None:
    task_key = (guild_id, user_id)
    try:
        await asyncio.sleep(max(0, unban_at - time.time()))
        guild = bot.get_guild(guild_id)
        if guild is not None:
            try:
                await guild.unban(discord.Object(id=user_id), reason="Süreli yasaklama süresi doldu")
            except discord.NotFound:
                pass
            except discord.HTTPException:
                logger.exception("Süreli yasaklama kaldırılırken Discord hatası")
        remove_temporary_ban(guild_id, user_id)
    except asyncio.CancelledError:
        raise
    finally:
        TEMP_BAN_TASKS.pop(task_key, None)


def schedule_temporary_unban(guild_id: int, user_id: int, unban_at: float) -> None:
    task_key = (guild_id, user_id)
    old_task = TEMP_BAN_TASKS.get(task_key)
    if old_task is not None:
        old_task.cancel()
    TEMP_BAN_TASKS[task_key] = asyncio.create_task(unban_after_delay(guild_id, user_id, unban_at))


async def restore_temporary_bans() -> None:
    with sqlite3.connect(XP_DB_PATH) as connection:
        rows = connection.execute("SELECT guild_id, user_id, unban_at FROM temporary_bans").fetchall()
    for guild_id, user_id, unban_at in rows:
        schedule_temporary_unban(int(guild_id), int(user_id), float(unban_at))


def highest_xp_role_name(xp: int) -> str | None:
    current = None
    for required_xp, role_name in XP_ROLE_TIERS:
        if xp >= required_xp:
            current = role_name
        else:
            break
    return current


def is_xp_role_name(role_name: str, tier_name: str) -> bool:
    normalized = role_name.casefold().strip()
    target = tier_name.casefold().strip()
    return normalized in {target, f"{target} rolü"}


def has_primus_role(member: discord.Member) -> bool:
    return has_named_role(member, PRIMUS_ROLE)


def has_named_role(member: discord.Member, role_name: str) -> bool:
    target = role_name.casefold().strip()
    return any(role.name.casefold().strip().endswith(target) for role in member.roles)


def has_full_bot_access(member: discord.Member) -> bool:
    return any(has_named_role(member, role_name) for role_name in FULL_BOT_ACCESS_ROLES)


def has_moderator_candidate_role(member: discord.Member) -> bool:
    return any(has_named_role(member, role_name) for role_name in MODERATOR_CANDIDATE_ROLES)


def has_moderator_role(member: discord.Member) -> bool:
    return has_named_role(member, "moderatör")


async def clear_member_xp_roles(member: discord.Member) -> None:
    xp_roles = [
        role for role in member.roles
        if any(is_xp_role_name(role.name, tier_name) for tier_name in XP_ROLE_NAMES)
    ]
    if not xp_roles:
        return
    try:
        await member.remove_roles(*xp_roles, reason="Kullanıcının XP'si sıfırlandı")
    except discord.Forbidden:
        logger.warning("XP rolleri kaldırılamadı; bot rol hiyerarşisini kontrol edin.")
    except discord.HTTPException:
        logger.exception("XP rolleri kaldırılırken Discord hatası")


async def update_xp_role(member: discord.Member, xp: int) -> None:
    if has_primus_role(member):
        return
    target_name = highest_xp_role_name(xp)
    previous_name = next(
        (
            tier_name
            for _, tier_name in reversed(XP_ROLE_TIERS)
            if any(is_xp_role_name(role.name, tier_name) for role in member.roles)
        ),
        None,
    )
    current_xp_roles = [
        role for role in member.roles
        if any(is_xp_role_name(role.name, tier_name) for tier_name in XP_ROLE_NAMES)
    ]
    target_role = next(
        (
            role for role in member.guild.roles
            if target_name and is_xp_role_name(role.name, target_name)
        ),
        None,
    )

    if target_name and target_role is None:
        try:
            target_role = await member.guild.create_role(name=target_name, reason="XP seviyesi rolü oluşturuluyor")
        except discord.Forbidden:
            logger.warning("XP rolü oluşturulamadı; botun Rolleri Yönet yetkisi yok: %s", target_name)
            return
        except discord.HTTPException:
            logger.exception("XP rolü oluşturulurken Discord hatası: %s", target_name)
            return

    roles_to_remove = [role for role in current_xp_roles if role != target_role]
    role_was_added = False
    if target_role is not None and target_role not in member.roles:
        try:
            await member.add_roles(target_role, reason="XP seviyesi ödülü")
            role_was_added = True
        except discord.Forbidden:
            logger.warning("XP rolü verilemedi; bot rol hiyerarşisini veya yetkilerini kontrol edin.")
            return
        except discord.HTTPException:
            logger.exception("XP rolü verilirken Discord hatası")
            return
    if roles_to_remove:
        try:
            await member.remove_roles(*roles_to_remove, reason="Daha yüksek XP rolüne geçildi")
        except discord.Forbidden:
            logger.warning("Eski XP rolleri kaldırılamadı; bot rol hiyerarşisini kontrol edin.")
        except discord.HTTPException:
            logger.exception("Eski XP rolleri kaldırılırken Discord hatası")

    if role_was_added and previous_name != target_name:
        level_channel = discord.utils.find(
            lambda channel: isinstance(channel, discord.TextChannel) and channel.name.casefold() == "seviye-log",
            member.guild.text_channels,
        )
        if level_channel is not None:
            try:
                await level_channel.send(f"🎉 {member.mention} **{target_name}** seviyesine ulaştı!")
            except discord.Forbidden:
                logger.warning("XP seviye bildirimi gönderilemedi: #seviye-log")
            except discord.HTTPException:
                logger.exception("XP seviye bildirimi gönderilirken Discord hatası")


class HealthRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = "Optimus Prime Aktif!".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string: str, *args):
        logger.info("HTTP health check: " + format_string, *args)


def start_http_server() -> ThreadingHTTPServer:
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthRequestHandler)
    thread = Thread(target=server.serve_forever, name="health-http-server", daemon=True)
    thread.start()
    logger.info("HTTP sağlık sunucusu 0.0.0.0:%s adresinde dinliyor", port)
    return server


def measure_internet_speed() -> dict[str, float]:
    """Run a blocking Speedtest.net measurement; call this from a worker thread."""
    tester = speedtest.Speedtest()
    server = tester.get_best_server()
    download_mbps = tester.download() / 1_000_000
    upload_mbps = tester.upload() / 1_000_000
    return {
        "download_mbps": download_mbps,
        "upload_mbps": upload_mbps,
        "server_ping_ms": float(tester.results.ping),
        "server": str(server.get("sponsor", "Bilinmeyen")),
    }


@bot.event
async def on_ready():
    global SLASH_COMMANDS_SYNCED, TEMP_BANS_RESTORED
    logger.info("Bot hazır: %s (%s)", bot.user, bot.user.id if bot.user else "?")
    if not SLASH_COMMANDS_SYNCED:
        try:
            failed_guild_syncs = []
            for guild in bot.guilds:
                try:
                    # Eski sunucuya özel kopyaları kaldır. Komutlar aşağıda
                    # yalnızca global olarak yayımlanacak; böylece çift görünmez.
                    bot.tree.clear_commands(guild=guild)
                    await bot.tree.sync(guild=guild)
                    logger.info("Eski sunucuya özel slash komutları temizlendi: %s (%s)", guild.name, guild.id)
                except discord.HTTPException:
                    failed_guild_syncs.append(guild.id)
                    logger.exception("Sunucuya özel slash komutları temizlenemedi: %s (%s)", guild.name, guild.id)

            synced = await bot.tree.sync()
            synced_names = ", ".join(f"/{command.name}" for command in synced)
            logger.info("Global slash komutları yayımlandı: %s komut (%s)", len(synced), synced_names)
            SLASH_COMMANDS_SYNCED = not failed_guild_syncs
            if failed_guild_syncs:
                logger.error("Temizlenemeyen sunucu sayısı: %s; yeniden denenecek.", len(set(failed_guild_syncs)))
        except discord.HTTPException:
            logger.exception("Slash komutları Discord'da silinip yeniden yayımlanamadı")
    if not TEMP_BANS_RESTORED:
        await restore_temporary_bans()
        TEMP_BANS_RESTORED = True


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    logger.error(
        "Slash komut hatası: %s",
        error,
        exc_info=(type(error), error, error.__traceback__),
    )
    message = (
        str(error)
        if isinstance(error, app_commands.CheckFailure) and str(error)
        else "Komut çalışırken bir hata oluştu. Bot loglarını kontrol edin."
    )
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        logger.exception("Slash komut hata mesajı gönderilemedi")


def ship_embed(first: discord.Member, second: discord.Member, automatic: bool = False) -> discord.Embed:
    pair = tuple(sorted((first.id, second.id)))
    today = datetime.now(timezone.utc).date().isoformat()
    rng = random.Random(f"{pair[0]}:{pair[1]}:{today}")
    percentage = rng.randint(0, 100)
    if percentage >= 90:
        verdict = "Destansı bir uyum! Düğün davetiyesi bekliyoruz."
    elif percentage >= 70:
        verdict = "Aralarında güçlü bir elektrik var."
    elif percentage >= 40:
        verdict = "Bir şansları olabilir; biraz daha konuşsunlar."
    else:
        verdict = "Uyum düşük ama arkadaşlık her zaman mümkün."

    hearts = "❤️" * max(1, min(5, percentage // 20 + 1))
    title = "Otomatik Ship Alarmı!" if automatic else "Aşk Ship Sonucu"
    embed = discord.Embed(
        title=title,
        description=f"{first.mention} ile {second.mention} arasındaki Aşk {hearts}",
        color=discord.Color.from_rgb(255, 105, 180),
    )
    embed.add_field(name="Uyum oranı", value=f"**%{percentage}**", inline=True)
    embed.add_field(name="Yorum", value=verdict, inline=True)
    embed.add_field(name=first.display_name, value=f"ID: `{first.id}`\n[Profil fotoğrafı]({first.display_avatar.url})", inline=True)
    embed.add_field(name=second.display_name, value=f"ID: `{second.id}`\n[Profil fotoğrafı]({second.display_avatar.url})", inline=True)
    embed.set_thumbnail(url=first.display_avatar.url)
    embed.set_image(url=second.display_avatar.url)
    embed.set_footer(text="Tamamen şaka amaçlı, gerçek bir ölçüm değildir.")
    return embed


async def maybe_auto_ship(message: discord.Message) -> None:
    if message.guild is None or message.author.bot:
        return

    key = (message.guild.id, message.channel.id)
    now = time.monotonic()
    history = RECENT_CONVERSATIONS[key]
    while history and now - history[0][1] > 90:
        history.popleft()
    history.append((message.author.id, now))

    recent = list(history)[-6:]
    user_ids = {user_id for user_id, _ in recent}
    if len(recent) < 4 or len(user_ids) != 2:
        return
    counts = {user_id: sum(item[0] == user_id for item in recent) for user_id in user_ids}
    if min(counts.values()) < 2:
        return

    first_id, second_id = sorted(user_ids)
    cooldown_key = (message.guild.id, first_id, second_id)
    if now - SHIP_COOLDOWNS.get(cooldown_key, 0) < 1800:
        return
    first = message.guild.get_member(first_id)
    second = message.guild.get_member(second_id)
    if first is None or second is None:
        return

    SHIP_COOLDOWNS[cooldown_key] = now
    history.clear()
    await message.channel.send(embed=ship_embed(first, second, automatic=True))


def format_duration(total_seconds: int) -> str:
    days, remainder = divmod(max(total_seconds, 0), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days} gün")
    if hours or days:
        parts.append(f"{hours} saat")
    if minutes or hours or days:
        parts.append(f"{minutes} dakika")
    parts.append(f"{seconds} saniye")
    return ", ".join(parts)


class GiveawayView(discord.ui.View):
    def __init__(self, duration_seconds: int):
        super().__init__(timeout=duration_seconds)
        self.participants: set[int] = set()
        self.participant_members: dict[int, discord.Member] = {}

    @discord.ui.button(label="Çekilişe Katıl", style=discord.ButtonStyle.green, emoji="🎉")
    async def join_giveaway(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.bot:
            await interaction.response.send_message("Botlar çekilişe katılamaz.", ephemeral=True)
            return
        if interaction.user.id in self.participants:
            await interaction.response.send_message("Bu çekilişe zaten katıldın.", ephemeral=True)
            return
        self.participants.add(interaction.user.id)
        if isinstance(interaction.user, discord.Member):
            self.participant_members[interaction.user.id] = interaction.user
        if interaction.guild is not None and interaction.channel is not None and interaction.message is not None:
            save_giveaway_entry(
                interaction.guild.id,
                interaction.channel.id,
                interaction.message.id,
                interaction.user.id,
            )
        await interaction.response.send_message("Çekilişe katıldın. Bol şans!", ephemeral=True)


def disable_view_items(view: discord.ui.View) -> None:
    for item in view.children:
        if hasattr(item, "disabled"):
            item.disabled = True


async def resolve_guild_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    member = guild.get_member(user_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(user_id)
    except (discord.NotFound, discord.HTTPException):
        return None


class VoteView(discord.ui.View):
    def __init__(self, duration_seconds: int):
        super().__init__(timeout=duration_seconds)
        self.approvers: set[int] = set()
        self.rejecters: set[int] = set()

    async def register_vote(self, interaction: discord.Interaction, approve: bool) -> None:
        self.approvers.discard(interaction.user.id)
        self.rejecters.discard(interaction.user.id)
        (self.approvers if approve else self.rejecters).add(interaction.user.id)
        choice = "Onay" if approve else "Red"
        await interaction.response.send_message(f"Oyun kaydedildi: **{choice}**", ephemeral=True)

    @discord.ui.button(label="Onay!", style=discord.ButtonStyle.green, emoji="✅")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.register_vote(interaction, True)

    @discord.ui.button(label="Red!", style=discord.ButtonStyle.red, emoji="❌")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.register_vote(interaction, False)


async def award_giveaway_prize(record: dict, winner: discord.Member) -> str:
    if record["kind"] == "xp":
        total_xp = change_xp(winner.guild.id, winner.id, record["xp_amount"])
        await update_xp_role(winner, total_xp)
        return f"**{record['xp_amount']:,} XP** kazandı. Yeni toplamı: **{total_xp:,} XP**".replace(",", ".")

    role_name = "🔥 Prime Adayı"
    role = discord.utils.get(winner.guild.roles, name=role_name)
    if role is None:
        return f"`{role_name}` rolü sunucuda bulunamadı; yeni rol oluşturulmadı."
    try:
        await winner.add_roles(role, reason="Prime Adayı çekiliş ödülü")
        return "**Prime Adayı** rolünü kazandı."
    except discord.Forbidden:
        return "Prime Adayı rolü verilemedi; bot rolünün rol hiyerarşisini kontrol edin."
    except discord.HTTPException:
        return "Prime Adayı rolü verilirken Discord hatası oluştu."


async def finish_giveaway(record: dict, message: discord.Message, view: GiveawayView) -> None:
    key = (record["guild_id"], record["channel_id"])
    try:
        await asyncio.sleep(record["duration_seconds"])
        disable_view_items(view)
        guild = message.guild
        participant_ids = set(view.participants) | get_giveaway_entries(message.id)
        candidates = list(view.participant_members.values())
        if guild is not None:
            for user_id in participant_ids:
                member = await resolve_guild_member(guild, user_id)
                if member is not None and member.id not in {candidate.id for candidate in candidates}:
                    candidates.append(member)
        candidates = [member for member in candidates if member is not None and not member.bot]
        record["participants"] = {member.id for member in candidates}
        record["ended"] = True
        ACTIVE_GIVEAWAYS.pop(key, None)
        LAST_GIVEAWAYS[key] = record

        if not candidates:
            await message.channel.send("Çekiliş sona erdi; katılan olmadığı için kazanan çıkmadı.")
        else:
            winner = random.choice(candidates)
            try:
                prize_text = await award_giveaway_prize(record, winner)
            except Exception:
                logger.exception("Çekiliş ödülü verilirken beklenmeyen hata")
                prize_text = "Ödül verilirken beklenmeyen bir hata oluştu; bot yetkilerini kontrol edin."
            record["last_winner_id"] = winner.id
            await message.channel.send(
                f"🎉 Tebrikler {winner.mention}! Çekilişi kazandınız.\n"
                f"Ödülünüz: {prize_text}"
            )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Çekiliş sonuçlandırılırken beklenmeyen hata")
        if message.guild is not None:
            await message.channel.send("Çekiliş sonucu oluşturulurken bir hata oluştu; bot loglarını kontrol edin.")
    finally:
        GIVEAWAY_TASKS.pop(key, None)


async def finish_vote(message: discord.Message, view: VoteView, duration_seconds: int) -> None:
    await asyncio.sleep(duration_seconds)
    view.disable_all_items()
    total = len(view.approvers) + len(view.rejecters)
    result = "Onay kazandı!" if len(view.approvers) > len(view.rejecters) else "Red kazandı!" if len(view.rejecters) > len(view.approvers) else "Oylama berabere kaldı."
    embed = discord.Embed(
        title="Oylama Sona Erdi",
        description=result,
        color=discord.Color.green() if len(view.approvers) > len(view.rejecters) else discord.Color.red(),
    )
    embed.add_field(name="Onay", value=str(len(view.approvers)), inline=True)
    embed.add_field(name="Red", value=str(len(view.rejecters)), inline=True)
    embed.add_field(name="Toplam oy", value=str(total), inline=True)
    await message.edit(embed=embed, view=view)


@bot.tree.command(name="botbilgi", description="Botun kimlik, çalışma ve teknik bilgilerini gösterir.")
async def botbilgi(interaction: discord.Interaction):
    user = bot.user
    if user is None:
        await interaction.response.send_message("Bot bilgileri şu anda alınamıyor.", ephemeral=True)
        return

    now = discord.utils.utcnow()
    uptime = format_duration(int(time.monotonic() - STARTED_AT))
    gateway_latency = f"{bot.latency * 1000:.0f} ms" if bot.latency is not None else "Ölçülemedi"
    slash_commands = bot.tree.get_commands()
    prefix_commands = bot.commands
    embed = discord.Embed(
        title="Optimus Prime Bot — Bilgiler",
        color=discord.Color.blurple(),
        timestamp=now,
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="Bot adı", value=f"{user} ({user.mention})", inline=False)
    embed.add_field(name="Bot ID", value=f"`{user.id}`", inline=True)
    embed.add_field(name="Oluşturulma tarihi", value=f"<t:{int(user.created_at.timestamp())}:F>", inline=True)
    embed.add_field(name="Sunucu sayısı", value=str(len(bot.guilds)), inline=True)
    embed.add_field(name="Çalışma süresi", value=uptime, inline=True)
    embed.add_field(name="Discord gecikmesi", value=gateway_latency, inline=True)
    embed.add_field(name="Python", value=sys.version.split()[0], inline=True)
    embed.add_field(name="discord.py", value=discord.__version__, inline=True)
    embed.add_field(
        name="Komut sayısı",
        value=f"{len(slash_commands)} slash • {len(prefix_commands)} prefix",
        inline=True,
    )
    embed.set_footer(text=f"İstenen: {interaction.user}")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="yardim", description="Yardım merkezinin mevcut durumunu bildirir.")
async def yardim(interaction: discord.Interaction):
    await interaction.response.send_message(
        "Yardım sistemi henüz tamamlanmadı. Bu yüzden yetkililere ulaşın."
    )


@bot.tree.command(name="komutlar", description="Botta kullanılabilen tüm komutları listeler.")
async def komutlar(interaction: discord.Interaction):
    prefix_lines = [
        f"`!{command.name}` — {command.help or 'Açıklama eklenmemiş.'}"
        for command in sorted(bot.commands, key=lambda item: item.name)
        if not command.hidden
    ]
    slash_lines = []
    for command in sorted(bot.tree.get_commands(), key=lambda item: item.name):
        localized_name = (command.name_localizations or {}).get(discord.Locale.turkish, command.name)
        slash_lines.append(f"`/{localized_name}` — {command.description or 'Açıklama eklenmemiş.'}")

    embed = discord.Embed(title="Optimus Prime Bot — Komutlar", color=discord.Color.blurple())
    embed.add_field(name="Slash komutları", value="\n".join(slash_lines) or "Henüz yok.", inline=False)
    embed.add_field(name="Prefix komutları", value="\n".join(prefix_lines) or "Henüz yok.", inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="uptime", description="Botun ne kadar süredir kesintisiz çalıştığını gösterir.")
async def uptime(interaction: discord.Interaction):
    elapsed = int(time.monotonic() - STARTED_AT)
    embed = discord.Embed(
        title="Bot Çalışma Süresi",
        description=format_duration(elapsed),
        color=discord.Color.green(),
    )
    embed.add_field(
        name="Discord gecikmesi",
        value=f"{bot.latency * 1000:.0f} ms" if bot.latency is not None else "Ölçülemedi",
        inline=True,
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="sunucubilgi", description="Bulunduğun sunucunun temel bilgilerini gösterir.")
async def sunucubilgi(interaction: discord.Interaction):
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message("Bu komut yalnızca bir sunucuda kullanılabilir.", ephemeral=True)
        return

    owner = guild.get_member(guild.owner_id)
    channels = guild.channels
    text_count = sum(isinstance(channel, discord.TextChannel) for channel in channels)
    voice_count = sum(isinstance(channel, (discord.VoiceChannel, discord.StageChannel)) for channel in channels)
    category_count = sum(isinstance(channel, discord.CategoryChannel) for channel in channels)
    embed = discord.Embed(
        title=f"{guild.name} — Sunucu Bilgileri",
        description=guild.description or "Sunucu açıklaması eklenmemiş.",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.add_field(name="Sunucu ID", value=f"`{guild.id}`", inline=True)
    embed.add_field(name="Sunucu sahibi", value=owner.mention if owner else f"`{guild.owner_id}`", inline=True)
    embed.add_field(name="Oluşturulma tarihi", value=f"<t:{int(guild.created_at.timestamp())}:F>", inline=False)
    embed.add_field(name="Üye sayısı", value=str(guild.member_count or 0), inline=True)
    embed.add_field(name="Roller", value=str(len(guild.roles)), inline=True)
    embed.add_field(name="Kanallar", value=f"{text_count} metin • {voice_count} ses/sahne • {category_count} kategori", inline=False)
    embed.add_field(name="Doğrulama seviyesi", value=str(guild.verification_level).replace("_", " ").title(), inline=True)
    embed.add_field(name="Boost seviyesi", value=str(guild.premium_tier), inline=True)
    embed.add_field(name="Boost sayısı", value=str(guild.premium_subscription_count or 0), inline=True)
    embed.add_field(name="Sunucu dili", value=str(guild.preferred_locale), inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="kullanici_bilgi", description="Sunucu üyesinin hesap ve rol bilgilerini gösterir.")
@app_commands.describe(kisi="Bilgileri gösterilecek sunucu üyesi")
async def kullanici_bilgi(interaction: discord.Interaction, kisi: discord.Member):
    created_timestamp = int(kisi.created_at.timestamp())
    joined_timestamp = int(kisi.joined_at.timestamp()) if kisi.joined_at else None
    roles = [role.mention for role in kisi.roles if not role.is_default()]
    roles_text = ", ".join(roles) if roles else "Rolü yok"
    if len(roles_text) > 1000:
        roles_text = roles_text[:990] + "…"

    embed = discord.Embed(
        title=f"{kisi.display_name} — Kullanıcı Bilgileri",
        color=kisi.top_role.color if kisi.top_role.color.value else discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_thumbnail(url=kisi.display_avatar.url)
    embed.add_field(name="Kullanıcı adı", value=str(kisi), inline=True)
    embed.add_field(name="Kullanıcı ID", value=f"`{kisi.id}`", inline=True)
    embed.add_field(name="Bot hesabı mı?", value="Evet" if kisi.bot else "Hayır", inline=True)
    embed.add_field(name="Discord hesabı açılışı", value=f"<t:{created_timestamp}:F>", inline=False)
    embed.add_field(
        name="Sunucuya katılım",
        value=f"<t:{joined_timestamp}:F>" if joined_timestamp else "Katılım tarihi alınamadı",
        inline=False,
    )
    embed.add_field(name="Sunucu takma adı", value=kisi.nick or "Yok", inline=True)
    embed.add_field(name="En yüksek rol", value=kisi.top_role.mention, inline=True)
    embed.add_field(name=f"Roller ({len(roles)})", value=roles_text, inline=False)
    embed.set_footer(text=f"Sunucu: {interaction.guild.name}" if interaction.guild else "Kullanıcı bilgisi")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="profil", description="Seçilen kişinin profil fotoğrafını gösterir.")
@app_commands.describe(kisi="Profil fotoğrafı gösterilecek kişi")
async def profil(interaction: discord.Interaction, kisi: discord.Member):
    embed = discord.Embed(
        title=f"{kisi.display_name} — Profil Fotoğrafı",
        description=f"{kisi.mention} adlı kişinin mevcut profil fotoğrafı:",
        color=kisi.top_role.color if kisi.top_role.color.value else discord.Color.blurple(),
    )
    embed.set_image(url=kisi.display_avatar.replace(size=1024).url)
    embed.set_footer(text=f"Kullanıcı: {kisi}")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="hesapyasi", description="Seçilen kişinin Discord hesap yaşını gösterir.")
@app_commands.describe(kisi="Hesap yaşı gösterilecek kişi")
async def hesapyasi(interaction: discord.Interaction, kisi: discord.Member):
    timestamp = int(kisi.created_at.timestamp())
    embed = discord.Embed(title=f"{kisi.display_name} — Hesap Yaşı", color=discord.Color.blurple())
    embed.set_thumbnail(url=kisi.display_avatar.url)
    embed.add_field(name="Hesap açılış tarihi", value=f"<t:{timestamp}:F>", inline=False)
    embed.add_field(name="Discord hesabı", value=f"<t:{timestamp}:R>", inline=True)
    embed.add_field(name="Kullanıcı ID", value=f"`{kisi.id}`", inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="katilim", description="Seçilen kişinin sunucuya katılım tarihini gösterir.")
@app_commands.describe(kisi="Katılım tarihi gösterilecek kişi")
async def katilim(interaction: discord.Interaction, kisi: discord.Member):
    embed = discord.Embed(title=f"{kisi.display_name} — Sunucu Katılımı", color=discord.Color.green())
    embed.set_thumbnail(url=kisi.display_avatar.url)
    if kisi.joined_at is None:
        embed.description = "Bu kişinin sunucuya katılım tarihi alınamadı."
    else:
        timestamp = int(kisi.joined_at.timestamp())
        embed.add_field(name="Sunucuya katılma tarihi", value=f"<t:{timestamp}:F>", inline=False)
        embed.add_field(name="Katılım süresi", value=f"<t:{timestamp}:R>", inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="rolerim", description="Seçilen kişinin sunucudaki tüm rollerini gösterir.")
@app_commands.describe(kisi="Rolleri gösterilecek kişi")
async def rolerim(interaction: discord.Interaction, kisi: discord.Member):
    roles = [role.mention for role in reversed(kisi.roles) if not role.is_default()]
    roles_text = "\n".join(roles) if roles else "Bu kişide özel rol yok."
    if len(roles_text) > 4000:
        roles_text = roles_text[:3990] + "…"
    embed = discord.Embed(title=f"{kisi.display_name} — Roller", description=roles_text, color=discord.Color.gold())
    embed.set_thumbnail(url=kisi.display_avatar.url)
    embed.set_footer(text=f"Toplam özel rol: {len(roles)}")
    await interaction.response.send_message(embed=embed)


MEDAL_ROLES = (
    ("🚀", "Energon Takviyesi"),
    ("👑", "Duyuru Kralı"),
    ("🧠", "Arşiv Ustası"),
    ("⚡", "Kıvılcım Taşıyıcısı"),
    ("🗡️", "Kaon Gladyatörü"),
    ("🛡️", "Iacon Muhafızı"),
    ("🎙️", "Frekans Hakimiyeti"),
    ("🌑", "Gölge Nöbetçisi"),
    ("⚖️", "Barış Elçisi"),
    ("🎯", "Keskin Nişancı"),
    ("💎", "AllSpark Mirasçısı"),
    ("🧲", "Sinyal Çekici"),
)


@bot.tree.command(name="madalyalarim", description="Seçilen kişinin özel madalya rollerini gösterir.")
@app_commands.describe(kisi="Madalyaları gösterilecek kişi")
async def madalyalarim(interaction: discord.Interaction, kisi: discord.Member):
    member_role_names = {role.name.casefold() for role in kisi.roles}
    medals = [
        f"{emoji} **{name}**"
        for emoji, name in MEDAL_ROLES
        if any(name.casefold() in role_name for role_name in member_role_names)
    ]

    if not medals:
        await interaction.response.send_message(f"{kisi.mention} adlı kişinin madalyası yok.")
        return

    embed = discord.Embed(
        title=f"{kisi.display_name} — Madalyalarım",
        description="\n".join(medals),
        color=discord.Color.gold(),
    )
    embed.set_thumbnail(url=kisi.display_avatar.url)
    embed.set_footer(text=f"Toplam madalya: {len(medals)} • Yalnızca özel madalyalar gösteriliyor")
    await interaction.response.send_message(embed=embed)


def xp_leaderboard_embed(guild: discord.Guild, limit: int) -> discord.Embed:
    rows = get_xp_leaderboard(guild.id, limit)
    if not rows:
        description = "Henüz XP kazanan kimse yok. Sohbete başlayın!"
    else:
        lines = []
        for position, (user_id, xp) in enumerate(rows, start=1):
            member = guild.get_member(user_id)
            name = member.mention if member else f"<@{user_id}>"
            lines.append(f"**{position}.** {name} — **{xp:,} XP**".replace(",", "."))
        description = "\n".join(lines)
    return discord.Embed(
        title=f"{guild.name} — XP Sıralaması",
        description=description,
        color=discord.Color.orange(),
    )


@bot.tree.command(name="xp", description="Seçilen kişinin toplam XP miktarını gösterir.")
@app_commands.describe(kisi="XP'si gösterilecek kişi")
async def xp(interaction: discord.Interaction, kisi: discord.Member):
    total_xp = get_user_xp(interaction.guild.id, kisi.id) if interaction.guild else 0
    current_role = highest_xp_role_name(total_xp) or "Henüz XP seviyesi yok"
    next_tier = next(((required, name) for required, name in XP_ROLE_TIERS if total_xp < required), None)
    next_text = f"Sonraki seviye: **{next_tier[1]}** için `{next_tier[0] - total_xp:,}` XP kaldı.".replace(",", ".") if next_tier else "En yüksek XP seviyesine ulaştı!"
    embed = discord.Embed(title=f"{kisi.display_name} — XP Bilgisi", color=discord.Color.orange())
    embed.set_thumbnail(url=kisi.display_avatar.url)
    embed.add_field(name="Toplam XP", value=f"**{total_xp:,} XP**".replace(",", "."), inline=True)
    embed.add_field(name="XP rolü", value=current_role, inline=True)
    embed.add_field(name="İlerleme", value=next_text, inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="siralamaxp", description="Sunucunun XP sıralamasını gösterir.")
async def siralamaxp(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Bu komut yalnızca bir sunucuda kullanılabilir.", ephemeral=True)
        return
    await interaction.response.send_message(embed=xp_leaderboard_embed(interaction.guild, 20))


@bot.tree.command(name="ilk10", description="XP sıralamasındaki ilk 10 kişiyi gösterir.")
async def ilk10(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Bu komut yalnızca bir sunucuda kullanılabilir.", ephemeral=True)
        return
    embed = xp_leaderboard_embed(interaction.guild, 10)
    embed.title = f"{interaction.guild.name} — XP İlk 10"
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="xp-ver", description="Bir kişiye XP verir; yalnızca sunucu yöneticileri kullanabilir.")
@app_commands.describe(kisi="XP verilecek kişi", miktar="Verilecek pozitif XP miktarı")
async def xp_ver(interaction: discord.Interaction, kisi: discord.Member, miktar: int):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komutu yalnızca sunucuyu yönetme yetkisi olanlar kullanabilir.", ephemeral=True)
        return
    if miktar <= 0:
        await interaction.response.send_message("XP miktarı 0'dan büyük olmalı.", ephemeral=True)
        return
    total_xp = change_xp(interaction.guild.id, kisi.id, miktar)
    await update_xp_role(kisi, total_xp)
    await interaction.response.send_message(
        f"{kisi.mention} adlı kişiye **{miktar:,} XP** verildi. Yeni toplamı: **{total_xp:,} XP**".replace(",", ".")
    )


@bot.tree.command(name="xp-kapat", description="Seçilen kişinin mesajlardan XP kazanmasını kapatır.")
@app_commands.describe(kisi="XP kazanması kapatılacak kişi")
async def xp_kapat(interaction: discord.Interaction, kisi: discord.Member):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    set_xp_disabled(interaction.guild.id, kisi.id, True)
    await interaction.response.send_message(f"{kisi.mention} artık mesajlardan XP kazanmayacak.")


@bot.tree.command(name="xp-sifirlama", description="Seçilen kişinin tüm XP’sini sıfırlar.")
@app_commands.describe(kisi="XP’si sıfırlanacak kişi")
async def xp_sifirlama(interaction: discord.Interaction, kisi: discord.Member):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    set_user_xp(interaction.guild.id, kisi.id, 0)
    await clear_member_xp_roles(kisi)
    await interaction.response.send_message(f"{kisi.mention} adlı kişinin XP’si sıfırlandı ve sohbet XP rolleri kaldırıldı.")


def moderation_allowed(interaction: discord.Interaction, permission: str) -> bool:
    user = interaction.user
    if not isinstance(user, discord.Member) or interaction.guild is None:
        return False
    if has_full_bot_access(user):
        return True
    if has_moderator_role(user) and permission in MODERATOR_PLUS_PERMISSIONS:
        return True
    if has_moderator_candidate_role(user) and permission in MODERATOR_PERMISSIONS:
        return True
    return bool(getattr(user.guild_permissions, permission, False) or user.guild_permissions.administrator)


def can_moderate_member(interaction: discord.Interaction, target: discord.Member) -> bool:
    guild = interaction.guild
    actor = interaction.user
    bot_member = guild.me if guild else None
    if guild is None or not isinstance(actor, discord.Member) or target.id == guild.owner_id:
        return False
    if actor.id != guild.owner_id and target.top_role >= actor.top_role:
        return False
    if bot_member is None or target.top_role >= bot_member.top_role:
        return False
    return True


@bot.tree.command(name="sustur", description="Bir kişiyi belirtilen saat boyunca susturur.")
@app_commands.describe(kisi="Susturulacak kişi", saat="Susturma süresi (1-672 saat)")
async def sustur(interaction: discord.Interaction, kisi: discord.Member, saat: app_commands.Range[int, 1, 672]):
    if not moderation_allowed(interaction, "moderate_members"):
        await interaction.response.send_message("Bu komut için Üyelere Zaman Aşımı Uygula yetkisi gerekir.", ephemeral=True)
        return
    if not can_moderate_member(interaction, kisi):
        await interaction.response.send_message("Bu kişiye işlem uygulayamıyorum; rol hiyerarşisini kontrol edin.", ephemeral=True)
        return
    try:
        until = discord.utils.utcnow() + timedelta(hours=saat)
        await kisi.timeout(until, reason=f"{interaction.user} tarafından {saat} saat susturuldu")
        await interaction.response.send_message(f"{kisi.mention} **{saat} saat** susturuldu.")
    except discord.Forbidden:
        await interaction.response.send_message("Susturma başarısız: botun yetkisini ve rol sırasını kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Susturma sırasında Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="sustur-kaldir", description="Bir kişinin susturmasını kaldırır.")
@app_commands.describe(kisi="Susturması kaldırılacak kişi")
async def sustur_kaldir(interaction: discord.Interaction, kisi: discord.Member):
    if not moderation_allowed(interaction, "moderate_members"):
        await interaction.response.send_message("Bu komut için Üyelere Zaman Aşımı Uygula yetkisi gerekir.", ephemeral=True)
        return
    if not can_moderate_member(interaction, kisi):
        await interaction.response.send_message("Bu kişiye işlem uygulayamıyorum; rol hiyerarşisini kontrol edin.", ephemeral=True)
        return
    try:
        await kisi.timeout(None, reason=f"{interaction.user} tarafından susturma kaldırıldı")
        await interaction.response.send_message(f"{kisi.mention} adlı kişinin susturması kaldırıldı.")
    except discord.Forbidden:
        await interaction.response.send_message("Susturma kaldırılamadı: botun yetkisini kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Susturma kaldırılırken Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="tam-yasakla", description="Bir kişiyi sunucudan kalıcı olarak yasaklar.")
@app_commands.describe(kisi="Yasaklanacak kişi")
async def tam_yasakla(interaction: discord.Interaction, kisi: discord.Member):
    if not moderation_allowed(interaction, "ban_members"):
        await interaction.response.send_message("Bu komut için Üyeleri Yasakla yetkisi gerekir.", ephemeral=True)
        return
    if not can_moderate_member(interaction, kisi):
        await interaction.response.send_message("Bu kişiyi yasaklayamıyorum; rol hiyerarşisini kontrol edin.", ephemeral=True)
        return
    try:
        await interaction.guild.ban(kisi, delete_message_seconds=0, reason=f"{interaction.user} tarafından yasaklandı")
        await interaction.response.send_message(f"{kisi.mention} sunucudan kalıcı olarak yasaklandı.")
    except discord.Forbidden:
        await interaction.response.send_message("Yasaklama başarısız: botun yetkisini ve rol sırasını kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Yasaklama sırasında Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="tam-yasakla-kaldir", description="Yasaklı bir kişinin sunucu yasağını kaldırır.")
@app_commands.describe(kisi="Yasağı kaldırılacak kullanıcı")
async def tam_yasakla_kaldir(interaction: discord.Interaction, kisi: discord.User):
    if interaction.guild is None or not moderation_allowed(interaction, "ban_members"):
        await interaction.response.send_message("Bu komut için Üyeleri Yasakla yetkisi gerekir.", ephemeral=True)
        return
    try:
        await interaction.guild.unban(kisi, reason=f"{interaction.user} tarafından yasak kaldırıldı")
        remove_temporary_ban(interaction.guild.id, kisi.id)
        task = TEMP_BAN_TASKS.pop((interaction.guild.id, kisi.id), None)
        if task is not None:
            task.cancel()
        await interaction.response.send_message(f"{kisi.mention} kullanıcısının sunucu yasağı kaldırıldı.")
    except discord.NotFound:
        await interaction.response.send_message("Bu kullanıcı bu sunucuda yasaklı görünmüyor.", ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message("Yasak kaldırma başarısız: botun yetkisini kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Yasak kaldırılırken Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="sureli-yasakla", description="Bir kişiyi belirtilen saat boyunca yasaklar.")
@app_commands.describe(kisi="Yasaklanacak kişi", sure="Yasak süresi (saat)")
async def sureli_yasakla(interaction: discord.Interaction, kisi: discord.Member, sure: app_commands.Range[int, 1, 8760]):
    if not moderation_allowed(interaction, "ban_members"):
        await interaction.response.send_message("Bu komut için Üyeleri Yasakla yetkisi gerekir.", ephemeral=True)
        return
    if not can_moderate_member(interaction, kisi):
        await interaction.response.send_message("Bu kişiyi yasaklayamıyorum; rol hiyerarşisini kontrol edin.", ephemeral=True)
        return
    try:
        unban_at = time.time() + sure * 3600
        await interaction.guild.ban(kisi, delete_message_seconds=0, reason=f"{interaction.user} tarafından {sure} saat süreli yasak")
        save_temporary_ban(interaction.guild.id, kisi.id, unban_at)
        schedule_temporary_unban(interaction.guild.id, kisi.id, unban_at)
        await interaction.response.send_message(
            f"{kisi.mention} **{sure} saat** süreyle yasaklandı. Bitiş: <t:{int(unban_at)}:R>"
        )
    except discord.Forbidden:
        await interaction.response.send_message("Süreli yasaklama başarısız: botun yetkisini ve rol sırasını kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Süreli yasaklama sırasında Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="at", description="Bir kişiyi sunucudan atar.")
@app_commands.describe(kisi="Sunucudan atılacak kişi")
async def at(interaction: discord.Interaction, kisi: discord.Member):
    if not moderation_allowed(interaction, "kick_members"):
        await interaction.response.send_message("Bu komut için Üyeleri At yetkisi gerekir.", ephemeral=True)
        return
    if not can_moderate_member(interaction, kisi):
        await interaction.response.send_message("Bu kişiyi atamıyorum; rol hiyerarşisini kontrol edin.", ephemeral=True)
        return
    try:
        await interaction.guild.kick(kisi, reason=f"{interaction.user} tarafından atıldı")
        await interaction.response.send_message(f"{kisi.mention} sunucudan atıldı.")
    except discord.Forbidden:
        await interaction.response.send_message("Atma başarısız: botun yetkisini ve rol sırasını kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("Atma sırasında Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="sil", description="Mevcut kanaldan belirtilen sayıda mesajı siler.")
@app_commands.describe(miktar="Silinecek mesaj sayısı (1-100)")
async def sil(interaction: discord.Interaction, miktar: app_commands.Range[int, 1, 100]):
    if not moderation_allowed(interaction, "manage_messages"):
        await interaction.response.send_message("Bu komut için Mesajları Yönet yetkisi gerekir.", ephemeral=True)
        return
    if not isinstance(interaction.channel, discord.TextChannel):
        await interaction.response.send_message("Bu komut yalnızca normal yazı kanallarında kullanılabilir.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        deleted = await interaction.channel.purge(limit=miktar, bulk=True, reason=f"{interaction.user} tarafından mesaj temizleme")
        await interaction.followup.send(f"**{len(deleted)}** mesaj silindi.", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("Mesajlar silinemedi: botun Mesajları Yönet yetkisini kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.followup.send("Mesajlar silinirken Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="tam-sil", description="Mevcut kanaldaki erişilebilir mesajları temizler.")
async def tam_sil(interaction: discord.Interaction):
    if not moderation_allowed(interaction, "manage_messages"):
        await interaction.response.send_message("Bu komut için Mesajları Yönet yetkisi gerekir.", ephemeral=True)
        return
    if not isinstance(interaction.channel, discord.TextChannel):
        await interaction.response.send_message("Bu komut yalnızca normal yazı kanallarında kullanılabilir.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        deleted = await interaction.channel.purge(limit=None, bulk=True, reason=f"{interaction.user} tarafından tam kanal temizliği")
        await interaction.followup.send(f"Kanaldaki **{len(deleted)}** erişilebilir mesaj silindi.", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("Mesajlar silinemedi: botun Mesajları Yönet yetkisini kontrol edin.", ephemeral=True)
    except discord.HTTPException:
        await interaction.followup.send("Tam temizleme sırasında Discord hatası oluştu.", ephemeral=True)


@bot.tree.command(name="kilitle", description="Sunucudaki yazı kanallarını yöneticiler dışındaki kişilere kapatır.")
async def kilitle(interaction: discord.Interaction):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_channels"):
        await interaction.response.send_message("Bu komut için Kanalları Yönet yetkisi gerekir.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    locked_count = 0
    failed_count = 0
    for channel in interaction.guild.text_channels:
        try:
            overwrite = channel.overwrites_for(interaction.guild.default_role)
            save_channel_lock_state(interaction.guild.id, channel.id, overwrite.send_messages)
            await channel.set_permissions(
                interaction.guild.default_role,
                send_messages=False,
                reason=f"{interaction.user} tarafından sunucu kilitlendi",
            )
            locked_count += 1
        except (discord.Forbidden, discord.HTTPException):
            failed_count += 1
    result = f"Sunucu kilitlendi. **{locked_count}** yazı kanalı kilitlendi; yöneticiler yazmaya devam edebilir."
    if failed_count:
        result += f" **{failed_count}** kanalda işlem yapılamadı."
    await interaction.followup.send(result, ephemeral=True)


@bot.tree.command(name="kilit-ac", description="Sunucudaki yazı kanallarının kilidini kaldırır.")
async def kilit_ac(interaction: discord.Interaction):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_channels"):
        await interaction.response.send_message("Bu komut için Kanalları Yönet yetkisi gerekir.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    opened_count = 0
    failed_count = 0
    for channel in interaction.guild.text_channels:
        try:
            previous = get_channel_lock_state(channel.id)
            if previous is _NO_LOCK_STATE:
                previous = None
            await channel.set_permissions(
                interaction.guild.default_role,
                send_messages=previous,
                reason=f"{interaction.user} tarafından sunucu kilidi açıldı",
            )
            remove_channel_lock_state(channel.id)
            opened_count += 1
        except (discord.Forbidden, discord.HTTPException):
            failed_count += 1
    result = f"Sunucu kilidi açıldı. **{opened_count}** yazı kanalı yeniden açıldı."
    if failed_count:
        result += f" **{failed_count}** kanalda işlem yapılamadı."
    await interaction.followup.send(result, ephemeral=True)


@bot.tree.command(name="duyuru", description="Sunucuda duyuru yayımlar.")
@app_commands.describe(metin="Duyuru metni")
async def duyuru(interaction: discord.Interaction, metin: str):
    if not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    embed = discord.Embed(title="📢 Duyuru", description=metin, color=discord.Color.blue(), timestamp=discord.utils.utcnow())
    embed.set_footer(text=f"Duyuran: {interaction.user}")
    await interaction.response.send_message(embed=embed)


async def clear_stale_giveaway(interaction: discord.Interaction, key: tuple[int, int]) -> None:
    record = ACTIVE_GIVEAWAYS.get(key)
    if record is None:
        return
    task = GIVEAWAY_TASKS.get(key)
    if task is not None and task.done():
        ACTIVE_GIVEAWAYS.pop(key, None)
        GIVEAWAY_TASKS.pop(key, None)
        return
    if interaction.channel is None or not record.get("message_id"):
        return
    try:
        await interaction.channel.fetch_message(record["message_id"])
    except discord.NotFound:
        await cancel_active_giveaway(interaction, key, "Çekiliş mesajı silindi")
    except discord.HTTPException:
        pass


async def cancel_active_giveaway(interaction: discord.Interaction, key: tuple[int, int], reason: str) -> dict | None:
    record = ACTIVE_GIVEAWAYS.pop(key, None)
    task = GIVEAWAY_TASKS.pop(key, None)
    if task is not None and not task.done():
        task.cancel()
    if record and interaction.channel is not None and record.get("message_id"):
        record["participants"] = set(record.get("participants", set())) | get_giveaway_entries(record["message_id"])
        view = record.get("view")
        if view is not None:
            disable_view_items(view)
        try:
            old_message = await interaction.channel.fetch_message(record["message_id"])
            await old_message.edit(
                content=f"Çekiliş kapatıldı: {reason}.",
                embed=None,
                view=view,
            )
        except (discord.NotFound, discord.HTTPException):
            pass
    return record


cekilis_ac = app_commands.Group(name="cekilis-ac", description="XP veya Prime Adayı çekilişi başlatır.")


async def start_giveaway(
    interaction: discord.Interaction,
    kind: str,
    xp_amount: int,
    dakika: int,
) -> None:
    if interaction.guild is None:
        await interaction.response.send_message("Bu komut yalnızca bir sunucuda kullanılabilir.", ephemeral=True)
        return
    if not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    if interaction.channel is None:
        await interaction.response.send_message("Çekiliş kanalı bulunamadı.", ephemeral=True)
        return
    await interaction.response.defer()
    key = (interaction.guild.id, interaction.channel.id)
    await clear_stale_giveaway(interaction, key)
    if key in ACTIVE_GIVEAWAYS:
        await interaction.followup.send("Bu kanalda zaten devam eden bir çekiliş var.", ephemeral=True)
        return

    duration_seconds = dakika * 60
    prize = f"{xp_amount:,} XP".replace(",", ".") if kind == "xp" else "🔥 Prime Adayı rolü"
    view = GiveawayView(duration_seconds)
    record = {
        "guild_id": interaction.guild.id,
        "channel_id": interaction.channel.id,
        "kind": kind,
        "xp_amount": xp_amount,
        "duration_seconds": duration_seconds,
        "participants": set(),
        "ended": False,
        "view": view,
    }
    embed = discord.Embed(
        title="🎉 Çekiliş Başladı!",
        description=f"Ödül: **{prize}**\nKatılmak için aşağıdaki butona bas!\n\nSüre: **{dakika} dakika**",
        color=discord.Color.gold(),
    )
    embed.set_footer(text=f"Başlatan: {interaction.user}")
    message = await interaction.followup.send(embed=embed, view=view, wait=True)
    record["message_id"] = message.id
    ACTIVE_GIVEAWAYS[key] = record
    GIVEAWAY_TASKS[key] = asyncio.create_task(finish_giveaway(record, message, view))


@cekilis_ac.command(name="xp", description="Seçilen miktarda XP ödüllü çekiliş başlatır.")
@app_commands.choices(miktar=[
    app_commands.Choice(name="100 XP", value=100),
    app_commands.Choice(name="500 XP", value=500),
    app_commands.Choice(name="1.000 XP", value=1000),
    app_commands.Choice(name="2.500 XP", value=2500),
    app_commands.Choice(name="5.000 XP", value=5000),
    app_commands.Choice(name="10.000 XP", value=10000),
    app_commands.Choice(name="25.000 XP", value=25000),
])
@app_commands.describe(miktar="Kazanana verilecek XP", dakika="Çekiliş süresi (varsayılan 1 dakika)")
async def cekilis_xp(interaction: discord.Interaction, miktar: app_commands.Choice[int], dakika: app_commands.Range[int, 1, 1440] = 1):
    await start_giveaway(interaction, "xp", miktar.value, dakika)


@cekilis_ac.command(name="prime", description="Prime Adayı rolü ödüllü çekiliş başlatır.")
@app_commands.describe(dakika="Çekiliş süresi (varsayılan 1 dakika)")
async def cekilis_prime(interaction: discord.Interaction, dakika: app_commands.Range[int, 1, 1440] = 1):
    await start_giveaway(interaction, "prime", 0, dakika)


bot.tree.add_command(cekilis_ac)


@bot.tree.command(name="cekilis-yenile", description="Son çekilişte yeni bir kazanan seçer.")
async def cekilis_yenile(interaction: discord.Interaction):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    if interaction.channel is None:
        await interaction.response.send_message("Çekiliş kanalı bulunamadı.", ephemeral=True)
        return
    key = (interaction.guild.id, interaction.channel.id)
    await clear_stale_giveaway(interaction, key)
    active_record = ACTIVE_GIVEAWAYS.get(key)
    record = active_record or LAST_GIVEAWAYS.get(key)
    if not record or not record.get("ended"):
        if active_record:
            await cancel_active_giveaway(interaction, key, "Yeni çekiliş başlatıldı")
            record = active_record
        else:
            await interaction.response.send_message("Bu kanalda yenilenecek çekiliş yok.", ephemeral=True)
            return
    if record is active_record:
        await cancel_active_giveaway(interaction, key, "Yeni çekiliş başlatıldı")
        await start_giveaway(
            interaction,
            record["kind"],
            record["xp_amount"],
            max(1, int(record["duration_seconds"] / 60)),
        )
        return
    candidates = [
        interaction.guild.get_member(user_id)
        for user_id in record.get("participants", set())
        if user_id != record.get("last_winner_id")
    ]
    candidates = [member for member in candidates if member is not None and not member.bot]
    if not candidates:
        await interaction.response.send_message("Yeni kazanan seçmek için yeterli farklı katılımcı yok.", ephemeral=True)
        return
    winner = random.choice(candidates)
    prize_text = await award_giveaway_prize(record, winner)
    record["last_winner_id"] = winner.id
    await interaction.response.send_message(f"🎉 Çekiliş yenilendi! Yeni kazanan: {winner.mention}\nÖdül: {prize_text}")


@bot.tree.command(name="oylama", description="Onay ve Red seçenekli oylama başlatır.")
@app_commands.describe(metin="Oylanacak konu", dakika="Oylama süresi (varsayılan 5 dakika)")
async def oylama(interaction: discord.Interaction, metin: str, dakika: app_commands.Range[int, 1, 1440] = 5):
    if interaction.guild is None or not moderation_allowed(interaction, "manage_guild"):
        await interaction.response.send_message("Bu komut için Sunucuyu Yönet yetkisi gerekir.", ephemeral=True)
        return
    view = VoteView(dakika * 60)
    embed = discord.Embed(
        title="🗳️ Oylama",
        description=f"{metin}\n\n**{dakika} dakika** boyunca butonlardan birine basarak oy kullanabilirsiniz.",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Onay", value="0", inline=True)
    embed.add_field(name="Red", value="0", inline=True)
    await interaction.response.send_message(embed=embed, view=view)
    message = await interaction.original_response()
    asyncio.create_task(finish_vote(message, view, dakika * 60))


@bot.tree.command(name="uye-sayisi", description="Sunucudaki toplam üye sayısını gösterir.")
async def uye_sayisi(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Bu komut yalnızca bir sunucuda kullanılabilir.", ephemeral=True)
        return
    total = interaction.guild.member_count or len(interaction.guild.members)
    bots = sum(member.bot for member in interaction.guild.members)
    embed = discord.Embed(title=f"{interaction.guild.name} — Üye Sayısı", color=discord.Color.blue())
    embed.add_field(name="Toplam üye", value=str(total), inline=True)
    embed.add_field(name="İnsan", value=str(max(0, total - bots)), inline=True)
    embed.add_field(name="Bot", value=str(bots), inline=True)
    await interaction.response.send_message(embed=embed)


ROLE_PERMISSION_LABELS = {
    "administrator": "Yönetici",
    "manage_guild": "Sunucuyu Yönet",
    "manage_roles": "Rolleri Yönet",
    "manage_channels": "Kanalları Yönet",
    "manage_messages": "Mesajları Yönet",
    "manage_webhooks": "Webhook'ları Yönet",
    "ban_members": "Üyeleri Yasakla",
    "kick_members": "Üyeleri At",
    "moderate_members": "Üyelere Zaman Aşımı Uygula",
    "view_channel": "Kanalları Görüntüle",
    "read_messages": "Kanalları Görüntüle",
    "send_messages": "Mesaj Gönder",
    "read_message_history": "Mesaj Geçmişini Oku",
    "mention_everyone": "@everyone ve @here Etiketle",
    "embed_links": "Bağlantı Yerleştir",
    "attach_files": "Dosya Ekle",
    "use_application_commands": "Uygulama Komutlarını Kullan",
    "connect": "Ses Kanalına Bağlan",
    "speak": "Konuş",
}


@bot.tree.command(name="rolbilgi", description="Bir rolün rengi, konumu ve yetkilerini gösterir.")
@app_commands.describe(rol="Bilgileri gösterilecek rol")
async def rolbilgi(interaction: discord.Interaction, rol: discord.Role):
    enabled_permissions = [
        ROLE_PERMISSION_LABELS.get(name, name.replace("_", " ").title())
        for name, enabled in rol.permissions
        if enabled
    ]
    if rol.permissions.administrator:
        permission_text = "Yönetici (bu yetki diğer tüm Discord izinlerini kapsar)."
    else:
        permission_text = ", ".join(enabled_permissions) if enabled_permissions else "Özel yetkisi yok"
        if len(permission_text) > 1000:
            permission_text = permission_text[:990] + "…"

    embed = discord.Embed(
        title=f"{rol.name} — Rol Bilgileri",
        color=rol.color if rol.color.value else discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Rol ID", value=f"`{rol.id}`", inline=True)
    embed.add_field(name="Rol sırası", value=str(rol.position), inline=True)
    embed.add_field(name="Renk", value=str(rol.color), inline=True)
    embed.add_field(name="Oluşturulma tarihi", value=f"<t:{int(rol.created_at.timestamp())}:F>", inline=False)
    embed.add_field(name="Üye listesindeki ayrı bölüm", value="Evet" if rol.hoist else "Hayır", inline=True)
    embed.add_field(name="Etiketlenebilir", value="Evet" if rol.mentionable else "Hayır", inline=True)
    embed.add_field(name="Entegrasyon tarafından yönetiliyor", value="Evet" if rol.managed else "Hayır", inline=True)
    embed.add_field(name=f"Yetkiler ({len(enabled_permissions)})", value=permission_text, inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="kanalbilgi", description="Bir sunucu kanalının tür ve ayar bilgilerini gösterir.")
@app_commands.describe(kanal="Bilgileri gösterilecek kanal")
async def kanalbilgi(interaction: discord.Interaction, kanal: discord.abc.GuildChannel):
    category = getattr(kanal, "category", None)
    embed = discord.Embed(
        title=f"#{kanal.name} — Kanal Bilgileri",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Kanal ID", value=f"`{kanal.id}`", inline=True)
    embed.add_field(name="Tür", value=type(kanal).__name__.replace("Channel", " Kanal"), inline=True)
    embed.add_field(name="Oluşturulma tarihi", value=f"<t:{int(kanal.created_at.timestamp())}:F>", inline=False)
    embed.add_field(name="Kategori", value=category.name if category else "Yok", inline=True)
    embed.add_field(name="Kanal sırası", value=str(getattr(kanal, "position", "—")), inline=True)
    if hasattr(kanal, "topic"):
        embed.add_field(name="Konu", value=(kanal.topic or "Konu belirlenmemiş.")[:1024], inline=False)
    if hasattr(kanal, "slowmode_delay"):
        embed.add_field(name="Yavaş mod", value=f"{kanal.slowmode_delay} saniye", inline=True)
    if hasattr(kanal, "nsfw"):
        embed.add_field(name="NSFW", value="Evet" if kanal.nsfw else "Hayır", inline=True)
    if hasattr(kanal, "bitrate"):
        embed.add_field(name="Ses kalitesi", value=f"{kanal.bitrate // 1000} kbps", inline=True)
        embed.add_field(name="Kullanıcı sınırı", value=str(kanal.user_limit or "Sınırsız"), inline=True)
    embed.add_field(name="Özel izin kaydı", value=str(len(kanal.overwrites)), inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="davet", description="Optimus Prime Bot'u sunucuna ekleme bağlantısını verir.")
async def davet(interaction: discord.Interaction):
    if bot.user is None:
        await interaction.response.send_message("Davet bağlantısı şu anda oluşturulamıyor.", ephemeral=True)
        return
    permissions = discord.Permissions(
        view_channel=True,
        send_messages=True,
        read_message_history=True,
        embed_links=True,
        use_application_commands=True,
    )
    invite_url = discord.utils.oauth_url(
        bot.user.id,
        permissions=permissions,
        scopes=("bot", "applications.commands"),
    )
    await interaction.response.send_message(f"Optimus Prime Bot'u sunucuna ekle: {invite_url}")


@bot.tree.command(name="yazitura", description="En fazla iki kişiyle yazı tura oyna.")
@app_commands.choices(secim=[
    app_commands.Choice(name="Yazı", value="yazi"),
    app_commands.Choice(name="Tura", value="tura"),
])
async def yazitura(interaction: discord.Interaction, secim: app_commands.Choice[str]):
    if interaction.guild is None:
        await interaction.response.send_message("Bu oyun yalnızca bir sunucuda oynanabilir.", ephemeral=True)
        return

    guild_id = interaction.guild.id
    current = PENDING_COIN_GAMES.get(guild_id)
    now = time.monotonic()
    if current and now - int(current["created_at"]) > 120:
        current = None
        PENDING_COIN_GAMES.pop(guild_id, None)

    if current is None:
        PENDING_COIN_GAMES[guild_id] = {
            "first_id": interaction.user.id,
            "first_choice": secim.value,
            "created_at": int(now),
        }
        await interaction.response.send_message(
            f"{interaction.user.mention} **{secim.name}** seçti. İkinci oyuncu `/yazitura` ile Yazı veya Tura seçsin!"
        )
        return

    if int(current["first_id"]) == interaction.user.id:
        current["first_choice"] = secim.value
        await interaction.response.send_message(f"Seçimin güncellendi: **{secim.name}**. İkinci oyuncu bekleniyor.")
        return

    first = interaction.guild.get_member(int(current["first_id"]))
    if first is None:
        PENDING_COIN_GAMES.pop(guild_id, None)
        await interaction.response.send_message("İlk oyuncu artık sunucuda bulunamadı; oyun sıfırlandı.", ephemeral=True)
        return

    result = random.choice(("yazi", "tura"))
    winner_ids = []
    if current["first_choice"] == result:
        winner_ids.append(first.id)
    if secim.value == result:
        winner_ids.append(interaction.user.id)
    winners = ", ".join(
        member.mention for member in (first, interaction.user) if member.id in winner_ids
    ) or "Bu turda kazanan çıkmadı."
    result_name = "Yazı" if result == "yazi" else "Tura"
    embed = discord.Embed(title="Yazı Tura Sonucu", color=discord.Color.gold())
    embed.add_field(name="Atış", value=f"**{result_name}**", inline=True)
    embed.add_field(name="Oyuncular", value=f"{first.mention}: {str(current['first_choice']).title()}\n{interaction.user.mention}: {secim.name}", inline=True)
    embed.add_field(name="Kazanan", value=winners, inline=False)
    PENDING_COIN_GAMES.pop(guild_id, None)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="rastgele", description="Belirtilen aralıkta rastgele bir sayı seçer.")
async def rastgele(interaction: discord.Interaction, baslangic: int = 1, bitis: int = 100):
    if baslangic > bitis:
        await interaction.response.send_message("Başlangıç sayısı bitiş sayısından büyük olamaz.", ephemeral=True)
        return
    number = random.randint(baslangic, bitis)
    await interaction.response.send_message(f"Rastgele sayı: **{number}**\nAralık: `{baslangic} - {bitis}`")


@bot.tree.command(name="ship", description="İki kişiyi eğlence amaçlı shipler.")
async def ship(interaction: discord.Interaction, kisi1: discord.Member, kisi2: discord.Member):
    if kisi1.id == kisi2.id:
        await interaction.response.send_message("Aynı kişiyi kendisiyle shipleyemem; iki farklı kişi seç.", ephemeral=True)
        return
    await interaction.response.send_message(embed=ship_embed(kisi1, kisi2))


EIGHT_BALL_ANSWERS = (
    "Kesinlikle evet.", "Bence evet.", "Büyük ihtimalle.", "İşaretler olumlu.",
    "Şu an söylemek zor.", "Tekrar sor; kristal küre bakımda.",
    "Bence hayır.", "Pek sanmıyorum.", "Kesinlikle hayır.", "Cevap bulutların arkasında.",
)


@bot.tree.command(name="8ball", description="Soruna eğlence amaçlı rastgele cevap verir.")
async def eightball(interaction: discord.Interaction, soru: str):
    embed = discord.Embed(title="Sihirli 8 Ball", color=discord.Color.purple())
    embed.add_field(name="Soru", value=soru[:1024], inline=False)
    embed.add_field(name="Cevap", value=f"**{random.choice(EIGHT_BALL_ANSWERS)}**", inline=False)
    embed.set_footer(text="Bu cevap tamamen rastgeledir; gerçek bir tahmin değildir.")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="ters", description="Yazdığın metni ters çevirir.")
async def ters(interaction: discord.Interaction, metin: str):
    await interaction.response.send_message(f"`{metin[::-1]}`")


JOKES = (
    "Matematik kitabı neden üzgünmüş? Çünkü çok problemi var.",
    "Temel bilgisayarı neden denize atmış? Windows açık kalmış.",
    "Adamın biri gülmüş, bahçeye dikmişler.",
    "Telefon neden gözlük takmış? Çünkü rehberi çok kalabalıkmış.",
    "Elektrikçi neden sınavdan kalmış? Fazı yanlış anlamış.",
    "Kediler neden bilgisayar kullanmaz? Fareden korkarlar.",
    "İskelet neden kavga edememiş? Cesareti yokmuş.",
    "Dün bir kitapla konuştum. Bana çok sayfalı cevap verdi.",
)


@bot.tree.command(name="saka", description="Rastgele komik bir şaka anlatır.")
async def saka(interaction: discord.Interaction):
    await interaction.response.send_message(f"{random.choice(JOKES)}")


QUOTES = (
    "Kendine inan; en uzun yol bile ilk adımla başlar.",
    "Sakin kal, güçlü görünmekten daha güçlü olan budur.",
    "Bugün, dünün hayalini kurduğu gündür.",
    "Başarı, vazgeçmeyenlerin sessiz zaferidir.",
    "Karanlık, yıldızların görünmesi için vardır.",
    "Tarz geçer, karakter kalır.",
    "Küçük adımlar da seni ileri götürür.",
    "En iyi cevap, kendi hikâyeni güzel yaşamaktır.",
)


@bot.tree.command(name="soz", description="Rastgele güzel ve havalı bir söz gönderir.")
async def soz(interaction: discord.Interaction):
    embed = discord.Embed(description=f"“{random.choice(QUOTES)}”", color=discord.Color.teal())
    embed.set_footer(text="Optimus Prime Bot söz arşivi")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="ping", description="Discord gecikmesini, interneti ve lag durumunu gösterir.")
async def ping(interaction: discord.Interaction):
    started = time.perf_counter()
    embed = discord.Embed(
        title="Bağlantı ve Lag Durumu",
        description="İnternet hızı ölçülüyor. Bu işlem birkaç saniye sürebilir.",
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed)
    message = await interaction.original_response()
    response_ms = (time.perf_counter() - started) * 1000
    gateway_ms = bot.latency * 1000 if bot.latency is not None else None

    embed.clear_fields()
    embed.description = "Bağlantı testi tamamlandı."
    embed.add_field(
        name="Discord gecikmesi",
        value=f"{gateway_ms:.0f} ms" if gateway_ms is not None else "Ölçülemedi",
        inline=True,
    )
    embed.add_field(name="Komut yanıt süresi", value=f"{response_ms:.0f} ms", inline=True)

    internet_status = "Kontrol edilemedi"
    internet_lag_ms = None
    try:
        result = await asyncio.wait_for(asyncio.to_thread(measure_internet_speed), timeout=45)
        internet_status = "Bağlı"
        internet_lag_ms = result["server_ping_ms"]
        embed.add_field(name="İndirme hızı", value=f"{result['download_mbps']:.2f} Mbps", inline=True)
        embed.add_field(name="Yükleme hızı", value=f"{result['upload_mbps']:.2f} Mbps", inline=True)
        embed.add_field(name="Test sunucusu ping'i", value=f"{result['server_ping_ms']:.0f} ms", inline=True)
        embed.set_footer(text=f"Test sunucusu: {result['server']}")
    except asyncio.TimeoutError:
        embed.description = "Discord gecikmesi ölçüldü; internet hız testi zaman aşımına uğradı."
    except Exception:
        logger.exception("/ping internet hız testi başarısız oldu")
        embed.description = "Discord gecikmesi ölçüldü; internet bağlantısı kontrol edilemedi."

    lag_detected = (
        gateway_ms is None
        or gateway_ms >= 150
        or internet_lag_ms is None
        or internet_lag_ms >= 150
    )
    embed.add_field(name="İnternet durumu", value=internet_status, inline=True)
    embed.add_field(name="Lag durumu", value="Var / yüksek gecikme" if lag_detected else "Yok / normal", inline=True)

    try:
        await message.edit(embed=embed)
    except discord.HTTPException:
        logger.exception("/ping sonucunu Discord mesajına yazamadı")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if message.guild is not None and isinstance(message.author, discord.Member):
        if not is_xp_disabled(message.guild.id, message.author.id) and not has_primus_role(message.author):
            total_xp = change_xp(message.guild.id, message.author.id, XP_PER_MESSAGE)
            await update_xp_role(message.author, total_xp)
    await maybe_auto_ship(message)
    await bot.process_commands(message)


@bot.event
async def on_member_join(member: discord.Member):
    if member.bot:
        return

    role = discord.utils.get(member.guild.roles, name="🔩 Protoform")
    if role is None:
        role = discord.utils.get(member.guild.roles, name="Protoform")
    if role is None:
        try:
            role = await member.guild.create_role(name="🔩 Protoform", reason="Yeni üye karşılama rolü")
        except discord.Forbidden:
            logger.warning("Protoform rolü oluşturulamadı; botun Rolleri Yönet yetkisi yok.")
            role = None
        except discord.HTTPException:
            logger.exception("Protoform rolü oluşturulurken Discord hatası")
            role = None

    if role is not None:
        try:
            await member.add_roles(role, reason="Yeni üyeye otomatik Protoform rolü")
        except discord.Forbidden:
            logger.warning("Protoform rolü verilemedi; bot rolünün hiyerarşisini kontrol edin.")
        except discord.HTTPException:
            logger.exception("Yeni üyeye Protoform rolü verilirken Discord hatası")

    welcome_channel = discord.utils.find(
        lambda channel: isinstance(channel, discord.TextChannel) and channel.name.casefold() == "sohbet",
        member.guild.text_channels,
    )
    if welcome_channel is None and isinstance(member.guild.system_channel, discord.TextChannel):
        welcome_channel = member.guild.system_channel
    if welcome_channel is not None:
        try:
            await welcome_channel.send(f"{member.mention} Hoşgeldin!")
        except discord.Forbidden:
            logger.warning("Yeni üye mesajı gönderilemedi: #%s", welcome_channel.name)
        except discord.HTTPException:
            logger.exception("Yeni üye mesajı gönderilirken Discord hatası")


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN bulunamadı. .env dosyasına bot tokenini ekleyin.")
    init_xp_db()
    start_http_server()
    bot.run(TOKEN)
