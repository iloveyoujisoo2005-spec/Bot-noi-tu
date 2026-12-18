import os
import sqlite3
import discord
from discord.ext import commands
import random
import threading
TOKEN = os.environ["DISCORD_TOKEN"]

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

conn = sqlite3.connect("noitu.db")
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS diem (
    user_id INTEGER PRIMARY KEY,
    ten TEXT,
    so_diem INTEGER DEFAULT 0
)
""")
conn.commit()

def tai_tudien():
    try:
        with open("tudien.txt", "r", encoding="utf-8") as f:
            return {line.strip().lower() for line in f if line.strip()}
    except FileNotFoundError:
        return set()

tudien = tai_tudien()
tu_hien_tai = None
da_dung = set()
TU_CAM = {
    "ngu lồn", "óc lồn", "óc cặc", "địt", "đụ", "đéo", "lồn", "cặc", "buồi", "cc", "vl", "vcl", "dm", "đm", "cl", "dkm", "đkm"
}

def chua_tu_cam(tu: str) -> bool:
    parts = tu.split()
    if tu in TU_CAM:
        return True
    return any(p in TU_CAM for p in parts)
def cong_diem(user_id, ten):
    cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row:
        cursor.execute(
            "UPDATE diem SET ten = ?, so_diem = so_diem + 1 WHERE user_id = ?",
            (ten, user_id),
        )
    else:
        cursor.execute(
            "INSERT INTO diem (user_id, ten, so_diem) VALUES (?, ?, 1)",
            (user_id, ten),
        )
    conn.commit()
        if cac_tieng_moi[0] != cac_tieng_cu[-1]:
            tru_diem(message.author.id, message.author.display_name, 1)
            await message.channel.send(
                f"Chưa đúng luật (-1 điểm)! Từ tiếp theo phải bắt đầu bằng tiếng **{cac_tieng_cu[-1]}**."
            )
            return

        if tu_nguoi_choi in da_dung:
            tru_diem(message.author.id, message.author.display_name, 1)
            await message.channel.send(
                f"Từ **{tu_nguoi_choi}** đã được dùng rồi (-1 điểm)!"
            )
            return

        if tu_nguoi_choi not in tudien:
            tru_diem(message.author.id, message.author.display_name, 1)
            await message.channel.send(
                f"Từ **{tu_nguoi_choi}** chưa có trong từ điển (-1 điểm)!"
            )
            return
@bot.event
async def on_ready():
    print(f"Bot đã online với tên: {bot.user}")

@bot.command()
async def batdau(ctx, *, tu_dau: str = None):
    global tu_hien_tai, da_dung
    if tu_dau:
        tu = tu_dau.strip().lower()
        if len(tu.split()) != 2:
            await ctx.send("Từ khởi đầu phải gồm đúng 2 tiếng (ví dụ: `!batdau bầu trời`).")
            return
    else:
        tu = random.choice(list(tudien)) if tudien else "con mèo"

    tu_hien_tai = tu
    da_dung = {tu}
    await ctx.send(f"Bắt đầu nối từ! Từ khởi đầu là: **{tu}**")

@bot.command()
async def themtu(ctx, *, tu_moi: str):
    global tudien
    tu = " ".join(tu_moi.strip().lower().split())
    parts = tu.split()

    if len(parts) != 2 or not all(p.isalpha() for p in parts):
        await ctx.send("Chỉ thêm từ ghép gồm đúng 2 tiếng chữ cái (không số/ký tự lạ).")
        return
        if chua_tu_cam(tu):
            await ctx.send("Từ này không được phép thêm vào từ điển.")
            return
    if parts[0] == parts[1]:
        await ctx.send("Từ này có vẻ không hợp lệ, hãy thử từ khác.")
        return

    if tu in tudien:
        await ctx.send(f"Từ **{tu}** đã có trong từ điển.")
        return

    tudien.add(tu)
    with open("tudien.txt", "a", encoding="utf-8") as f:
        f.write(f"\n{tu}")
    await ctx.send(f"Đã thêm từ **{tu}** vào từ điển!")

@bot.command()
async def bxh(ctx):
    cursor.execute("SELECT ten, so_diem FROM diem ORDER BY so_diem DESC LIMIT 10")
    rows = cursor.fetchall()
    if not rows:
        await ctx.send("Chưa có ai ghi điểm trong bảng xếp hạng.")
        return
    msg = "**Bảng xếp hạng nối từ:**\n"
    for i, (ten, so_diem) in enumerate(rows, start=1):
        msg += f"{i}. {ten} — {so_diem} điểm\n"
    await ctx.send(msg)
@bot.command()
async def diem(ctx, member: discord.Member = None):
    target = member or ctx.author
    cursor.execute(
        "SELECT so_diem FROM diem WHERE ten = ? OR ten = ?",
        (target.display_name, target.name),
    )
    row = cursor.fetchone()
    if not row:
        await ctx.send(f"{target.display_name} chưa có điểm trong bảng.")
        return
    await ctx.send(f"**{target.display_name}** hiện có **{row[0]}** điểm.")
@bot.event
async def on_message(message):
    global tu_hien_tai, da_dung
    if message.author.bot:
        return

    ctx = await bot.get_context(message)
    if ctx.valid:
        await bot.process_commands(message)
        return

    if tu_hien_tai and not message.content.startswith("!"):
        tu_nguoi_choi = message.content.strip().lower()
        cac_tieng_cu = tu_hien_tai.split()
        cac_tieng_moi = tu_nguoi_choi.split()

        if len(cac_tieng_moi) != 2:
            return

        if cac_tieng_moi[0] != cac_tieng_cu[-1]:
            await message.channel.send(
                f"Chưa đúng luật! Từ tiếp theo phải bắt đầu bằng tiếng **{cac_tieng_cu[-1]}**."
            )
            return

        if tu_nguoi_choi in da_dung:
            await message.channel.send(f"Từ **{tu_nguoi_choi}** đã được dùng rồi!")
            return

        if tudien and tu_nguoi_choi not in tudien:
            await message.channel.send(
                f"Từ **{tu_nguoi_choi}** chưa có trong từ điển (dùng `!themtu {tu_nguoi_choi}` nếu muốn thêm)."
            )
            return

        tu_hien_tai = tu_nguoi_choi
        da_dung.add(tu_nguoi_choi)
        cong_diem(message.author.id, message.author.display_name)
        await message.channel.send(
            f"Hợp lệ! Nối tiếp bằng tiếng **{tu_nguoi_choi.split()[-1]}** (+1 điểm cho {message.author.display_name})."
        )
from http.server import HTTPServer, BaseHTTPRequestHandler

class DummyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")

def run_dummy_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), DummyHandler)
    server.serve_forever()

threading.Thread(target=run_dummy_server, daemon=True).start()
bot.run(TOKEN)
