import asyncio
import logging
import sqlite3
import pandas as pd
import os
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    FSInputFile, CallbackQuery
)


# --- КОНФИГУРАЦИЯ ---
BOT_TOKEN = ""  # Укажите токен бота (создать бота через @BotFather)
ADMIN_IDS = []  # Укажите ваш числовой ID (можно узнать у @userinfobot)

CATEGORIES = [
    "Видеомонтаж", "Редактирование фото", "Нейросети",
    "Аудио", "Репетиторство", "Программирование"
]


# --- БАЗА ДАННЫХ И МИГРАЦИЯ ---
def init_db():
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()

    # Таблица пользователей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            status TEXT DEFAULT 'pending',
            allowed_cats TEXT DEFAULT ''
        )
    ''')

    # Таблица заказов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            category TEXT,
            order_name TEXT,
            client_info TEXT,
            prepayment REAL,
            full_price REAL,
            deadline TEXT,
            attachment TEXT,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()
    migrate_db()


def migrate_db():
    """Добавляет новые колонки в старую таблицу, если их нет"""
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN deadline TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN attachment TEXT")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()


# --- DB ФУНКЦИИ ---

# Пользователи
def get_user(user_id):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user


def get_all_users_list():
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, full_name, username, status FROM users")
    users = cursor.fetchall()
    conn.close()
    return users


def add_user_request(user: types.User):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, full_name, username, status) VALUES (?, ?, ?, 'pending')",
        (user.id, user.full_name, user.username)
    )
    conn.commit()
    conn.close()


def update_user_status(user_id, status):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET status = ? WHERE user_id = ?", (status, user_id))
    conn.commit()
    conn.close()


def get_user_allowed_cats(user_id):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT allowed_cats FROM users WHERE user_id = ?", (user_id,))
    res = cursor.fetchone()
    conn.close()
    if res and res[0]:
        return res[0].split(",")
    return []


def toggle_user_category(user_id, category):
    current = get_user_allowed_cats(user_id)
    if category in current:
        current.remove(category)
    else:
        current.append(category)
    current = [c for c in current if c]
    new_cats_str = ",".join(current)
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET allowed_cats = ? WHERE user_id = ?", (new_cats_str, user_id))
    conn.commit()
    conn.close()
    return current


# Заказы
def add_order(data):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO orders (user_id, username, category, order_name, client_info, prepayment, full_price, deadline, attachment)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (data['user_id'], data['username'], data['category'], data['order_name'],
          data['client_info'], data['prepayment'], data['full_price'], data['deadline'], data['attachment']))
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return order_id


def get_active_orders(user_id):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, order_name, full_price FROM orders WHERE user_id = ? AND status = 'active'", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_all_active_orders_for_reminder():
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, user_id, order_name, deadline FROM orders WHERE status = 'active'")
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_order_details(order_id):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    row = cursor.fetchone()
    conn.close()
    return row


def update_order_status(order_id, status):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    conn.commit()
    conn.close()


def update_order_field(order_id, field, value):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    query = f"UPDATE orders SET {field} = ? WHERE id = ?"
    cursor.execute(query, (value, order_id))
    conn.commit()
    conn.close()


def delete_order_permanent(order_id):
    """Полное удаление заказа из БД"""
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    conn.commit()
    conn.close()


def get_user_stats(user_id):
    conn = sqlite3.connect('orders.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT count(*), sum(full_price) FROM orders 
        WHERE user_id = ? AND status = 'completed'
    ''', (user_id,))
    completed = cursor.fetchone()

    cursor.execute('''
        SELECT count(*) FROM orders 
        WHERE user_id = ? AND status = 'active'
    ''', (user_id,))
    active = cursor.fetchone()
    conn.close()
    return (completed[0] or 0, completed[1] or 0, active[0] or 0)


def get_all_orders_df():
    conn = sqlite3.connect('orders.db')
    df = pd.read_sql_query("SELECT * FROM orders", conn)
    conn.close()
    return df


# --- FSM ---
class OrderForm(StatesGroup):
    choosing_category = State()
    entering_name = State()
    entering_client = State()
    entering_prepayment = State()
    entering_full_price = State()
    entering_deadline = State()
    entering_attachment = State()


