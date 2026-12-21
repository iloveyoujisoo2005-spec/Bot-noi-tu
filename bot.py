import asyncio
import os
import random
import re
import sqlite3
import threading
from aiohttp import web
import discord
from discord.ext import commands

TOKEN = (os.getenv("DISCORD_TOKEN") or "").strip()
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip() or None  # Tùy chọn: postgresql://...
TUDIEN_FILE = "tudien.txt"
DELETE_AFTER = 5

DIEM_CONG = 1
DIEM_TRU = 1
DIEM_THANG = 3  # Thưởng thêm cho người nối từ cuối cùng khi không ai nối tiếp được (đặt 0 nếu không thưởng)
SO_GOI_Y = 5

TU_CAM = {
    "dit", "du", "dm", "dmm", "vl", "vcl", "cc", "cl", "lon", "cac", "buoi",
    "địt", "đụ", "đm", "đmm", "lồn", "cặc", "buồi", "chó", "đĩ", "khốn", "óc chó",
}

if not TOKEN:
    raise ValueError("Thiếu hoặc rỗng biến môi trường DISCORD_TOKEN")

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
io_lock = threading.Lock()
health_started = False

# ==========================================
# LƯU ĐIỂM & TỪ ĐIỂN (PostgreSQL nếu có DATABASE_URL, fallback SQLite + tudien.txt)
# ==========================================
USE_POSTGRES = bool(DATABASE_URL)
pg_pool = None
sqlite_conn = None
sqlite_cursor = None

if not USE_POSTGRES:
    sqlite_conn = sqlite3.connect("noitu.db", check_same_thread=False)
    sqlite_cursor = sqlite_conn.cursor()
    sqlite_cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS diem (
            user_id BIGINT PRIMARY KEY,
            ten TEXT,
            so_diem BIGINT DEFAULT 0
        )
        """
    )
    sqlite_conn.commit()


def chuan_hoa_tu(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def tai_tudien_file() -> set[str]:
    with io_lock:
        if not os.path.exists(TUDIEN_FILE):
            with open(TUDIEN_FILE, "w", encoding="utf-8"):
                pass
            return set()
        with open(TUDIEN_FILE, "r", encoding="utf-8") as f:
            return {w for line in f if (w := chuan_hoa_tu(line))}


def ghi_them_tu_tudien_file(word: str) -> None:
    with io_lock:
        need_newline = False
        if os.path.exists(TUDIEN_FILE) and os.path.getsize(TUDIEN_FILE) > 0:
            with open(TUDIEN_FILE, "rb") as rf:
                rf.seek(-1, os.SEEK_END)
                need_newline = rf.read(1) != b"\n"
        with open(TUDIEN_FILE, "a", encoding="utf-8") as f:
            if need_newline:
                f.write("\n")
            f.write(f"{word}\n")


tudien: set[str] = tai_tudien_file()


async def init_db() -> None:
    global pg_pool, tudien
    file_words = tai_tudien_file()

    if not USE_POSTGRES:
        tudien = file_words
        return

    import asyncpg

    pg_pool = await asyncpg.create_pool(dsn=DATABASE_URL, min_size=1, max_size=5)
    async with pg_pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS diem (
                user_id BIGINT PRIMARY KEY,
                ten TEXT,
                so_diem BIGINT NOT NULL DEFAULT 0
            )
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tudien (
                tu TEXT PRIMARY KEY
            )
            """
        )

        if file_words:
            await conn.executemany(
                "INSERT INTO tudien (tu) VALUES ($1) ON CONFLICT (tu) DO NOTHING",
                [(w,) for w in file_words],
            )

        rows = await conn.fetch("SELECT tu FROM tudien")
        db_words = {chuan_hoa_tu(r["tu"]) for r in rows if r["tu"]}

        missing_in_file = sorted(db_words - file_words)
        for w in missing_in_file:
            ghi_them_tu_tudien_file(w)

        tudien = db_words | file_words


async def them_tu_vao_he_thong(word: str) -> None:
    ghi_them_tu_tudien_file(word)
    if USE_POSTGRES and pg_pool is not None:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO tudien (tu) VALUES ($1) ON CONFLICT (tu) DO NOTHING",
                word,
            )
    tudien.add(word)


