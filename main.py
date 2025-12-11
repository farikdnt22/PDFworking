import telebot
import time
import os
import threading
import requests
import io
from dotenv import load_dotenv
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from api_clients import create_pdf_monkey_doc
from clientpdf import protect_pdf_password, convert_file_to_pdf
from pdf_generator import generate_custom_pdf
from transliterate import translit

load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')

collecting_data = {}
pending_documents = {}
user_cooldowns = {}
COMMAND_COOLDOWN = 1

MAX_CHARS = 1500
MAX_PHOTOS = 5

if not BOT_TOKEN:
    print("Error: BOT_TOKEN not found")
    exit()
else:
    print("Bot started") 

bot = telebot.TeleBot(BOT_TOKEN)

def get_main_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn_new = KeyboardButton("Новый договор")
    btn_convert = KeyboardButton("Word -> PDF")
    btn_custom = KeyboardButton("Собрать PDF")
    btn_help = KeyboardButton("Помощь")
    markup.add(btn_new, btn_convert, btn_custom, btn_help)
    return markup

def get_collect_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True)
    btn_done = KeyboardButton("Готово")
    btn_cancel = KeyboardButton("Отмена")
    markup.add(btn_done, btn_cancel)
    return markup

@bot.message_handler(commands=['start'])
def send_welcome(message):
    bot.reply_to(message, "Привет. Выбери действие:", reply_markup=get_main_menu())

@bot.message_handler(commands=['help'])
@bot.message_handler(func=lambda message: message.text == "Помощь")
def help_button(message):
    text = (
        "Возможности бота:\n\n"
        "Новый договор: Генерация по шаблону.\n"
        "Word -> PDF: Конвертация документов.\n"
        "Собрать PDF: Создание PDF из текста и фото.\n"
    )
    bot.reply_to(message, text, reply_markup=get_main_menu())

@bot.message_handler(commands=['cancel'])
@bot.message_handler(func=lambda message: message.text == "Отмена")
def cancel_com(message):
    chat_id = message.chat.id
    bot.clear_step_handler(message)
    
    if chat_id in pending_documents: del pending_documents[chat_id]
    if chat_id in collecting_data: del collecting_data[chat_id]
    
    bot.reply_to(message, "Операция отменена", reply_markup=get_main_menu())

@bot.message_handler(func=lambda message: message.text == "Новый договор")
def contract_go(message):
    remove_markup = telebot.types.ReplyKeyboardRemove()
    msg = bot.reply_to(message, "Введите ФИО клиента", reply_markup=remove_markup)
    bot.register_next_step_handler(msg, process_client_name)

def process_client_name(message):
    try:
        if message.text in ["Отмена", "/cancel"]: cancel_com(message); return
        client_name = message.text.strip()
        if any(char.isdigit() for char in client_name):
             bot.reply_to(message, "ФИО не может содержать цифры. Попробуйте еще раз:"); bot.register_next_step_handler(message, process_client_name); return
        if len(client_name) < 2:
             bot.reply_to(message, "Слишком короткое имя. Введите полное ФИО:"); bot.register_next_step_handler(message, process_client_name); return

        chat_id = message.chat.id
        msg = bot.send_message(chat_id, f"Клиент: {client_name}. Введите сумму договора")
        bot.register_next_step_handler(msg, process_amount_step, client_name)
    except Exception: bot.reply_to(message, "Ошибка", reply_markup=get_main_menu())

def process_amount_step(message, client_name):
    try:
        if message.text in ["Отмена", "/cancel"]: cancel_com(message); return
        clean_amount = message.text.replace(" ", "").replace(",", ".")
        if not clean_amount.replace('.', '', 1).isdigit():
             bot.reply_to(message, "Это не число. Введите сумму цифрами:"); bot.register_next_step_handler(message, process_amount_step, client_name); return

        bot.clear_step_handler(message)
        chat_id = message.chat.id
        bot.send_message(chat_id, "Данные приняты. Генерирую...", reply_markup=get_main_menu())
        
        unique_id = f"DOC-{int(time.time())}"
        payload = {"user_name": client_name, "total_amount": clean_amount, "contract_id": unique_id}
        thread = threading.Thread(target=threaded_pdf_generation, args=(chat_id, payload, client_name))
        thread.start()
    except Exception: bot.reply_to(message, "Ошибка", reply_markup=get_main_menu())

