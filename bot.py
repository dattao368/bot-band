import discord
from discord.ext import commands, tasks
import json
import datetime

# =========================
# TOKEN
# =========================
import os
TOKEN = os.getenv("TOKEN")


# =========================
# INTENTS
# =========================
intents = discord.Intents.default()
intents.message_content = True
intents.reactions = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

# =========================
# CONFIG
# =========================

# 🌱 Nông sản Play Together
NONG_SAN = [
    "bí ngô", "dưa hấu", "dừa", "xoài",
    "đậu thần", "khế", "táo đường", "trái cổ đại"
]

# 🌦 Thời tiết Play Together
THOI_TIET = [
    "mưa", "bão", "tuyết", "bão tuyết",
    "sương mù", "sương sớm",
    "ánh trăng", "cực quang",
    "gió", "gió cát", "nắng nóng"
]

# =========================
# ROLE PING (thay ID role của bạn)
# =========================
ROLE_NONG_SAN_ID = 1466867425159938151
ROLE_THOI_TIET_ID = 1466867425159938151

# =========================
# EMOJI (bạn tự thay ID emoji Discord)
# =========================
REPORT_EMOJI = "🚫"
CONFIRM_EMOJI = "✅"

# Ví dụ emoji custom:
# REPORT_EMOJI = "<:band:123456789012345678>"
# CONFIRM_EMOJI = "<:ok:123456789012345678>"

# =========================
# SYSTEM SETTINGS
# =========================
REPORT_LIMIT = 5
REPORT_EXPIRE_SECONDS = 60

TIMEOUT_MINUTES = 30

START_REPUTATION = 100
REP_PENALTY = 10
REP_REWARD = 2
REP_RESTORE = 5

DATA_FILE = "uytin.json"

MOD_ROLE_NAME = "Mod"
LOG_CHANNEL_NAME = "log"

# =========================
# LOAD / SAVE DATA
# =========================

def load_data():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_data():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(uytin_data, f, indent=4)

uytin_data = load_data()

# =========================
# REPUTATION FUNCTIONS
# =========================

def get_user(uid):
    uid = str(uid)
    if uid not in uytin_data:
        uytin_data[uid] = {
            "rep": START_REPUTATION,
            "ban_count": 0,
            "unban_time": None
        }
    return uytin_data[uid]

def change_rep(uid, amount):
    user = get_user(uid)
    user["rep"] += amount
    save_data()

# =========================
# LOGGING
# =========================

async def send_log(guild, text):
    channel = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if channel:
        await channel.send(text)

# =========================
# BAN ESCALATION
# =========================

async def temp_ban(member):
    user = get_user(member.id)
    ban_count = user["ban_count"]

    if ban_count == 0:
        days = 3
    elif ban_count == 1:
        days = 7
    else:
        days = 30

    user["ban_count"] += 1

    unban_time = discord.utils.utcnow() + datetime.timedelta(days=days)
    user["unban_time"] = unban_time.isoformat()

    save_data()

    await member.ban(reason=f"Uy tín dưới 70 → Ban {days} ngày")
    return days

# =========================
# AUTO UNBAN TASK
# =========================

@tasks.loop(minutes=5)
async def auto_unban():
    now = discord.utils.utcnow()

    for guild in bot.guilds:
        bans = await guild.bans()

        for ban_entry in bans:
            user_obj = ban_entry.user
            uid = str(user_obj.id)

            if uid in uytin_data:
                info = uytin_data[uid]

                if info["unban_time"]:
                    unban_time = datetime.datetime.fromisoformat(info["unban_time"])

                    if now >= unban_time:
                        await guild.unban(user_obj, reason="Hết hạn ban")

                        info["rep"] += REP_RESTORE
                        info["unban_time"] = None
                        save_data()

                        await send_log(
                            guild,
                            f"✅ Unban <@{uid}> và cộng +5 uy tín"
                        )

# =========================
# TRACKING BÁO
# =========================

bao_messages = {}

