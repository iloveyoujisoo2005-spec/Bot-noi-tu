import json
import os
import random
import re
import unicodedata
import discord
from discord.ext import commands

TOKEN = os.getenv("DISCORD_TOKEN", "DIEN_TOKEN_CUA_BAN_VAO_DAY")

DICT_FILE = "tudien.txt"
SCORES_FILE = "scores.json"

# Thời gian tự xóa thông báo (giây) để tránh loãng chat
AUTO_DELETE_SECONDS = 5

# Điểm cộng / trừ (cho phép điểm âm)
POINTS_CORRECT = 1
POINTS_WRONG = 1

# Danh sách từ cấm cơ bản (mở rộng thêm nếu cần)
BANNED_WORDS = {
    "dm", "dmm", "đm", "đmm", "vl", "vcl", "địt", "dit", "đụ", "du",
    "lồn", "lon", "cặc", "cac", "buồi", "buoi", "đéo", "deo", "chó",
    "ngu", "óc chó", "khốn nạn", "đĩ", "cave", "fck", "fuck", "shit",
}

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# Trạng thái game theo từng kênh:
# channel_id -> {"active": bool, "current_word": str, "used_words": set[str]}
games: dict[int, dict] = {}


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text.strip().lower())
    text = re.sub(r"\s+", " ", text)
    return text