class EditOrder(StatesGroup):
    choosing_field = State()
    entering_new_value = State()


class AdminDelete(StatesGroup):
    waiting_for_id = State()


# --- КЛАВИАТУРЫ ---
def main_menu_kb(user_id):
    buttons = [
        [KeyboardButton(text="📝 Создать заявку"), KeyboardButton(text="📂 Мои активные заказы")],
        [KeyboardButton(text="💰 Моя статистика")]
    ]
    if user_id in ADMIN_IDS:
        buttons.append([KeyboardButton(text="📊 Админ-панель"), KeyboardButton(text="👥 Сотрудники")])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def access_rights_kb(target_user_id, current_cats, mode="initial"):
    buttons = []
    for cat in CATEGORIES:
        status_icon = "✅" if cat in current_cats else "❌"
        buttons.append([InlineKeyboardButton(
            text=f"{status_icon} {cat}",
            callback_data=f"adm_toggle_{mode}_{target_user_id}_{cat}"
        )])
    if mode == "initial":
        buttons.append([InlineKeyboardButton(text="💾 Подтвердить", callback_data=f"adm_confirm_{target_user_id}")])
    else:
        buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"manage_user_{target_user_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# --- ЛОГИКА БОТА ---
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# --- УВЕДОМЛЕНИЯ АДМИНУ ---
async def notify_admins(text):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except:
            pass


# --- START & AUTH ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_db = get_user(message.from_user.id)
    if message.from_user.id in ADMIN_IDS:
        await message.answer("Добро пожаловать, Администратор!", reply_markup=main_menu_kb(message.from_user.id))
        return

    if not user_db:
        add_user_request(message.from_user)
        await message.answer("Ваша заявка отправлена администратору.")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Настроить", callback_data=f"adm_setup_{message.from_user.id}"),
             InlineKeyboardButton(text="🚫 Отклонить", callback_data=f"adm_reject_{message.from_user.id}")]
        ])
        await notify_admins(f"👤 <b>Новый пользователь!</b>\n@{message.from_user.username}")
        for aid in ADMIN_IDS:
            await bot.send_message(aid, "Действие:", reply_markup=kb)
        return

    status = user_db[3]
    if status == 'approved':
        await message.answer(f"Привет, {message.from_user.full_name}!", reply_markup=main_menu_kb(message.from_user.id))
    else:
        await message.answer("Доступ ограничен или на рассмотрении.")


# --- АДМИНСКИЕ ФУНКЦИИ ---
@dp.callback_query(F.data.startswith("adm_reject_"))
async def admin_reject(callback: CallbackQuery):
    user_id = int(callback.data.split("_")[2])
    update_user_status(user_id, 'rejected')
    await callback.message.edit_text("Пользователь отклонен.")


@dp.callback_query(F.data.startswith("adm_setup_"))
async def admin_setup_start(callback: CallbackQuery):
    user_id = int(callback.data.split("_")[2])
    current_cats = get_user_allowed_cats(user_id)
    await callback.message.edit_text("Выберите направления:",
                                     reply_markup=access_rights_kb(user_id, current_cats, "initial"))


@dp.callback_query(F.data.startswith("adm_toggle_"))
async def admin_toggle_cat(callback: CallbackQuery):
    parts = callback.data.split("_")
    mode, user_id, cat = parts[2], int(parts[3]), parts[4]
    new_cats = toggle_user_category(user_id, cat)
    await callback.message.edit_reply_markup(reply_markup=access_rights_kb(user_id, new_cats, mode))


@dp.callback_query(F.data.startswith("adm_confirm_"))
async def admin_confirm(callback: CallbackQuery):
    user_id = int(callback.data.split("_")[2])
    update_user_status(user_id, 'approved')
    await callback.message.edit_text("✅ Пользователь одобрен.")
    await bot.send_message(user_id, "✅ Вам выдан доступ!", reply_markup=main_menu_kb(user_id))