# =========================
# ON MESSAGE (Nông sản + Thời tiết)
# =========================

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    content = message.content.lower()

    found_type = None
    found_name = None
    ping_role = None

    # ===== Check Nông sản =====
    for item in NONG_SAN:
        if item in content:
            found_type = "NÔNG SẢN"
            found_name = item
            ping_role = f"<@&{ROLE_NONG_SAN_ID}>"
            break

    # ===== Check Thời tiết =====
    if not found_name:
        for weather in THOI_TIET:
            if weather in content:
                found_type = "THỜI TIẾT"
                found_name = weather
                ping_role = f"<@&{ROLE_THOI_TIET_ID}>"
                break

    if not found_name:
        await bot.process_commands(message)
        return

    rep = get_user(message.author.id)["rep"]

    # Uy tín thấp → không ping
    if rep < 90:
        await message.channel.send(
            f"⚠️ {message.author.mention} uy tín thấp ({rep}) nên không được ping cộng đồng."
        )
        return

    notify = await message.channel.send(
        f"📢 **{found_type}: {found_name.upper()} xuất hiện!**\n"
        f"Người báo: {message.author.mention} (Uy tín: {rep})\n"
        f"{ping_role}\n\n"
        f"{CONFIRM_EMOJI} Nếu đúng hãy thả emoji\n"
        f"{REPORT_EMOJI} Nếu sai Mod hãy report (hết hạn {REPORT_EXPIRE_SECONDS}s)"
    )

    await notify.add_reaction(CONFIRM_EMOJI)
    await notify.add_reaction(REPORT_EMOJI)

    bao_messages[notify.id] = {
        "author": message.author,
        "time": discord.utils.utcnow(),
        "confirmed": False
    }

    await bot.process_commands(message)

# =========================
# REACTION HANDLER
# =========================

@bot.event
async def on_reaction_add(reaction, user):
    if user.bot:
        return

    msg = reaction.message

    if msg.id not in bao_messages:
        return

    data = bao_messages[msg.id]
    offender = data["author"]

    # Check hết hạn report
    created_time = data["time"]
    if (discord.utils.utcnow() - created_time).total_seconds() > REPORT_EXPIRE_SECONDS:
        return

    guild = msg.guild
    member = guild.get_member(offender.id)

    # ===== CONFIRM đúng +2 =====
    if str(reaction.emoji) == CONFIRM_EMOJI and not data["confirmed"]:
        change_rep(offender.id, REP_REWARD)
        data["confirmed"] = True

        rep_now = get_user(offender.id)["rep"]
        await send_log(guild, f"✅ {offender.mention} báo đúng → +2 uy tín ({rep_now})")

    # ===== REPORT chỉ Mod =====
    if str(reaction.emoji) == REPORT_EMOJI:

        mod_role = discord.utils.get(guild.roles, name=MOD_ROLE_NAME)
        if mod_role not in user.roles:
            return

        if reaction.count >= REPORT_LIMIT:

            if not member:
                return

            # Timeout
            until = discord.utils.utcnow() + datetime.timedelta(minutes=TIMEOUT_MINUTES)
            await member.timeout(until, reason="Báo sai nông sản/thời tiết")

            # Trừ uy tín
            change_rep(member.id, -REP_PENALTY)
            rep_now = get_user(member.id)["rep"]

            await msg.channel.send(
                f"🚫 {member.mention} bị report đủ vote!\n"
                f"⏳ Timeout 30 phút\n"
                f"⭐ Uy tín còn: **{rep_now}**"
            )

            await send_log(guild, f"🚫 {member.mention} báo sai → -10 uy tín ({rep_now})")

            # Uy tín <70 → Ban thật
            if rep_now < 70:
                days = await temp_ban(member)

                await msg.channel.send(
                    f"🔥 {member.mention} uy tín dưới 70 → BAN {days} ngày"
                )

                await send_log(guild, f"🔥 {member.mention} bị BAN {days} ngày")

            del bao_messages[msg.id]

# =========================
# COMMAND: !uytin
# =========================

@bot.command()
async def uytin(ctx, member: discord.Member = None):
    if not member:
        member = ctx.author

    rep = get_user(member.id)["rep"]
    await ctx.send(f"⭐ Uy tín của {member.mention}: **{rep}**")

# =========================
# READY
# =========================

@bot.event
async def on_ready():
    print("✅ Bot đã online!")
    auto_unban.start()

bot.run(TOKEN)