def load_dictionary() -> set[str]:
    if not os.path.exists(DICT_FILE):
        return set()
    with open(DICT_FILE, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    return {normalize_text(line) for line in lines if line.strip()}


def save_dictionary(words: set[str]) -> None:
    with open(DICT_FILE, "w", encoding="utf-8") as f:
        for word in sorted(words):
            f.write(word + "\n")


def load_scores() -> dict[str, int]:
    if not os.path.exists(SCORES_FILE):
        return {}
    with open(SCORES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_scores(scores: dict[str, int]) -> None:
    with open(SCORES_FILE, "w", encoding="utf-8") as f:
        json.dump(scores, f, ensure_ascii=False, indent=2)


dictionary = load_dictionary()
scores = load_scores()


def add_score(user_id: int, delta: int) -> int:
    key = str(user_id)
    scores[key] = scores.get(key, 0) + delta
    save_scores(scores)
    return scores[key]


def is_valid_vietnamese_word(word: str) -> tuple[bool, str]:
    """Kiểm tra từ hợp lệ: 2 tiếng, chỉ chữ cái tiếng Việt, không ký tự đặc biệt, không tục tĩu."""
    w = normalize_text(word)
    parts = w.split(" ")

    if len(parts) != 2:
        return False, "từ phải gồm đúng 2 tiếng"

    if not re.fullmatch(r"[a-zàáảãạăằắẳẵặâầấẩẫạđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ ]+", w):
        return False, "có ký tự đặc biệt hoặc số"

    if any(len(p) < 1 for p in parts):
        return False, "từ không hợp lệ"

    if w in BANNED_WORDS or any(p in BANNED_WORDS for p in parts):
        return False, "từ tục tĩu hoặc bị cấm"

    return True, "OK"


async def send_temp(channel: discord.abc.Messageable, content: str, delay: int = AUTO_DELETE_SECONDS) -> None:
    try:
        await channel.send(content, delete_after=delay)
    except discord.Forbidden:
        pass


@bot.event
async def on_ready():
    print(f"Bot đã đăng nhập: {bot.user} (ID: {bot.user.id}) | Số từ: {len(dictionary)}")


@bot.command(name="batdau")
async def cmd_batdau(ctx: commands.Context, *, custom_word: str | None = None):
    """Bắt đầu ván nối từ: !batdau hoặc !batdau <từ đầu tiên>"""
    channel_id = ctx.channel.id

    if custom_word:
        word = normalize_text(custom_word)
        ok, reason = is_valid_vietnamese_word(word)
        if not ok:
            await send_temp(ctx.channel, f"❌ Từ **{word}** không hợp lệ ({reason}).")
            return
        if word not in dictionary:
            await send_temp(ctx.channel, f"❌ Từ **{word}** không có trong từ điển.")
            return
        start_word = word
    else:
        if not dictionary:
            await send_temp(ctx.channel, "❌ File `tudien.txt` đang trống hoặc chưa có từ.")
            return
        start_word = random.choice(list(dictionary))

    games[channel_id] = {
        "active": True,
        "current_word": start_word,
        "used_words": {start_word},
    }

    await ctx.send(
        f"🎮 **Ván nối từ bắt đầu!**\n"
        f"Từ khởi đầu: **`{start_word}`**\n"
        f"Hãy nối tiếp bằng từ bắt đầu bằng tiếng **`{start_word.split()[-1]}`**."
    )


@bot.command(name="them")
async def cmd_them(ctx: commands.Context, *, new_word: str | None = None):
    """Thêm từ hợp lệ vào tudien.txt: !them <từ>"""
    if not new_word:
        await send_temp(ctx.channel, "❌ Từ này không hợp lệ, không thêm vào từ điển được.")
        return

    word = normalize_text(new_word)

    if word in dictionary:
        await send_temp(ctx.channel, f"ℹ️ Từ **`{word}`** đã có trong từ điển.")
        return

    ok, _ = is_valid_vietnamese_word(word)
    if not ok:
        await send_temp(ctx.channel, f"❌ Từ **`{word}`** không hợp lệ, không thêm vào từ điển được.")
        return

    dictionary.add(word)
    save_dictionary(dictionary)
    await send_temp(ctx.channel, f"✅ Đã thêm **`{word}`** vào từ điển.")


@bot.command(name="diem")
async def cmd_diem(ctx: commands.Context, member: discord.Member | None = None):
    """Tra điểm cá nhân (hỗ trợ điểm âm): !diem [@user]"""
    target = member or ctx.author
    pts = scores.get(str(target.id), 0)
    await ctx.send(f"📊 Điểm của **{target.display_name}**: **`{pts}`**")


@bot.command(name="bxh")
async def cmd_bxh(ctx: commands.Context):
    """Bảng xếp hạng top 10 (hỗ trợ điểm âm): !bxh"""
    if not scores:
        await ctx.send("🏆 Chưa có dữ liệu điểm nào.")
        return

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:10]
    lines = ["🏆 **Bảng xếp hạng nối từ**"]
    for idx, (user_id_str, pts) in enumerate(ranked, start=1):
        uid = int(user_id_str)
        member = ctx.guild.get_member(uid) if ctx.guild else None
        name = member.display_name if member else f"User {uid}"
        lines.append(f"{idx}. **{name}** — `{pts}` điểm")

    await ctx.send("\n".join(lines))


@bot.command(name="dung")
async def cmd_dung(ctx: commands.Context):
    """Dừng ván nối từ hiện tại"""
    game = games.get(ctx.channel.id)
    if not game or not game["active"]:
        await send_temp(ctx.channel, "ℹ️ Hiện không có ván nào đang chạy.")
        return
    game["active"] = False
    await ctx.send("🛑 Đã dừng ván nối từ.")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.content.startswith("!"):
        await bot.process_commands(message)
        return

    game = games.get(message.channel.id)
    if not game or not game["active"]:
        return

    guess = normalize_text(message.content)
    current_word = game["current_word"]
    needed_first_syllable = current_word.split()[-1]
    guess_parts = guess.split(" ")

    # 1. Không có trong từ điển -> báo sai, trừ điểm, tự xóa
    if guess not in dictionary:
        new_pts = add_score(message.author.id, -POINTS_WRONG)
        await send_temp(
            message.channel,
            f"❌ Sai rồi! **`{guess}`** không có trong từ điển. "
            f"**{message.author.display_name}** `-{POINTS_WRONG}` điểm (hiện tại: `{new_pts}`).",
        )
        return

    # 2. Đã dùng trước đó -> báo sai, trừ điểm, tự xóa
    if guess in game["used_words"]:
        new_pts = add_score(message.author.id, -POINTS_WRONG)
        await send_temp(
            message.channel,
            f"⚠️ Từ **`{guess}`** đã được dùng rồi! "
            f"**{message.author.display_name}** `-{POINTS_WRONG}` điểm (hiện tại: `{new_pts}`).",
        )
        return

    # 3. Sai tiếng nối -> báo sai, trừ điểm, tự xóa
    if len(guess_parts) < 2 or guess_parts[0] != needed_first_syllable:
        new_pts = add_score(message.author.id, -POINTS_WRONG)
        await send_temp(
            message.channel,
            f"❌ Sai luật nối! Cần bắt đầu bằng **`{needed_first_syllable}`**. "
            f"**{message.author.display_name}** `-{POINTS_WRONG}` điểm (hiện tại: `{new_pts}`).",
        )
        return

    # Hợp lệ -> cập nhật từ, cộng điểm, thông báo tự xóa
    game["current_word"] = guess
    game["used_words"].add(guess)
    new_pts = add_score(message.author.id, POINTS_CORRECT)

    await send_temp(
        message.channel,
        f"✅ **{message.author.display_name}** nối **`{guess}`**! "
        f"`+{POINTS_CORRECT}` điểm (hiện tại: `{new_pts}`).",
    )


if __name__ == "__main__":
    if TOKEN == "DIEN_TOKEN_CUA_BAN_VAO_DAY":
        raise RuntimeError("Hãy đặt biến môi trường DISCORD_TOKEN hoặc điền token vào bot.py")
    bot.run(TOKEN)