@dp.message(F.text == "👥 Сотрудники")
async def admin_list_users(message: types.Message):
    if message.from_user.id not in ADMIN_IDS: return
    users = get_all_users_list()
    buttons = []
    for u in users:
        icon = "🟢" if u[3] == 'approved' else "🔴"
        buttons.append([InlineKeyboardButton(text=f"{icon} {u[1]}", callback_data=f"manage_user_{u[0]}")])
    buttons.append([InlineKeyboardButton(text="✖️ Закрыть", callback_data="close_menu")])
    await message.answer("Сотрудники:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data.startswith("manage_user_"))
async def manage_user(callback: CallbackQuery):
    user_id = int(callback.data.split("_")[2])
    user = get_user(user_id)
    cats = get_user_allowed_cats(user_id)
    text = f"Сотрудник: {user[1]}\nСтатус: {user[3]}\nКатегории: {', '.join(cats)}"
    buttons = [
        [InlineKeyboardButton(text="✏️ Категории", callback_data=f"edit_cats_{user_id}")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="close_menu")]
    ]
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data.startswith("edit_cats_"))
async def edit_cats(callback: CallbackQuery):
    user_id = int(callback.data.split("_")[2])
    await callback.message.edit_text("Редактирование:",
                                     reply_markup=access_rights_kb(user_id, get_user_allowed_cats(user_id), "edit"))


# --- АДМИН ПАНЕЛЬ + УДАЛЕНИЕ ЗАКАЗОВ ---
@dp.message(F.text == "📊 Админ-панель")
async def admin_panel(message: types.Message):
    if message.from_user.id not in ADMIN_IDS: return

    # Сразу предлагаем действия
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Скачать Excel таблицу", callback_data="admin_download_excel")],
        [InlineKeyboardButton(text="🗑 Удалить заказ по ID", callback_data="admin_delete_order")],
        [InlineKeyboardButton(text="✖️ Закрыть", callback_data="close_menu")]
    ])

    # Считаем статистику для текста
    df = get_all_orders_df()
    total = len(df) if not df.empty else 0
    active = len(df[df['status'] == 'active']) if not df.empty else 0

    await message.answer(
        f"📊 <b>Панель администратора</b>\nВсего заказов: {total}\nАктивных: {active}",
        reply_markup=kb,
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "admin_download_excel")
async def admin_download_excel(callback: CallbackQuery):
    df = get_all_orders_df()
    if df.empty:
        await callback.answer("База пуста")
        return
    filename = f"export_{datetime.now().strftime('%d%m_%H%M')}.xlsx"
    df.to_excel(filename, index=False)
    await callback.message.answer_document(FSInputFile(filename), caption="Выгрузка всех заказов")
    os.remove(filename)
    await callback.answer()


@dp.callback_query(F.data == "admin_delete_order")
async def admin_ask_delete_id(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("Введите числовой ID заказа, который нужно удалить навсегда:")
    await state.set_state(AdminDelete.waiting_for_id)


@dp.message(AdminDelete.waiting_for_id)
async def admin_confirm_delete(message: types.Message, state: FSMContext):
    try:
        oid = int(message.text)
        order = get_order_details(oid)
        if not order:
            await message.answer("Заказ с таким ID не найден.")
            await state.clear()
            return

        # order: id, uid, uname, cat, name, client, pre, full, dead, attach, status...
        text = (f"⚠️ <b>Вы уверены, что хотите удалить этот заказ?</b>\n"
                f"Это действие необратимо!\n\n"
                f"🆔 {order[0]} | {order[4]}\n"
                f"👤 Сотрудник: {order[2]}\n"
                f"💰 Сумма: {order[7]}\n"
                f"Статус: {order[10]}")

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔥 ДА, УДАЛИТЬ", callback_data=f"adm_del_confirm_{oid}")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="close_menu")]
        ])
        await message.answer(text, reply_markup=kb, parse_mode="HTML")
        await state.clear()

    except ValueError:
        await message.answer("Нужно ввести число.")


@dp.callback_query(F.data.startswith("adm_del_confirm_"))
async def admin_perform_delete(callback: CallbackQuery):
    oid = callback.data.split("_")[3]
    delete_order_permanent(oid)
    await callback.message.edit_text(f"✅ Заказ #{oid} был успешно удален из базы.")


