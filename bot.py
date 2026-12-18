import os
import random
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import discord
from discord.ext import commands

TOKEN = os.environ["DISCORD_TOKEN"]

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# --- SQLite ---
conn = sqlite3.connect("noitu.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute(
    "CREATE TABLE IF NOT EXISTS diem ("
    "user_id INTEGER PRIMARY KEY, "
    "ten TEXT, "
    "so_diem INTEGER DEFAULT 0)"
)
conn.commit()


def doi_diem(user_id: int, ten: str, delta: int) -> int:
    cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        moi = delta
        cursor.execute(
            "INSERT INTO diem (user_id, ten, so_diem) VALUES (?, ?, ?)",
            (user_id, ten, moi),
        )
    else:
        moi = row[0] + delta
        cursor.execute(
            "UPDATE diem SET ten = ?, so_diem = ? WHERE user_id = ?",
            (ten, moi, user_id),
        )
    conn.commit()
    return moi


# --- Từ điển (tự nạp nếu có tu_dien.txt, không có thì vẫn chạy) ---
def tai_tu_dien() -> set[str]:
    path = "tu_dien.txt"
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        return {line.strip().lower() for line in f if line.strip()}


TU_DIEN = tai_tu_dien()
TU_KHOI_DAU_MAC_DINH = [
    "con mèo", "bầu trời", "dòng sông", "hoa hồng", "ánh nắng",
    "ngôi sao", "mặt trăng", "cơn gió", "cánh diều", "mùa thu",
]

# --- Trạng thái ván theo kênh (channel_id) ---
# { channel_id: {"hien_tai": "con mèo", "da_dung": {"con mèo"}} }
VAN_CHOI: dict[int, dict] = {}
DELETE_SECONDS = 5


@bot.event
async def on_ready():
    print(f"Bot đã online với tên: {bot.user}", flush=True)
    print("BOT_STARTED", flush=True)


@bot.command(name="start")
async def start_game(ctx: commands.Context, *, tu_nhap: str = None):
    if tu_nhap:
        tu = " ".join(tu_nhap.strip().lower().split())
        if len(tu.split()) != 2:
            await ctx.send(
                "Từ khởi đầu phải gồm đúng 2 tiếng (ví dụ: `!start bầu trời`).",
                delete_after=DELETE_SECONDS,
            )
            return
        if TU_DIEN and tu not in TU_DIEN:
            await ctx.send(
                f"Từ **{tu}** không có trong từ điển.",
                delete_after=DELETE_SECONDS,
            )
            return
    else:
        if TU_DIEN:
            tu_2_tieng = [t for t in TU_DIEN if len(t.split()) == 2]
            tu = random.choice(tu_2_tieng) if tu_2_tieng else random.choice(list(TU_DIEN))
        else:
            tu = random.choice(TU_KHOI_DAU_MAC_DINH)

    VAN_CHOI[ctx.channel.id] = {"hien_tai": tu, "da_dung": {tu}}
    await ctx.send(f"Bắt đầu nối từ! Từ đầu tiên: **{tu}**")


@bot.command(name="diem")
async def xem_diem(ctx: commands.Context, member: discord.Member = None):
    target = member or ctx.author
    cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (target.id,))
    row = cursor.fetchone()
    if row is None:
        await ctx.send(f"**{target.display_name}** chưa có điểm (0 điểm).")
        return
    await ctx.send(f"**{target.display_name}** hiện có **{row[0]}** điểm.")


@bot.command(name="bxh")
async def bang_xep_hang(ctx: commands.Context):
    cursor.execute(
        "SELECT ten, so_diem FROM diem ORDER BY so_diem DESC LIMIT 10"
    )
    rows = cursor.fetchall()
    if not rows:
        await ctx.send("Chưa có dữ liệu bảng xếp hạng.")
        return

    lines = ["**🏆 BẢNG XẾP HẠNG NỐI TỪ**"]
    for i, (ten, so_diem) in enumerate(rows, start=1):
        lines.append(f"{i}. **{ten}** — {so_diem} điểm")
    await ctx.send("\n".join(lines))


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.content.startswith("!"):
        await bot.process_commands(message)
        return

    van = VAN_CHOI.get(message.channel.id)
    if not van:
        return

    tu_moi = " ".join(message.content.strip().lower().split())
    tieng_moi = tu_moi.split()
    if len(tieng_moi) != 2:
        return

    tieng_cu = van["hien_tai"].split()
    user_id = message.author.id
    ten = message.author.display_name

    # 1. Sai tiếng nối
    if tieng_moi[0] != tieng_cu[-1]:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Sai luật! Phải nối tiếng **{tieng_cu[-1]}**. {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # 2. Trùng từ đã dùng
    if tu_moi in van["da_dung"]:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Từ **{tu_moi}** đã dùng rồi! {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # 3. Không có trong từ điển (nếu có file tu_dien.txt)
    if TU_DIEN and tu_moi not in TU_DIEN:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Từ **{tu_moi}** không có trong từ điển! {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # Hợp lệ -> cộng điểm & cập nhật ván
    van["hien_tai"] = tu_moi
    van["da_dung"].add(tu_moi)
    tong = doi_diem(user_id, ten, +1)
    await message.channel.send(
        f"✅ **{tu_moi}** hợp lệ! {message.author.mention} +1 điểm (hiện: **{tong}**).",
        delete_after=DELETE_SECONDS,
    )


# --- Dummy server cho Render ---
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()


threading.Thread(target=run_web, daemon=True).start()
bot.run(TOKEN)