@bot.message_handler(func=lambda message: message.text == "Word -> PDF")
def convert_request(message):
    remove_markup = telebot.types.ReplyKeyboardRemove()
    msg = bot.reply_to(message, "Отправьте мне файл .docx или .doc", reply_markup=remove_markup)
    bot.register_next_step_handler(msg, process_convert_file)

def process_convert_file(message):
    try:
        if message.content_type != 'document':
            bot.reply_to(message, "Это не файл. Отмена.", reply_markup=get_main_menu()); return
        file_info = bot.get_file(message.document.file_id)
        filename = message.document.file_name
        if not filename.endswith(('.doc', '.docx')):
            bot.reply_to(message, "Нужен файл Word. Отмена.", reply_markup=get_main_menu()); return

        bot.reply_to(message, "Файл получен. Конвертирую...", reply_markup=get_main_menu())
        downloaded_file = bot.download_file(file_info.file_path)
        thread = threading.Thread(target=threaded_conversion, args=(message.chat.id, filename, downloaded_file))
        thread.start()
    except Exception: bot.reply_to(message, "Ошибка при получении файла", reply_markup=get_main_menu())

@bot.message_handler(func=lambda message: message.text == "Собрать PDF")
def start_collecting(message):
    chat_id = message.chat.id
    collecting_data[chat_id] = {
        'items': [],
        'chars': 0,
        'photos': 0
    }
    
    info_text = (
        "Режим сборки PDF активирован.\n"
        "Отправляйте текст и фотографии по очереди.\n"
        "Когда закончите, нажмите 'Готово'."
    )
    msg = bot.send_message(chat_id, info_text, reply_markup=get_collect_menu())
    bot.register_next_step_handler(msg, process_collect_step)

def process_collect_step(message):
    chat_id = message.chat.id
    user_data = collecting_data.get(chat_id)

    if not user_data:
        bot.reply_to(message, "Ошибка сессии. Начните заново.", reply_markup=get_main_menu())
        return

    if message.text == "Готово" or message.text == "/done":
        if len(user_data['items']) == 0:
             bot.reply_to(message, "Вы ничего не добавили.", reply_markup=get_collect_menu())
             bot.register_next_step_handler(message, process_collect_step)
             return
        
        bot.send_message(chat_id, "Генерирую ваш PDF...", reply_markup=get_main_menu())
        thread = threading.Thread(target=threaded_custom_pdf, args=(chat_id, user_data['items']))
        thread.start()
        del collecting_data[chat_id]
        return

    if message.text in ["Отмена", "/cancel"]:
        cancel_com(message)
        return

    if message.content_type == 'text':
        text_len = len(message.text)
        if user_data['chars'] + text_len > MAX_CHARS:
             remain = MAX_CHARS - user_data['chars']
             bot.reply_to(message, f"Превышен лимит символов. Осталось: {remain}")
        else:
             user_data['items'].append(message.text)
             user_data['chars'] += text_len
             bot.reply_to(message, f"Текст добавлен. Всего: {user_data['chars']}/{MAX_CHARS}")

    elif message.content_type == 'photo':
        if user_data['photos'] + 1 > MAX_PHOTOS:
             bot.reply_to(message, f"Превышен лимит фотографий. Максимум: {MAX_PHOTOS}")
        else:
             try:
                 file_info = bot.get_file(message.photo[-1].file_id)
                 downloaded_bytes = bot.download_file(file_info.file_path)
                 image_stream = io.BytesIO(downloaded_bytes)
                 
                 user_data['items'].append(image_stream)
                 user_data['photos'] += 1
                 bot.reply_to(message, f"Фото добавлено. Всего: {user_data['photos']}/{MAX_PHOTOS}")
             except Exception as e:
                 print(f"Error downloading photo: {e}")
                 bot.reply_to(message, "Ошибка при загрузке фото.")

    else:
         bot.reply_to(message, "Только текст и фото.")

    bot.register_next_step_handler(message, process_collect_step)