# --- СОЗДАНИЕ ЗАЯВКИ ---
@dp.message(F.text == "📝 Создать заявку")
async def start_order(message: types.Message, state: FSMContext):
    user_db = get_user(message.from_user.id)
    if user_db and user_db[3] == 'rejected': return
    allowed = CATEGORIES if message.from_user.id in ADMIN_IDS else get_user_allowed_cats(message.from_user.id)
    if not allowed:
        await message.answer("Нет доступа.")
        return
    buttons = [[InlineKeyboardButton(text=cat, callback_data=f"cat_{cat}")] for cat in allowed]
    await message.answer("Выберите направление:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await state.set_state(OrderForm.choosing_category)


@dp.callback_query(OrderForm.choosing_category)
async def cat_chosen(callback: CallbackQuery, state: FSMContext):
    await state.update_data(category=callback.data.split("_")[1])
    await callback.message.answer("Название заказа:")
    await state.set_state(OrderForm.entering_name)
    await callback.answer()


@dp.message(OrderForm.entering_name)
async def name_ent(message: types.Message, state: FSMContext):
    await state.update_data(order_name=message.text)
    await message.answer("Данные клиента:")
    await state.set_state(OrderForm.entering_client)


@dp.message(OrderForm.entering_client)
async def client_ent(message: types.Message, state: FSMContext):
    await state.update_data(client_info=message.text)
    await message.answer("Предоплата (число):")
    await state.set_state(OrderForm.entering_prepayment)


@dp.message(OrderForm.entering_prepayment)
async def pre_ent(message: types.Message, state: FSMContext):
    try:
        await state.update_data(prepayment=float(message.text))
        await message.answer("Полная цена (число):")
        await state.set_state(OrderForm.entering_full_price)
    except:
        await message.answer("Введите число.")


@dp.message(OrderForm.entering_full_price)
async def full_ent(message: types.Message, state: FSMContext):
    try:
        await state.update_data(full_price=float(message.text))
        await message.answer("📅 Дедлайн (например: 25.10.2023):")
        await state.set_state(OrderForm.entering_deadline)
    except:
        await message.answer("Введите число.")


@dp.message(OrderForm.entering_deadline)
async def deadline_ent(message: types.Message, state: FSMContext):
    await state.update_data(deadline=message.text)
    await message.answer("🔗 Ссылка на материалы (Google/Yandex диск):")
    await state.set_state(OrderForm.entering_attachment)


@dp.message(OrderForm.entering_attachment)
async def attach_ent(message: types.Message, state: FSMContext):
    data = await state.get_data()
    data['attachment'] = message.text
    data['user_id'] = message.from_user.id
    data['username'] = message.from_user.username
    order_id = add_order(data)

    msg = (f"✅ <b>Новая заявка #{order_id}</b>\n"
           f"📂 {data['category']} | {data['order_name']}\n"
           f"💰 {data['full_price']} руб.\n"
           f"👤 {message.from_user.full_name}")

    await message.answer("Заявка успешно создана!", reply_markup=main_menu_kb(message.from_user.id))
    await notify_admins(f"⚡️ {msg}")
    await state.clear()


# --- СТАТИСТИКА ПОЛЬЗОВАТЕЛЯ ---
@dp.message(F.text == "💰 Моя статистика")
async def my_stats(message: types.Message):
    completed_count, earned, active_count = get_user_stats(message.from_user.id)
    text = (f"📊 <b>Ваша статистика:</b>\n\n"
            f"✅ Выполнено заказов: {completed_count}\n"
            f"💰 Общий заработок: {earned} руб.\n"
            f"🔥 Активных в работе: {active_count}")
    await message.answer(text, parse_mode="HTML")


# --- АКТИВНЫЕ ЗАКАЗЫ И РЕДАКТИРОВАНИЕ ---
@dp.message(F.text == "📂 Мои активные заказы")
async def show_orders(message: types.Message):
    orders = get_active_orders(message.from_user.id)
    if not orders:
        await message.answer("Нет активных заказов.")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{o[1]} ({o[2]}р)", callback_data=f"order_{o[0]}")] for o in orders
    ])
    await message.answer("Выберите заказ:", reply_markup=kb)


