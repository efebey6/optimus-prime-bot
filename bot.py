import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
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
bot = commands.Bot(command_prefix="!", intents=intents)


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
    global SLASH_COMMANDS_SYNCED
    logger.info("Bot hazır: %s (%s)", bot.user, bot.user.id if bot.user else "?")
    if not SLASH_COMMANDS_SYNCED:
        try:
            synced = await bot.tree.sync()
            SLASH_COMMANDS_SYNCED = True
            logger.info("Slash komutları eşitlendi: %s komut", len(synced))
        except discord.HTTPException:
            logger.exception("Slash komutları Discord ile eşitlenemedi")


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


@bot.tree.command(name="yardım", description="Yardım merkezinin mevcut durumunu bildirir.")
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


@bot.command(name="ping", help="Bot gecikmesini, yanıt süresini ve internet hızını gösterir.")
async def ping(ctx: commands.Context):
    started = time.perf_counter()
    embed = discord.Embed(
        title="Bağlantı ve İnternet Testi",
        description="İnternet hızı ölçülüyor. Bu işlem birkaç saniye sürebilir.",
        color=discord.Color.blurple(),
    )
    message = await ctx.reply(embed=embed, mention_author=False)
    response_ms = (time.perf_counter() - started) * 1000
    gateway_ms = bot.latency * 1000 if bot.latency is not None else None

    embed.clear_fields()
    embed.description = "Test tamamlandı."
    embed.add_field(
        name="Discord gecikmesi",
        value=f"{gateway_ms:.0f} ms" if gateway_ms is not None else "Ölçülemedi",
        inline=True,
    )
    embed.add_field(name="Komut yanıt süresi", value=f"{response_ms:.0f} ms", inline=True)

    try:
        result = await asyncio.wait_for(asyncio.to_thread(measure_internet_speed), timeout=45)
        embed.add_field(name="İndirme hızı", value=f"{result['download_mbps']:.2f} Mbps", inline=True)
        embed.add_field(name="Yükleme hızı", value=f"{result['upload_mbps']:.2f} Mbps", inline=True)
        embed.add_field(name="Test sunucusu ping'i", value=f"{result['server_ping_ms']:.0f} ms", inline=True)
        embed.set_footer(text=f"Test sunucusu: {result['server']}")
    except asyncio.TimeoutError:
        embed.description = "Discord gecikmesi ölçüldü; internet hız testi 45 saniyede tamamlanmadı."
    except Exception:
        logger.exception("!ping internet hız testi başarısız oldu")
        embed.description = "Discord gecikmesi ölçüldü; internet hız testi şu anda başarısız oldu."

    try:
        await message.edit(embed=embed)
    except discord.HTTPException:
        logger.exception("!ping sonucunu Discord mesajına yazamadı")


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN bulunamadı. .env dosyasına bot tokenini ekleyin.")
    start_http_server()
    bot.run(TOKEN)