def threaded_custom_pdf(chat_id, data_list):
    try:
        pdf_bytes = generate_custom_pdf(data_list)
        filename = f"Custom_Doc_{int(time.time())}.pdf"
        
        bot.send_document(
            chat_id,
            (filename, pdf_bytes),
            caption="Ваш PDF готов"
        )
    except Exception as e:
        print(f"Custom PDF error: {e}")
        bot.send_message(chat_id, "Ошибка при создании PDF.")

def threaded_conversion(chat_id, filename, file_bytes):
    try:
        pdf_url = convert_file_to_pdf(filename, file_bytes)
        if pdf_url:
            response = requests.get(pdf_url)
            new_filename = filename.rsplit('.', 1)[0] + ".pdf"
            bot.send_document(chat_id, (new_filename, response.content), caption="Конвертация завершена")
        else:
            bot.send_message(chat_id, "Ошибка конвертации")
    except Exception: bot.send_message(chat_id, "Сбой при конвертации")

def threaded_pdf_generation(chat_id, payload, client_name):
    try:
        download_url = create_pdf_monkey_doc(payload) 
        if download_url:
            safe_name = translit(client_name, 'ru', reversed=True).replace(" ", "_")
            filename = f"Dogovor_{safe_name}.pdf" 
            pending_documents[chat_id] = {"url": download_url, "filename": filename}
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("Отправить как есть", callback_data="send_as_is"))
            markup.add(InlineKeyboardButton("Защитить паролем", callback_data="protect_with_pass"))
            bot.send_message(chat_id, "Документ готов. Выбор:", reply_markup=markup)
        else:
            bot.send_message(chat_id, "Ошибка генерации")
    except Exception: bot.send_message(chat_id, "Критическая ошибка")

def threaded_send_file(chat_id, download_url, filename, caption):
    try:
        response = requests.get(download_url)
        bot.send_document(chat_id, (filename, response.content), caption=caption)
    except Exception: bot.send_message(chat_id, "Не удалось отправить файл")

def threaded_password_protection(chat_id, original_url, filename, password):
    try:
        pdf_content = protect_pdf_password(original_url, password) 
        if pdf_content:
            bot.send_document(chat_id, (filename, pdf_content), caption=f"Пароль: {password}")
        else:
            bot.send_message(chat_id, "Ошибка защиты")
    except Exception: bot.send_message(chat_id, "Сбой защиты")
    if chat_id in pending_documents: del pending_documents[chat_id]

def handle_send_as_is(call, doc_data):
    bot.answer_callback_query(call.id, "Загружаю...")
    threading.Thread(target=threaded_send_file, args=(call.message.chat.id, doc_data['url'], doc_data['filename'], "Ваш файл:")).start()

def handle_protect_with_pass(call, doc_data):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "Введите пароль")
    bot.register_next_step_handler(msg, process_password_step, doc_data)

def process_password_step(message, doc_data):
    try:
        if message.text in ["Отмена", "/cancel"]: cancel_com(message); return
        bot.send_message(message.chat.id, "Защищаю...")
        threading.Thread(target=threaded_password_protection, args=(message.chat.id, doc_data['url'], doc_data['filename'], message.text)).start()
    except Exception: bot.reply_to(message, "Ошибка")

@bot.callback_query_handler(func=lambda call: True)
def handle_callback_query(call):
    chat_id = call.message.chat.id
    bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=None)
    doc_data = pending_documents.get(chat_id)
    if not doc_data: bot.answer_callback_query(call.id, "Данные устарели"); return
    if call.data == "send_as_is": handle_send_as_is(call, doc_data)
    elif call.data == "protect_with_pass": handle_protect_with_pass(call, doc_data)

@bot.message_handler(func=lambda m: True, content_types=['text', 'photo', 'document'])
def spam_filter(message):
    user_id = message.from_user.id
    current_time = time.time()
    if user_id in user_cooldowns and (current_time - user_cooldowns[user_id] < COMMAND_COOLDOWN):
        return
    user_cooldowns[user_id] = current_time

print("Bot is running...")
bot.polling(none_stop=True, skip_pending=True, allowed_updates=["message", "callback_query"])