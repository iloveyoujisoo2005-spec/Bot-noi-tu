import asyncio
import os
import random
import re
import sqlite3
import threading
from aiohttp import web
import discord
from discord.ext import commands

TOKEN = os.environ["DISCORD_TOKEN"]
TUDIEN_FILE = "tudien.txt"
DELETE_AFTER = 5

DIEM_CONG = 1
DIEM_TRU = 1

TU_CAM = {
    "dit", "du", "dm", "dmm", "vl", "vcl", "cc", "cl", "lon", "cac", "buoi",
    "địt", "đụ", "đm", "đmm", "lồn", "cặc", "buồi", "chó", "đĩ", "khốn", "óc chó",
}

intents = discord.Intents.default()
intents.message_content = True
async def _health_handler(request):
    return web.Response(text="Bot is running!")

def _run_web_server():
    port = int(os.environ.get("PORT", 10000))
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = web.Application()
    app.router.add_get("/", _health_handler)

    runner = web.AppRunner(app)
    loop.run_until_complete(runner.setup())
    site = web.TCPSite(runner, "0.0.0.0", port)
    loop.run_until_complete(site.start())
    loop.run_forever()

def start_keep_alive():
    t = threading.Thread(target=_run_web_server, daemon=True)
    t.start()
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
io_lock = threading.Lock()
health_started = False

conn = sqlite3.connect("noitu.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS diem (
        user_id INTEGER PRIMARY KEY,
        ten TEXT,
        so_diem INTEGER DEFAULT 0
    )
