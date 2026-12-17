import asyncio
import logging
import os
import sqlite3
import time

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, FSInputFile, InlineKeyboardButton as IB,
                           InlineKeyboardMarkup, KeyboardButton, LabeledPrice, Message,
                           MessageOriginChannel, PreCheckoutQuery, ReplyKeyboardMarkup)

# DIQQAT: token shu yerda. GitHub repo PRIVATE bo'lsin!
BOT_TOKEN = os.getenv("BOT_TOKEN") or "9169156958:AAFgJsKlXvctTP5XEtAUv3AFHyL9lVqPSjY"
ADMIN_ID = int(os.getenv("ADMIN_ID") or 8043292489)
DB_PATH = os.getenv("DB_PATH") or ("/data/kino2.db" if os.path.isdir("/data") else "kino2.db")
SHARE = 70          # mualliflar ulushi, %
KEEP = 24 * 3600    # yuborilgan kino shuncha vaqtdan keyin chatdan o'chadi

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS movies(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, about TEXT,
  creator TEXT, file_id TEXT, kind TEXT, store_msg INTEGER, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS members(id INTEGER PRIMARY KEY, until INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS pay(charge TEXT PRIMARY KEY, user_id INTEGER, stars INTEGER,
  days INTEGER, at INTEGER, refunded INTEGER DEFAULT 0, settled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS watches(user_id INTEGER, movie_id INTEGER, period INTEGER DEFAULT 0,
  at INTEGER, PRIMARY KEY(user_id, movie_id, period));
CREATE TABLE IF NOT EXISTS sent(chat_id INTEGER, msg_id INTEGER, movie_id INTEGER, at INTEGER);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
""")


def q(sql, *args):
    with db:
        return db.execute(sql, args).fetchall()


def get(k, default=None):
    r = q("SELECT v FROM settings WHERE k=?", k)
    return r[0]["v"] if r else default


def put(k, v):
    q("INSERT OR REPLACE INTO settings VALUES(?,?)", k, str(v))


def plans():
    # kod: (nomi, kun, Stars, taxminiy so'm)
    return {"w": ("1 hafta", 7, int(get("w", 50)), "10 000"),
            "m": ("1 oy", 30, int(get("m", 125)), "25 000")}


def until(uid):
    r = q("SELECT until FROM members WHERE id=?", uid)
    return r[0]["until"] if r else 0


def has_access(uid):
    return uid == ADMIN_ID or until(uid) > time.time()


def movie(mid):
    r = q("SELECT * FROM movies WHERE id=? AND active=1", mid)
    return r[0] if r else None


def keys(*rows):
    return ReplyKeyboardMarkup(resize_keyboard=True,
                               keyboard=[[KeyboardButton(text=t) for t in r] for r in rows])


def inline(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[IB(text=t, callback_data=d) for t, d in r] for r in rows])


def main_menu(uid):
    rows = [["🎬 Katalog", "⭐ Obuna"], ["👤 Profilim", "🆘 Yordam"]]
    if uid == ADMIN_ID:
        rows.append(["⚙️ Admin panel"])
    return keys(*rows)


ADMIN_MENU = keys(["➕ Kino qo‘shish", "🗂 Kinolar"], ["📊 Statistika", "💰 Hisob"],
                  ["💲 Narxlar", "📦 Ombor kanal"], ["↩️ Pul qaytarish", "💾 Zaxira"],
                  ["⬅️ Bosh menyu"])
CANCEL = keys(["❌ Bekor qilish"])
IS_ADMIN = F.from_user.id == ADMIN_ID
dp = Dispatcher()


class S(StatesGroup):
    video = State()
    title = State()
    about = State()
    creator = State()
    permit = State()
    price = State()
    store = State()
    refund = State()
    help = State()


def sub_buttons():
    return inline(*[[(f"{n} — {s} ⭐ (≈{som} so‘m)", f"sub:{k}")] for k, (n, d, s, som) in plans().items()])


def catalog_kb(page, prefix="see"):
    rows = q("SELECT id,title FROM movies WHERE active=1 ORDER BY id DESC LIMIT 9 OFFSET ?", page * 8)
    btns = [[(f"{r['id']}. {r['title']}", f"{prefix}:{r['id']}")] for r in rows[:8]]
    nav = []
    if page:
        nav.append(("⬅️", f"page:{prefix}:{page - 1}"))
    if len(rows) > 8:
        nav.append(("➡️", f"page:{prefix}:{page + 1}"))
    if nav:
        btns.append(nav)
    return inline(*btns) if btns else None


async def card(m: Message, uid, mid):
    f = movie(mid)
    if not f:
        return await m.answer("Bunday kino topilmadi.")
    text = f"🎬 {f['title']}\n\n{f['about']}\n\nMuallif: {f['creator']}\nKod: {mid}"
    if has_access(uid):
        return await m.answer(text, reply_markup=inline([("▶️ Ko‘rish", f"watch:{mid}")]))
    await m.answer(text + "\n\nKo‘rish uchun obuna bo‘ling:", reply_markup=sub_buttons())


# ---------- Umumiy tugmalar ----------
@dp.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    q("INSERT OR IGNORE INTO members(id) VALUES(?)", m.from_user.id)
    await m.answer("Assalomu alaykum! Kino kodini yuboring yoki tugmani bosing.",
                   reply_markup=main_menu(m.from_user.id))
    if (command.args or "").isdecimal():
        await card(m, m.from_user.id, int(command.args))


@dp.message(F.text.in_({"❌ Bekor qilish", "⬅️ Bosh menyu"}))
async def home(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Bosh menyu", reply_markup=main_menu(m.from_user.id))


@dp.message(F.text == "🎬 Katalog")
async def catalog(m: Message, state: FSMContext):
    await state.clear()
    kb = catalog_kb(0)
    await m.answer("Kinoni tanlang:" if kb else "Hozircha kino yo‘q.", reply_markup=kb)


@dp.message(F.text == "⭐ Obuna")
async def subscribe(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Obuna barcha kinolarni ochadi. Muddat o‘zi uzaytirilmaydi.\n"
                   "Kino shaxsiy ko‘rish uchun, tarqatish taqiqlanadi. Ochilmasa, pul qaytariladi.",
                   reply_markup=sub_buttons())


@dp.message(F.text == "👤 Profilim")
async def profile(m: Message, state: FSMContext):
    await state.clear()
    t = until(m.from_user.id)
    text = time.strftime("Obuna %d.%m.%Y %H:%M (UTC) gacha faol.", time.gmtime(t)) if t > time.time() else "Obuna yo‘q."
    await m.answer(text)


@dp.message(F.text == "🆘 Yordam")
async def ask_help(m: Message, state: FSMContext):
    await state.set_state(S.help)
    await m.answer("Muammoni yozing:", reply_markup=CANCEL)


# ---------- Admin tugmalari ----------
@dp.message(F.text == "⚙️ Admin panel", IS_ADMIN)
async def panel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Admin panel", reply_markup=ADMIN_MENU)


@dp.message(F.text == "➕ Kino qo‘shish", IS_ADMIN)
async def add(m: Message, state: FSMContext):
    await state.set_state(S.video)
    await m.answer("Kinoni video yoki fayl qilib yuboring (2 GB gacha, Premium bilan 4 GB).",
                   reply_markup=CANCEL)


@dp.message(F.text == "🗂 Kinolar", IS_ADMIN)
async def manage(m: Message, state: FSMContext):
    await state.clear()
    kb = catalog_kb(0, "adm")
    await m.answer("Boshqarish uchun tanlang:" if kb else "Kino yo‘q.", reply_markup=kb)


@dp.message(F.text == "📊 Statistika", IS_ADMIN)
async def stats(m: Message, state: FSMContext):
    await state.clear()
    users = q("SELECT COUNT(*) n FROM members")[0]["n"]
    active = q("SELECT COUNT(*) n FROM members WHERE until>?", int(time.time()))[0]["n"]
    stars = q("SELECT COALESCE(SUM(stars),0) n FROM pay WHERE refunded=0")[0]["n"]
    top = q("SELECT m.title, COUNT(*) n FROM watches w JOIN movies m ON m.id=w.movie_id "
            "GROUP BY m.id ORDER BY n DESC LIMIT 10")
    await m.answer(f"Foydalanuvchi: {users}\nFaol obuna: {active}\nTushum: {stars} ⭐\n\n"
                   + "\n".join(f"{r['title']}: {r['n']}" for r in top))


@dp.message(F.text == "💰 Hisob", IS_ADMIN)
async def account(m: Message, state: FSMContext):
    await state.clear()
    now = int(time.time())
    pool = q("SELECT COALESCE(SUM(stars),0) n FROM pay WHERE refunded=0 AND settled=0")[0]["n"] * SHARE // 100
    rows = q("SELECT m.creator c, COUNT(*) n FROM watches w JOIN movies m ON m.id=w.movie_id "
             "WHERE w.period=0 AND w.user_id!=? GROUP BY m.creator", ADMIN_ID)
    total = sum(r["n"] for r in rows)
    if not (pool and total):
        return await m.answer("Hozircha to‘lanadigan hisob yo‘q.")
    text = "\n".join(f"{r['c']}: {pool * r['n'] // total} ⭐ ({r['n']} ko‘rish)" for r in rows)
    await m.answer(f"Mualliflar ulushi: {pool} ⭐\n{text}",
                   reply_markup=inline([("✅ Hammasiga to‘ladim", f"settle:{now}")]))


@dp.message(F.text == "💲 Narxlar", IS_ADMIN)
async def ask_price(m: Message, state: FSMContext):
    await state.set_state(S.price)
    p = plans()
    await m.answer(f"Hozir: hafta {p['w'][2]} ⭐, oy {p['m'][2]} ⭐.\nYangisini yozing, masalan: 50 125",
                   reply_markup=CANCEL)


@dp.message(F.text == "📦 Ombor kanal", IS_ADMIN)
async def ask_store(m: Message, state: FSMContext):
    await state.set_state(S.store)
    await m.answer("Yopiq kanal oching, botni admin qiling, kanaldagi istalgan postni shu yerga forward qiling.",
                   reply_markup=CANCEL)


@dp.message(F.text == "↩️ Pul qaytarish", IS_ADMIN)
async def ask_refund(m: Message, state: FSMContext):
    await state.set_state(S.refund)
    await m.answer("Sotuv ID sini yuboring:", reply_markup=CANCEL)


@dp.message(F.text == "💾 Zaxira", IS_ADMIN)
async def backup(m: Message, state: FSMContext):
    await state.clear()
    await m.answer_document(FSInputFile(DB_PATH), caption="Baza zaxirasi. Hech kimga bermang.")


# ---------- Kiritish bosqichlari ----------
@dp.message(S.video, F.video | F.document)
async def got_video(m: Message, state: FSMContext, bot: Bot):
    if m.document and not (m.document.mime_type or "").startswith("video/"):
        return await m.answer("Bu video fayl emas.")
    store_msg = None
    if get("store"):
        try:
            store_msg = (await bot.copy_message(int(get("store")), m.chat.id, m.message_id)).message_id
        except Exception:
            await m.answer("⚠️ Ombor kanalga nusxalanmadi. Bot adminligini tekshiring.")
    await state.update_data(file_id=(m.video or m.document).file_id,
                            kind="video" if m.video else "document", store_msg=store_msg)
    await state.set_state(S.title)
    await m.answer("Nomi?")


@dp.message(S.title, F.text)
async def got_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text[:60])
    await state.set_state(S.about)
    await m.answer("Qisqa tavsif?")


@dp.message(S.about, F.text)
async def got_about(m: Message, state: FSMContext):
    await state.update_data(about=m.text[:700])
    await state.set_state(S.creator)
    await m.answer("Muallif ismi? (har safar bir xil yozing)")


@dp.message(S.creator, F.text)
async def got_creator(m: Message, state: FSMContext):
    await state.update_data(creator=m.text.strip()[:60])
    await state.set_state(S.permit)
    await m.answer("Muallifning yozma ruxsati bormi?",
                   reply_markup=keys(["✅ Ha, ruxsat bor"], ["❌ Bekor qilish"]))


@dp.message(S.permit, F.text == "✅ Ha, ruxsat bor")
async def save(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    with db:
        mid = db.execute("INSERT INTO movies(title,about,creator,file_id,kind,store_msg) VALUES(?,?,?,?,?,?)",
                         (d["title"], d["about"], d["creator"], d["file_id"], d["kind"], d["store_msg"])).lastrowid
    await state.clear()
    me = await bot.get_me()
    await m.answer(f"✅ Qo‘shildi. Kod: {mid}\nhttps://t.me/{me.username}?start={mid}", reply_markup=ADMIN_MENU)


@dp.message(S.price, F.text)
async def set_price(m: Message, state: FSMContext):
    p = m.text.split()
    if len(p) != 2 or not all(x.isdecimal() and 1 <= int(x) <= 10000 for x in p):
        return await m.answer("Ikkita son yozing, masalan: 50 125")
    put("w", p[0])
    put("m", p[1])
    await state.clear()
    await m.answer("✅ Saqlandi.", reply_markup=ADMIN_MENU)


@dp.message(S.store, F.forward_origin)
async def set_store(m: Message, state: FSMContext):
    if not isinstance(m.forward_origin, MessageOriginChannel):
        return await m.answer("Kanal postini forward qiling.")
    put("store", m.forward_origin.chat.id)
    await state.clear()
    await m.answer("✅ Ombor ulandi.", reply_markup=ADMIN_MENU)


@dp.message(S.refund, F.text)
async def refund(m: Message, state: FSMContext, bot: Bot):
    r = q("SELECT * FROM pay WHERE charge=? AND refunded=0", m.text.strip())
    if not r:
        return await m.answer("Bunday sotuv topilmadi.")
    await bot.refund_star_payment(r[0]["user_id"], r[0]["charge"])
    q("UPDATE pay SET refunded=1 WHERE charge=?", r[0]["charge"])
    q("UPDATE members SET until=until-? WHERE id=?", r[0]["days"] * 86400, r[0]["user_id"])
    await state.clear()
    await m.answer("✅ Qaytarildi.", reply_markup=ADMIN_MENU)


@dp.message(S.help, F.text)
async def send_help(m: Message, state: FSMContext, bot: Bot):
    await bot.send_message(ADMIN_ID, f"🆘 User {m.from_user.id}: {m.text[:1000]}")
    await state.clear()
    await m.answer("Yuborildi.", reply_markup=main_menu(m.from_user.id))


@dp.message(StateFilter(None), F.text.regexp(r"^\d{1,9}$"))
async def by_code(m: Message):
    await card(m, m.from_user.id, int(m.text))


# ---------- Inline tugmalar ----------
@dp.callback_query(F.data.startswith("page:"))
async def page(c: CallbackQuery):
    _, prefix, n = c.data.split(":")
    await c.message.edit_reply_markup(reply_markup=catalog_kb(int(n), prefix))
    await c.answer()


@dp.callback_query(F.data.startswith("see:"))
async def see(c: CallbackQuery):
    await c.answer()
    await card(c.message, c.from_user.id, int(c.data.split(":")[1]))


@dp.callback_query(F.data.startswith("watch:"))
async def watch(c: CallbackQuery, bot: Bot):
    uid, mid = c.from_user.id, int(c.data.split(":")[1])
    f = movie(mid)
    if not f or not has_access(uid):
        return await c.answer("Obuna tugagan yoki kino o‘chirilgan.", show_alert=True)
    await c.answer()
    send = bot.send_video if f["kind"] == "video" else bot.send_document
    msg = await send(uid, f["file_id"], protect_content=True,
                     caption=f"{f['title']}\n⏳ 24 soatdan keyin chatdan o‘chadi.")
    now = int(time.time())
    q("INSERT INTO sent VALUES(?,?,?,?)", uid, msg.message_id, mid, now)
    q("INSERT OR IGNORE INTO watches VALUES(?,?,0,?)", uid, mid, now)


@dp.callback_query(F.data.startswith("adm:"), IS_ADMIN)
async def manage_one(c: CallbackQuery):
    mid = int(c.data.split(":")[1])
    f = movie(mid)
    await c.answer()
    if f:
        await c.message.answer(f"{mid}. {f['title']} — {f['creator']}",
                               reply_markup=inline([("🗑 O‘chirish", f"del:{mid}")]))


@dp.callback_query(F.data.startswith("del:"), IS_ADMIN)
async def confirm_del(c: CallbackQuery):
    mid = c.data.split(":")[1]
    await c.message.edit_text("Rostdan o‘chirilsinmi?",
                              reply_markup=inline([("Ha", f"yes:{mid}"), ("Yo‘q", "no")]))
    await c.answer()


@dp.callback_query(F.data == "no", IS_ADMIN)
async def no(c: CallbackQuery):
    await c.message.edit_text("Bekor qilindi.")
    await c.answer()


async def remove(bot: Bot, chat_id, msg_id):
    try:
        await bot.delete_message(chat_id, msg_id)
    except Exception as e:
        logging.warning("O'chmadi: %s", e)


@dp.callback_query(F.data.startswith("yes:"), IS_ADMIN)
async def delete(c: CallbackQuery, bot: Bot):
    mid = int(c.data.split(":")[1])
    f = movie(mid)
    await c.answer()
    if not f:
        return
    q("UPDATE movies SET active=0 WHERE id=?", mid)
    for r in q("SELECT * FROM sent WHERE movie_id=?", mid):
        await remove(bot, r["chat_id"], r["msg_id"])
    q("DELETE FROM sent WHERE movie_id=?", mid)
    if f["store_msg"] and get("store"):
        await remove(bot, int(get("store")), f["store_msg"])
    await c.message.edit_text("✅ Kino o‘chirildi.")


@dp.callback_query(F.data.startswith("settle:"), IS_ADMIN)
async def settle(c: CallbackQuery):
    cut = int(c.data.split(":")[1])
    q("UPDATE pay SET settled=1 WHERE at<=?", cut)
    q("UPDATE watches SET period=? WHERE period=0 AND at<=?", cut, cut)
    await c.message.edit_reply_markup(reply_markup=None)
    await c.answer("Hisob yopildi.", show_alert=True)


# ---------- To'lov ----------
@dp.callback_query(F.data.startswith("sub:"))
async def invoice(c: CallbackQuery):
    k = c.data.split(":")[1]
    name, days, stars, _ = plans()[k]
    await c.answer()
    await c.message.answer_invoice(title=f"Obuna: {name}", description="Barcha kinolarga ruxsat",
                                   payload=f"{k}:{stars}", currency="XTR",
                                   prices=[LabeledPrice(label=name, amount=stars)])


@dp.pre_checkout_query()
async def pre_checkout(p: PreCheckoutQuery):
    k = p.invoice_payload.split(":")[0]
    ok = k in plans() and plans()[k][2] == p.total_amount
    await p.answer(ok=ok, error_message=None if ok else "Narx o‘zgargan, qaytadan tanlang.")


@dp.message(F.successful_payment)
async def paid(m: Message, bot: Bot):
    pay, uid, now = m.successful_payment, m.from_user.id, int(time.time())
    days = plans()[pay.invoice_payload.split(":")[0]][1]
    charge = pay.telegram_payment_charge_id
    if q("SELECT 1 FROM pay WHERE charge=?", charge):
        return
    with db:
        db.execute("INSERT INTO pay(charge,user_id,stars,days,at) VALUES(?,?,?,?,?)",
                   (charge, uid, pay.total_amount, days, now))
        db.execute("INSERT OR IGNORE INTO members(id) VALUES(?)", (uid,))
        db.execute("UPDATE members SET until=MAX(until,?)+? WHERE id=?", (now, days * 86400, uid))
    await m.answer("✅ Obuna faollashdi. 🎬 Katalogdan kino tanlang.", reply_markup=main_menu(uid))
    await bot.send_message(ADMIN_ID, f"💰 {pay.total_amount} ⭐, user {uid}\nSotuv ID: {charge}")


async def cleaner(bot: Bot):
    while True:
        for r in q("SELECT rowid, * FROM sent WHERE at<?", int(time.time()) - KEEP):
            await remove(bot, r["chat_id"], r["msg_id"])
            q("DELETE FROM sent WHERE rowid=?", r["rowid"])
        await asyncio.sleep(600)


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN)
    task = asyncio.create_task(cleaner(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
