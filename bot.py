import os
import random
import sqlite3
import threading
import unicodedata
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


def chuan_hoa(text: str) -> str:
    text = unicodedata.normalize("NFC", text.strip().lower())
    return " ".join(text.split())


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


# --- Danh sách từ tục tĩu / không hợp lệ (luôn bị loại trừ) ---
TU_CAM = {
    "địt", "đụ", "đéo", "lồn", "cặc", "buồi", "cc", "cl", "vl",
    "ngu ngốc", "óc chó", "đồ điên", "khốn nạn",
}


def la_tu_tuc_tiu(tu: str) -> bool:
    tu = chuan_hoa(tu)
    if tu in TU_CAM:
        return True
    return any(tieng in TU_CAM for tieng in tu.split())


# --- Từ điển hợp lệ (chỉ giữ từ sạch, không tự ghi thêm từ mới từ chat) ---
TU_DIEN_SACH = {
    "con mèo", "mèo con", "con chó", "chó con", "con gà", "gà con", "con vịt", "vịt con",
    "con cá", "cá vàng", "cá heo", "con chim", "chim én", "chim sẻ", "con bướm", "bướm đêm",
    "con ong", "ong mật", "con voi", "voi con", "con hổ", "hổ con", "con báo", "báo đốm",
    "con ngựa", "ngựa vằn", "con bò", "bò sữa", "con trâu", "trâu rừng", "con dê", "dê núi",
    "con thỏ", "thỏ trắng", "con sóc", "sóc nâu", "con nai", "nai vàng", "con hươu", "hươu cao",
    "bầu trời", "trời xanh", "xanh biếc", "biếc xanh", "mây trắng", "trắng xóa", "nắng vàng", "vàng óng",
    "ánh nắng", "nắng mai", "mai vàng", "gió mát", "mát mẻ", "cơn gió", "gió mùa", "mùa thu",
    "thu sang", "mùa đông", "đông lạnh", "mùa xuân", "xuân về", "mùa hạ", "hạ chí",
    "ngôi sao", "sao băng", "băng giá", "mặt trăng", "trăng rằm", "rằm tháng", "mặt trời", "trời mưa",
    "mưa rào", "rào rạt", "cầu vồng", "vồng sáng", "dòng sông", "sông hồng", "hồng đào", "đào hoa",
    "hoa hồng", "hồng nhung", "hoa cúc", "cúc họa", "hoa lan", "lan rừng", "rừng cây", "cây xanh",
    "xanh lá", "lá vàng", "vàng thu", "cánh đồng", "đồng lúa", "lúa chín", "chín vàng",
    "cánh diều", "diều giấy", "giấy trắng", "biển xanh", "xanh ngắt", "sóng biển", "biển cả",
    "hòn đảo", "đảo xa", "xa xôi", "núi cao", "cao nguyên", "nguyên sơ", "thác nước", "nước trong",
    "trong veo", "suối nguồn", "nguồn nước", "bình minh", "minh bạch", "hoàng hôn", "hôn lễ",
    "nhà cửa", "cửa sổ", "sổ tay", "tay nghề", "nghề nghiệp", "bàn ghế", "ghế gỗ", "gỗ lim",
    "đèn bàn", "bàn học", "học bài", "bài thơ", "thơ ca", "ca nhạc", "nhạc cụ", "cụ già",
    "sách vở", "vở ghi", "ghi chép", "bút mực", "mực tím", "tím biếc", "màu sắc", "sắc đẹp",
    "đẹp trai", "trai xinh", "xinh gái", "gái ngoan", "ngoan hiền", "hiền lành", "lành tính",
    "bạn bè", "bè bạn", "thầy cô", "cô giáo", "giáo viên", "học sinh", "sinh viên", "viên chức",
    "gia đình", "đình làng", "làng quê", "quê hương", "hương thơm", "thơm ngát", "ngát hương",
    "cơm ngon", "ngon miệng", "miệng cười", "cười tươi", "tươi tắn", "trứng gà", "gà rán",
    "cà chua", "chua ngọt", "ngọt ngào", "trà sữa", "sữa tươi", "bánh mì", "mì tôm",
    "xe máy", "máy bay", "bay cao", "xe đạp", "đạp xe", "tàu hỏa", "hỏa tốc", "đường phố",
    "phố cổ", "cổ kính", "kính mắt", "mắt kính", "điện thoại", "thoại bàn", "máy tính", "tính toán",
    "thời gian", "gian nan", "nan giải", "giải trí", "trí tuệ", "tuệ minh", "niềm vui", "vui vẻ",
    "vẻ đẹp", "hạnh phúc", "phúc lộc", "lộc xuân", "bình yên", "yên bình", "may mắn", "mắn tài",
}