""")
conn.commit()


def chuan_hoa_tu(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def tai_tudien() -> set[str]:
    with io_lock:
        if not os.path.exists(TUDIEN_FILE):
            with open(TUDIEN_FILE, "w", encoding="utf-8"):
                pass
            return set()
        with open(TUDIEN_FILE, "r", encoding="utf-8") as f:
            return {w for line in f if (w := chuan_hoa_tu(line))}


def ghi_them_tu_tudien(word: str) -> None:
    with io_lock:
        with open(TUDIEN_FILE, "a", encoding="utf-8") as f:
            if os.path.exists(TUDIEN_FILE) and os.path.getsize(TUDIEN_FILE) > 0:
                with open(TUDIEN_FILE, "rb") as rf:
                    rf.seek(-1, os.SEEK_END)
                    if rf.read(1) != b"\n":
                        f.write("\n")
            f.write(f"{word}\n")


tudien: set[str] = tai_tudien()


def la_tu_hop_le_de_them(word: str) -> tuple[bool, str]:
    if not word or len(word) < 2:
        return False, "từ quá ngắn"
    parts = word.split(" ")
    if len(parts) < 2:
        return False, "cần ít nhất 2 tiếng để nối từ"
    if not re.fullmatch(r"[a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ ]+", word):
        return False, "chứa ký tự đặc biệt hoặc số"
    if word in TU_CAM or any(p in TU_CAM for p in parts):
        return False, "chứa từ ngữ không phù hợp"
    return True, ""


def cap_nhat_diem(user: discord.abc.User, delta: int) -> int:
    with io_lock:
        cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user.id,))
        row = cursor.fetchone()
        if row is None:
            diem_moi = delta
            cursor.execute(
                "INSERT INTO diem (user_id, ten, so_diem) VALUES (?, ?, ?)",
                (user.id, user.display_name, diem_moi),
            )
        else:
            diem_moi = row[0] + delta
            cursor.execute(
                "UPDATE diem SET ten = ?, so_diem = ? WHERE user_id = ?",
                (user.display_name, diem_moi, user.id),
            )
        conn.commit()
        return diem_moi


def lay_diem(user_id: int) -> int:
    with io_lock:
        cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        return row[0] if row else 0


def lay_bxh(limit: int = 10) -> list[tuple[str, int]]:
    with io_lock:
        cursor.execute(
            "SELECT ten, so_diem FROM diem ORDER BY so_diem DESC, user_id ASC LIMIT ?",
            (limit,),
        )
        return cursor.fetchall()


async def gui_tam(ctx_or_channel, content: str, delay: int = DELETE_AFTER) -> None:
    msg = await ctx_or_channel.send(content)
    await asyncio.sleep(delay)
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        pass


async def start_health_server() -> None:
    app = web.Application()
    app.router.add_get("/", lambda req: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    try:
        await site.start()
    except OSError:
        pass

games: dict[int, dict] = {}


@bot.event
async def on_ready():
    global health_started
    if not health_started:
        health_started = True
        bot.loop.create_task(start_health_server())
    print(f"Bot đã đăng nhập: {bot.user} (ID: {bot.user.id})")


@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CommandNotFound):
        return
    raise error


@bot.command(name="batdau")
async def batdau(ctx: commands.Context, *, tu_khoi_dau: str | None = None):
    global tudien
    if not tudien:
        tudien = tai_tudien()

    if tu_khoi_dau is None:
        if not tudien:
            await gui_tam(ctx, "❌ Từ điển (`tudien.txt`) đang trống! Dùng `!themtu <từ>` để thêm từ trước.")
            return
        tu_dau = random.choice(list(tudien))
    else:
        tu_dau = chuan_hoa_tu(tu_khoi_dau)
        if tu_dau not in tudien:
            await gui_tam(ctx, f"❌ Từ **{tu_dau}** không có trong từ điển, không thể bắt đầu!")
            return

    games[ctx.channel.id] = {"hien_tai": tu_dau, "da_dung": {tu_dau}}
    cuoi = tu_dau.split(" ")[-1]
    await ctx.send(
        ctx,
        f"🎮 Bắt đầu nối từ! Từ đầu tiên: **{tu_dau}** — hãy nối từ bắt đầu bằng **{cuoi}**."
    )


@bot.command(name="dung", aliases=["stop"])
async def dung(ctx: commands.Context):
    game = games.pop(ctx.channel.id, None)
    if not game:
        await gui_tam(ctx, "ℹ️ Hiện không có ván nối từ nào đang chạy ở kênh này.")
        return
    await ctx.send(f"🛑 Đã dừng ván nối từ (từ cuối cùng: **{game['hien_tai']}**).")


@bot.command(name="themtu", aliases=["them"])
async def themtu(ctx: commands.Context, *, tu_moi: str | None = None):
    global tudien
    if not tu_moi:
        await gui_tam(ctx, "⚠️ Cú pháp: `!themtu <từ cần thêm>`")
        return

    word = chuan_hoa_tu(tu_moi)
    hop_le, ly_do = la_tu_hop_le_de_them(word)
    if not hop_le:
        await gui_tam(ctx, f"❌ Từ **{word}** không hợp lệ ({ly_do}), không thêm vào từ điển được.")
        return

    if word in tudien:
        await gui_tam(ctx, f"ℹ️ Từ **{word}** đã có sẵn trong `tudien.txt`.")
        return

    ghi_them_tu_tudien(word)
    tudien.add(word)
    await gui_tam(ctx, f"✅ Đã thêm từ **{word}** vào `tudien.txt`.")


@bot.command(name="diem")
async def diem(ctx: commands.Context, member: discord.Member | None = None):
    target = member or ctx.author
    await ctx.send(f"📊 Điểm của **{target.display_name}**: **{lay_diem(target.id)}**")


@bot.command(name="bxh")
async def bxh(ctx: commands.Context):
    rows = lay_bxh(10)
    if not rows:
        await ctx.send("🏆 Chưa có dữ liệu bảng xếp hạng.")
        return
    lines = ["🏆 **Bảng xếp hạng nối từ (Top 10)**"]
    for idx, (ten, so_diem) in enumerate(rows, start=1):
        lines.append(f"{idx}. **{ten}** — {so_diem} điểm")
    await ctx.send("\n".join(lines))


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if message.content.startswith("!"):
        await bot.process_commands(message)
        return

    game = games.get(message.channel.id)
    if not game:
        return

    tu_nguoi_choi = chuan_hoa_tu(message.content)
    if not tu_nguoi_choi:
        return

    chu_cuoi_can = game["hien_tai"].split(" ")[-1]
    parts = tu_nguoi_choi.split(" ")

    if tu_nguoi_choi not in tudien:
        diem_moi = cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(message.channel, f"❌ **{message.author.display_name}** nhập **{tu_nguoi_choi}** không có trong từ điển! (-{DIEM_TRU} điểm, hiện tại: {diem_moi})")
        return

    if parts[0] != chu_cuoi_can:
        diem_moi = cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(message.channel, f"❌ Sai luật nối! Cần bắt đầu bằng **{chu_cuoi_can}**. (-{DIEM_TRU} điểm, hiện tại: {diem_moi})")
        return

    if tu_nguoi_choi in game["da_dung"]:
        diem_moi = cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(message.channel, f"❌ Từ **{tu_nguoi_choi}** đã được dùng trong ván này! (-{DIEM_TRU} điểm, hiện tại: {diem_moi})")
        return

    game["hien_tai"] = tu_nguoi_choi
    game["da_dung"].add(tu_nguoi_choi)
    diem_moi = cap_nhat_diem(message.author, DIEM_CONG)
    await gui_tam(message.channel, f"✅ **{tu_nguoi_choi}** hợp lệ! +{DIEM_CONG} điểm cho **{message.author.display_name}** (tổng: {diem_moi}) — nối tiếp bằng **{parts[-1]}**.")

start_keep_alive()

bot.run(TOKEN)
