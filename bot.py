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
            commands_to_republish = bot.tree.get_commands()
            command_names = ", ".join(f"/{command.name}" for command in commands_to_republish)
            logger.info("Tüm sunucu ve global slash komutları temizlenip yeniden yayımlanacak: %s", command_names)

            failed_guild_syncs = []
            for guild in bot.guilds:
                try:
                    bot.tree.clear_commands(guild=guild)
                    await bot.tree.sync(guild=guild)
                    logger.info("Sunucuya özel slash komutları temizlendi: %s (%s)", guild.name, guild.id)
                except discord.HTTPException:
                    failed_guild_syncs.append(guild.id)
                    logger.exception("Sunucuya özel slash komutları temizlenemedi: %s (%s)", guild.name, guild.id)

            bot.tree.clear_commands(guild=None)
            await bot.tree.sync()
            for command in commands_to_republish:
                bot.tree.add_command(command)

            synced = await bot.tree.sync()
            synced_names = ", ".join(f"/{command.name}" for command in synced)
            logger.info("Global slash komutları silinip yeniden yayımlandı: %s komut (%s)", len(synced), synced_names)
            for guild in bot.guilds:
                try:
                    bot.tree.copy_global_to(guild=guild)
                    guild_synced = await bot.tree.sync(guild=guild)
                    logger.info("Sunucu slash komutları yeniden yayımlandı: %s (%s), %s komut", guild.name, guild.id, len(guild_synced))
                except discord.HTTPException:
                    failed_guild_syncs.append(guild.id)
                    logger.exception("Sunucu slash komutları yayımlanamadı: %s (%s)", guild.name, guild.id)
            SLASH_COMMANDS_SYNCED = not failed_guild_syncs
            if failed_guild_syncs:
                logger.error("Temizlenemeyen veya yayımlanamayan sunucu sayısı: %s; yeniden denenecek.", len(set(failed_guild_syncs)))
        except discord.HTTPException:
            logger.exception("Slash komutları Discord'da silinip yeniden yayımlanamadı")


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
