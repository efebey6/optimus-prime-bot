import asyncio
import logging
import os
import time

import discord
import speedtest
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("optimus-prime-bot")

TOKEN = os.getenv("DISCORD_TOKEN")
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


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
    logger.info("Bot hazır: %s (%s)", bot.user, bot.user.id if bot.user else "?")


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
    bot.run(TOKEN)