@dp.callback_query(F.data.startswith("order_"))
async def order_details(callback: CallbackQuery):
    oid = callback.data.split("_")[1]
    o = get_order_details(oid)
    if not o:
        await callback.message.edit_text("Заказ не найден (возможно, удален).")
        return
    text = (f"🆔 <b>Заказ #{o[0]}</b>\n"
            f"📌 {o[4]}\n"
            f"📂 Категория: {o[3]}\n"
            f"👤 Клиент: {o[5]}\n"
            f"💰 Оплата: {o[6]} / {o[7]} руб.\n"
            f"📅 Дедлайн: {o[8]}\n"
            f"🔗 Материалы: {o[9]}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_start_{o[0]}")],
        [InlineKeyboardButton(text="✅ Выполнен", callback_data=f"status_completed_{o[0]}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"status_canceled_{o[0]}")],
        [InlineKeyboardButton(text="🔙 Закрыть", callback_data="close_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("edit_start_"))
async def edit_start(callback: CallbackQuery, state: FSMContext):
    oid = callback.data.split("_")[2]
    await state.update_data(editing_order_id=oid)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Название", callback_data="field_order_name"),
         InlineKeyboardButton(text="Цена", callback_data="field_full_price")],
        [InlineKeyboardButton(text="Дедлайн", callback_data="field_deadline"),
         InlineKeyboardButton(text="Ссылка", callback_data="field_attachment")],
        [InlineKeyboardButton(text="🔙 Отмена", callback_data=f"order_{oid}")]
    ])
    await callback.message.edit_text("Что изменить?", reply_markup=kb)
    await state.set_state(EditOrder.choosing_field)


@dp.callback_query(EditOrder.choosing_field)
async def edit_field_chosen(callback: CallbackQuery, state: FSMContext):
    field = callback.data.split("_", 1)[1]
    await state.update_data(editing_field=field)
    await callback.message.edit_text(f"Введите новое значение для {field}:")
    await state.set_state(EditOrder.entering_new_value)


@dp.message(EditOrder.entering_new_value)
async def edit_value_saved(message: types.Message, state: FSMContext):
    data = await state.get_data()
    oid = data['editing_order_id']
    update_order_field(oid, data['editing_field'], message.text)
    await message.answer("✅ Значение обновлено!")

    # Рефреш карточки
    o = get_order_details(oid)
    text = (f"🆔 <b>Заказ #{o[0]}</b>\n📌 {o[4]}\n📂 {o[3]}\n💰 {o[6]} / {o[7]}\n📅 {o[8]}\n🔗 {o[9]}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_start_{o[0]}")],
        [InlineKeyboardButton(text="✅ Выполнен", callback_data=f"status_completed_{o[0]}")],
        [InlineKeyboardButton(text="🔙 Закрыть", callback_data="close_menu")]
    ])
    await message.answer(text, reply_markup=kb, parse_mode="HTML")
    await state.clear()


@dp.callback_query(F.data.startswith("status_"))
async def change_status(callback: CallbackQuery):
    _, status, oid = callback.data.split("_")
    update_order_status(oid, status)
    st_text = "ВЫПОЛНЕН" if status == "completed" else "ОТМЕНЕН"
    await callback.message.edit_text(f"Заказ #{oid} -> {st_text}")
    o = get_order_details(oid)
    await notify_admins(f"ℹ️ <b>Статус изменен!</b>\nЗаказ #{oid} ({o[4]})\nНовый статус: {st_text}\nКем: @{o[2]}")


@dp.callback_query(F.data == "close_menu")
async def close_menu(callback: CallbackQuery):
    await callback.message.delete()


# --- ФОНОВАЯ ЗАДАЧА ---
async def reminder_loop():
    while True:
        try:
            orders = get_all_active_orders_for_reminder()
            now = datetime.now()
            for o in orders:
                if not o[3]: continue
                try:
                    dl = datetime.strptime(o[3], "%d.%m.%Y")
                    diff = dl - now
                    if timedelta(hours=0) < diff < timedelta(hours=24) and now.minute == 0:
                        await bot.send_message(o[1],
                                               f"⏰ <b>Напоминание!</b>\nДедлайн по заказу '{o[2]}' истекает {o[3]}!")
                except ValueError:
                    pass
        except Exception:
            pass
        await asyncio.sleep(60)


# --- ЗАПУСК ---
async def main():
    init_db()
    asyncio.create_task(reminder_loop())
    print("Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())