async def cap_nhat_diem(user: discord.abc.User, delta: int) -> int:
    if USE_POSTGRES and pg_pool is not None:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO diem (user_id, ten, so_diem)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id)
                DO UPDATE SET
                    ten = EXCLUDED.ten,
                    so_diem = diem.so_diem + EXCLUDED.so_diem
                RETURNING so_diem
                """,
                user.id,
                user.display_name,
                delta,
            )
            return int(row["so_diem"])

    with io_lock:
        sqlite_cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user.id,))
        row = sqlite_cursor.fetchone()
        if row is None:
            diem_moi = delta
            sqlite_cursor.execute(
                "INSERT INTO diem (user_id, ten, so_diem) VALUES (?, ?, ?)",
                (user.id, user.display_name, diem_moi),
            )
        else:
            diem_moi = row[0] + delta
            sqlite_cursor.execute(
                "UPDATE diem SET ten = ?, so_diem = ? WHERE user_id = ?",
                (user.display_name, diem_moi, user.id),
            )
        sqlite_conn.commit()
        return diem_moi


async def lay_diem(user_id: int) -> int:
    if USE_POSTGRES and pg_pool is not None:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT so_diem FROM diem WHERE user_id = $1", user_id)
            return int(row["so_diem"]) if row else 0

    with io_lock:
        sqlite_cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user_id,))
        row = sqlite_cursor.fetchone()
        return row[0] if row else 0


async def lay_bxh(limit: int = 10) -> list[tuple[str, int]]:
    if USE_POSTGRES and pg_pool is not None:
        async with pg_pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT ten, so_diem FROM diem ORDER BY so_diem DESC, user_id ASC LIMIT $1",
                limit,
            )
            return [(r["ten"], int(r["so_diem"])) for r in rows]

    with io_lock:
        sqlite_cursor.execute(
            "SELECT ten, so_diem FROM diem ORDER BY so_diem DESC, user_id ASC LIMIT ?",
            (limit,),
        )
        return sqlite_cursor.fetchall()


def la_tu_hop_le_de_them(word: str) -> tuple[bool, str]:
    if not word or len(word) < 2:
        return False, "từ quá ngắn"
    parts = word.split(" ")
    if len(parts) < 2:
        return False, "cần ít nhất 2 tiếng để nối từ"
    if not re.fullmatch(
        r"[a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ ]+",
        word,
    ):
        return False, "chứa ký tự đặc biệt hoặc số"
    if word in TU_CAM or any(p in TU_CAM for p in parts):
        return False, "chứa từ ngữ không phù hợp"
    return True, ""


def lay_ds_noi_tiep(chu_cuoi_can: str, da_dung: set[str]) -> list[str]:
    return [
        tu
        for tu in tudien
        if tu not in da_dung and tu.split(" ")[0] == chu_cuoi_can
    ]


def lay_goi_y(game: dict, limit: int = SO_GOI_Y) -> tuple[str, list[str]]:
    chu_cuoi_can = game["hien_tai"].split(" ")[-1]
    ung_vien = lay_ds_noi_tiep(chu_cuoi_can, game["da_dung"])
    if not ung_vien:
        return chu_cuoi_can, []
    random.shuffle(ung_vien)
    return chu_cuoi_can, ung_vien[:limit]


async def gui_tam(ctx_or_channel, content: str, delay: int = DELETE_AFTER) -> None:
    msg = await ctx_or_channel.send(content)
    await asyncio.sleep(delay)
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        pass


async def start_health_server() -> None:
    global health_started
    if health_started:
        return
    health_started = True

    app = web.Application()
    app.router.add_get("/", lambda req: web.Response(text="Bot is running!"))
    app.router.add_get("/health", lambda req: web.Response(text="ok"))
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    try:
        await site.start()
        print(f"Health server đang chạy ở cổng {port}")
    except OSError as e:
        health_started = False
        print(f"Không mở được health server cổng {port}: {e}")


games: dict[int, dict] = {}


@bot.event
async def setup_hook():
    print(f"DISCORD_TOKEN length: {len(TOKEN)}")
    await start_health_server()
    await init_db()


@bot.event
async def on_ready():
    await start_health_server()
    mode = "PostgreSQL" if USE_POSTGRES else "SQLite (noitu.db)"
    print(f"Bot đã đăng nhập: {bot.user} (ID: {bot.user.id}) | DB: {mode} | Từ điển: {len(tudien)} từ")


@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CommandNotFound):
        return
    print(f"Lỗi lệnh {ctx.command}: {error}")


@bot.command(name="batdau")
async def batdau(ctx: commands.Context, *, tu_khoi_dau: str | None = None):
    if not tudien:
        await gui_tam(ctx, "❌ Từ điển đang trống! Dùng `!them <từ>` để thêm từ trước.")
        return

    if tu_khoi_dau is None:
        tu_dau = random.choice(list(tudien))
    else:
        tu_dau = chuan_hoa_tu(tu_khoi_dau)
        if tu_dau not in tudien:
            await gui_tam(ctx, f"❌ Từ **{tu_dau}** không có trong từ điển, không thể bắt đầu!")
            return

    games[ctx.channel.id] = {
        "hien_tai": tu_dau,
        "da_dung": {tu_dau},
        "nguoi_choi_cuoi": None,
    }
    cuoi = tu_dau.split(" ")[-1]
    await ctx.send(
        f"🎮 Bắt đầu nối từ! Từ đầu tiên: **{tu_dau}** — hãy nối từ bắt đầu bằng **{cuoi}**."
    )


@bot.command(name="dung", aliases=["stop"])
async def dung(ctx: commands.Context):
    game = games.pop(ctx.channel.id, None)
    if not game:
        await gui_tam(ctx, "ℹ️ Hiện không có ván nối từ nào đang chạy ở kênh này.")
        return
    winner: discord.Member | None = game.get("nguoi_choi_cuoi")
    if winner is not None:
        await ctx.send(
            f"🛑 Đã dừng ván nối từ (từ cuối cùng: **{game['hien_tai']}**).\n"
            f"🎉 Chúc mừng {winner.mention} đã là người nối từ cuối cùng!"
        )
    else:
        await ctx.send(f"🛑 Đã dừng ván nối từ (từ cuối cùng: **{game['hien_tai']}**).")


@bot.command(name="themtu", aliases=["them"])
async def themtu(ctx: commands.Context, *, tu_moi: str | None = None):
    if not tu_moi:
        await gui_tam(ctx, "⚠️ Cú pháp: `!them <từ cần thêm>`")
        return

    word = chuan_hoa_tu(tu_moi)
    hop_le, ly_do = la_tu_hop_le_de_them(word)
    if not hop_le:
        await gui_tam(ctx, f"❌ Từ **{word}** không hợp lệ ({ly_do}), không thêm vào từ điển được.")
        return

    if word in tudien:
        await gui_tam(ctx, f"ℹ️ Từ **{word}** đã có sẵn trong từ điển.")
        return

    await them_tu_vao_he_thong(word)
    await gui_tam(ctx, f"✅ Đã thêm từ **{word}** vào từ điển (hợp lệ ngay cho ván này và các ván sau).")


@bot.command(name="tudien")
async def xem_tudien(ctx: commands.Context):
    await ctx.send(f"📚 Từ điển hiện có **{len(tudien)}** từ.")


@bot.command(name="goiy", aliases=["hint", "gy"])
async def goiy(ctx: commands.Context):
    game = games.get(ctx.channel.id)
    if not game:
        await gui_tam(ctx, "ℹ️ Hiện không có ván nối từ nào đang chạy ở kênh này.")
        return

    chu_cuoi_can, ds_goi_y = lay_goi_y(game)
    if not ds_goi_y:
        await gui_tam(
            ctx,
            f"😅 Hết từ gợi ý bắt đầu bằng **{chu_cuoi_can}** (hoặc đã dùng hết). Dùng `!them <từ>` hoặc `!dung`.",
        )
        return

    formatted = ", ".join(f"**{tu}**" for tu in ds_goi_y)
    await gui_tam(
        ctx,
        f"💡 Gợi ý nối tiếp **{chu_cuoi_can}**: {formatted}",
        delay=10,
    )


@bot.command(name="diem")
async def diem(ctx: commands.Context, member: discord.Member | None = None):
    target = member or ctx.author
    so_diem = await lay_diem(target.id)
    await ctx.send(f"📊 Điểm của **{target.display_name}**: **{so_diem}**")


@bot.command(name="bxh")
async def bxh(ctx: commands.Context):
    rows = await lay_bxh(10)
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
        diem_moi = await cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(
            message.channel,
            f"❌ **{message.author.display_name}** nhập **{tu_nguoi_choi}** không có trong từ điển! (-{DIEM_TRU} điểm, hiện tại: {diem_moi})",
        )
        return

    if parts[0] != chu_cuoi_can:
        diem_moi = await cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(
            message.channel,
            f"❌ Sai luật nối! Cần bắt đầu bằng **{chu_cuoi_can}**. (-{DIEM_TRU} điểm, hiện tại: {diem_moi})",
        )
        return

    if tu_nguoi_choi in game["da_dung"]:
        diem_moi = await cap_nhat_diem(message.author, -DIEM_TRU)
        await gui_tam(
            message.channel,
            f"❌ Từ **{tu_nguoi_choi}** đã được dùng trong ván này! (-{DIEM_TRU} điểm, hiện tại: {diem_moi})",
        )
        return

    game["hien_tai"] = tu_nguoi_choi
    game["da_dung"].add(tu_nguoi_choi)
    game["nguoi_choi_cuoi"] = message.author
    diem_moi = await cap_nhat_diem(message.author, DIEM_CONG)

    tieng_cuoi_moi = parts[-1]
    con_tu_noi_tiep = bool(lay_ds_noi_tiep(tieng_cuoi_moi, game["da_dung"]))

    if not con_tu_noi_tiep:
        games.pop(message.channel.id, None)
        if DIEM_THANG > 0:
            diem_moi = await cap_nhat_diem(message.author, DIEM_THANG)
            thuong_text = f" (+{DIEM_THANG} thưởng thắng, tổng: {diem_moi})"
        else:
            thuong_text = f" (tổng: {diem_moi})"
        await message.channel.send(
            f"✅ **{tu_nguoi_choi}** hợp lệ! Không còn từ nào bắt đầu bằng **{tieng_cuoi_moi}** để nối tiếp.\n"
            f"🏆 **Ván kết thúc!** Chúc mừng {message.author.mention} đã chiến thắng{thuong_text}!"
        )
        return

    await gui_tam(
        message.channel,
        f"✅ **{tu_nguoi_choi}** hợp lệ! +{DIEM_CONG} điểm cho **{message.author.display_name}** (tổng: {diem_moi}) — nối tiếp bằng **{tieng_cuoi_moi}**.",
    )


bot.run(TOKEN)
