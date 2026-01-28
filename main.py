import telebot
from telebot import types
import sqlite3
import random
import matplotlib.pyplot as plt
import io

# ТВОЙ ТОКЕН
TOKEN = '8334885785:AAEQtNHjkxi40V8jbvuQv8ymcLRlu4hkX0w'
bot = telebot.TeleBot(TOKEN)


# --- БЛОК РАБОТЫ С БАЗОЙ ДАННЫХ ---

def get_db_connection():
    return sqlite3.connect('ege_bot.db')


def init_stats_tables():
    conn = get_db_connection()
    cursor = conn.cursor()
    # Таблица пользователей (общая)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            score INTEGER DEFAULT 0,
            solved_tasks INTEGER DEFAULT 0
        )
    ''')
    # Таблица статистики по темам (для графиков)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_topic_stats (
            user_id INTEGER,
            topic_int INTEGER,
            correct INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, topic_int)
        )
    ''')
    conn.commit()
    conn.close()


init_stats_tables()


def update_topic_stats(user_id, topic, is_correct):
    conn = get_db_connection()
    cursor = conn.cursor()
    # Создаем запись для темы, если её нет
    cursor.execute('INSERT OR IGNORE INTO user_topic_stats (user_id, topic_int) VALUES (?, ?)', (user_id, topic))

    if is_correct:
        cursor.execute(
            'UPDATE user_topic_stats SET correct = correct + 1, total = total + 1 WHERE user_id = ? AND topic_int = ?',
            (user_id, topic))
    else:
        cursor.execute('UPDATE user_topic_stats SET total = total + 1 WHERE user_id = ? AND topic_int = ?',
                       (user_id, topic))

    conn.commit()
    conn.close()


# --- БЛОК ГЕНЕРАЦИИ ГРАФИКА ---

def create_stat_graph(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT topic_int, correct, total FROM user_topic_stats WHERE user_id = ? ORDER BY topic_int',
                   (user_id,))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return None

    topics = [f"№{r[0]}" for r in rows]
    accuracy = [(r[1] / r[2] * 100) for r in rows]

    plt.figure(figsize=(10, 6))
    colors = ['#4CAF50' if x > 70 else '#FFC107' if x > 40 else '#F44336' for x in accuracy]
    bars = plt.bar(topics, accuracy, color=colors)

    plt.axhline(y=100, color='gray', linestyle='--', alpha=0.3)
    plt.title('Твой прогресс по темам ЕГЭ (%)', fontsize=16)
    plt.ylabel('Точность ответов (%)')
    plt.ylim(0, 115)

    for bar in bars:
        yval = bar.get_height()
        plt.text(bar.get_x() + bar.get_width() / 2, yval + 2, f"{int(yval)}%", ha='center', va='bottom')

    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    plt.close()
    return buf


# --- ЛОГИКА БОТА ---

@bot.message_handler(commands=['start'])
def start(message):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)',
                   (message.from_user.id, message.from_user.username))
    conn.commit()
    conn.close()

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("Решить задачу"), types.KeyboardButton("Моя статистика"))
    bot.send_message(message.chat.id, "Привет! Я готов к тренировке. Выбирай действие:", reply_markup=markup)


@bot.message_handler(func=lambda message: message.text == "Решить задачу")
def pick_topic(message):
    markup = types.InlineKeyboardMarkup(row_width=3)
    btns = [types.InlineKeyboardButton(f"№ {i}", callback_data=f"task_{i}") for i in range(1, 11)]
    markup.add(*btns)
    bot.send_message(message.chat.id, "Выбери номер задания:", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith('task_'))
def send_task(call):
    topic = int(call.data.split('_')[1])
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        'SELECT question_text, correct_answer, explanation, image_path, file_path FROM tasks WHERE topic_int = ?',
        (topic,))
    tasks = cursor.fetchall()
    conn.close()

    if tasks:
        task = random.choice(tasks)
        q_text, correct_ans, expl, img, file = task
        full_text = f"<b>ЗАДАНИЕ №{topic}</b>\n\n{q_text}"

        if file:
            with open(file, 'rb') as f: bot.send_document(call.message.chat.id, f)

        if img:
            with open(img, 'rb') as p:
                msg = bot.send_photo(call.message.chat.id, p, caption=full_text, parse_mode='html')
        else:
            msg = bot.send_message(call.message.chat.id, full_text, parse_mode='html')

        # ВАЖНО: передаем topic в функцию проверки!
        bot.register_next_step_handler(msg, check_answer, correct_ans, expl, topic)
    else:
        bot.send_message(call.message.chat.id, "Задач пока нет.")


def check_answer(message, correct_answer, explanation, topic):
    user_ans = message.text.strip().lower()
    is_correct = (user_ans == correct_answer.lower())

    # Записываем в статистику по теме!
    update_topic_stats(message.from_user.id, topic, is_correct)

    if is_correct:
        bot.reply_to(message, "✅ Верно!")
    else:
        bot.reply_to(message, f"❌ Неверно. Ответ: {correct_answer}\n\nРазбор: {explanation}")


@bot.message_handler(func=lambda message: message.text == "Моя статистика")
def show_stats(message):
    bot.send_message(message.chat.id, "⏳ Генерирую твой график прогресса...")
    graph = create_stat_graph(message.from_user.id)
    if graph:
        bot.send_photo(message.chat.id, graph, caption="📊 Твои успехи по темам.")
    else:
        bot.send_message(message.chat.id, "Статистика пуста. Реши хотя бы одну задачу!")


bot.polling(none_stop=True)