def tai_tu_dien() -> set[str]:
    tu_dien = set()
    for t in TU_DIEN_SACH:
        ch = chuan_hoa(t)
        if len(ch.split()) == 2 and not la_tu_tuc_tiu(ch):
            tu_dien.add(ch)

    path = "tu_dien.txt"
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                ch = chuan_hoa(line)
                if len(ch.split()) == 2 and not la_tu_tuc_tiu(ch):
                    tu_dien.add(ch)
    return tu_dien


TU_DIEN = tai_tu_dien()

# --- Trạng thái ván theo kênh ---
VAN_CHOI: dict[int, dict] = {}
DELETE_SECONDS = 5


@bot.event
async def on_ready():
    print(f"Bot đã online với tên: {bot.user}", flush=True)
    print("BOT_STARTED", flush=True)


@bot.command(name="start", aliases=["batdau"])
async def start_game(ctx: commands.Context, *, tu_nhap: str = None):
    if tu_nhap:
        tu = chuan_hoa(tu_nhap)
        if len(tu.split()) != 2:
            await ctx.send(
                "Từ khởi đầu phải gồm đúng 2 tiếng (ví dụ: `!start bầu trời`).",
                delete_after=DELETE_SECONDS,
            )
            return
        if la_tu_tuc_tiu(tu) or tu not in TU_DIEN:
            await ctx.send(
                f"Từ **{tu}** không hợp lệ hoặc không có trong từ điển.",
                delete_after=DELETE_SECONDS,
            )
            return
    else:
        tu = random.choice(list(TU_DIEN)) if TU_DIEN else "con mèo"

    VAN_CHOI[ctx.channel.id] = {"hien_tai": tu, "da_dung": {tu}}
    await ctx.send(f"Bắt đầu nối từ! Từ đầu tiên: **{tu}**")


@bot.command(name="diem")
async def xem_diem(ctx: commands.Context, member: discord.Member = None):
    target = member or ctx.author
    cursor.execute("SELECT so_diem FROM diem WHERE user_id = ?", (target.id,))
    row = cursor.fetchone()
    so_diem = 0 if row is None else row[0]
    await ctx.send(f"**{target.display_name}** hiện có **{so_diem}** điểm.")


@bot.command(name="bxh")
async def bang_xep_hang(ctx: commands.Context):
    cursor.execute("SELECT ten, so_diem FROM diem ORDER BY so_diem DESC LIMIT 10")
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

    tu_moi = chuan_hoa(message.content)
    tieng_moi = tu_moi.split()
    if len(tieng_moi) != 2:
        return

    tieng_cu = van["hien_tai"].split()
    user_id = message.author.id
    ten = message.author.display_name

    # 1. Từ tục tĩu / không hợp lệ
    if la_tu_tuc_tiu(tu_moi):
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Từ không hợp lệ! {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # 2. Không có trong từ điển (không tự thêm vào từ điển)
    if tu_moi not in TU_DIEN:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Từ **{tu_moi}** không có trong từ điển! {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # 3. Sai tiếng nối
    if tieng_moi[0] != tieng_cu[-1]:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Sai luật! Phải nối tiếng **{tieng_cu[-1]}**. {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # 4. Trùng từ đã dùng
    if tu_moi in van["da_dung"]:
        tong = doi_diem(user_id, ten, -1)
        await message.channel.send(
            f"❌ Từ **{tu_moi}** đã dùng rồi! {message.author.mention} -1 điểm (hiện: **{tong}**).",
            delete_after=DELETE_SECONDS,
        )
        return

    # Hợp lệ -> cập nhật ván & cộng điểm (không ghi thêm vào TU_DIEN)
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
