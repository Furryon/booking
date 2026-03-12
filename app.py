import os
import re
import logging
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CRM_WEBHOOK_URL = os.getenv("CRM_WEBHOOK_URL", "").strip()
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

sessions = {}

TERMS_TEXT = (
    "Условия аренды:\n\n"
    "• Возраст водителя: от 21 года\n"
    "• Стаж: от 2 лет\n"
    "• Аренда: от 1 суток\n"
    "• Залог: зависит от класса авто\n"
    "• Подача авто: по согласованию\n"
    "• Для бронирования нужны имя, телефон, даты и город\n\n"
    "Я могу помочь с подбором машины или сразу принять бронь."
)

CARS = [
    {
        "name": "Kia Rio",
        "class": "эконом",
        "price_day": 3200,
        "deposit": "10 000 ₽",
        "city": ["Москва", "Санкт-Петербург"]
    },
    {
        "name": "Hyundai Solaris",
        "class": "эконом",
        "price_day": 3400,
        "deposit": "10 000 ₽",
        "city": ["Москва", "Санкт-Петербург"]
    },
    {
        "name": "Toyota Camry",
        "class": "комфорт",
        "price_day": 5200,
        "deposit": "15 000 ₽",
        "city": ["Москва"]
    },
    {
        "name": "Skoda Octavia",
        "class": "комфорт",
        "price_day": 4800,
        "deposit": "15 000 ₽",
        "city": ["Санкт-Петербург"]
    },
    {
        "name": "BMW 5",
        "class": "бизнес",
        "price_day": 9500,
        "deposit": "30 000 ₽",
        "city": ["Москва"]
    },
    {
        "name": "Mercedes E-Class",
        "class": "бизнес",
        "price_day": 11000,
        "deposit": "30 000 ₽",
        "city": ["Москва", "Санкт-Петербург"]
    },
]

MAIN_MENU = [
    ["Условия аренды", "Подобрать авто"],
    ["Забронировать", "Связаться с менеджером"]
]

CITY_MENU = [["Москва", "Санкт-Петербург"], ["В меню"]]
CLASS_MENU = [["эконом", "комфорт", "бизнес"], ["Не важно"], ["В меню"]]


def telegram_request(method: str, payload: dict):
    if not BOT_TOKEN:
        app.logger.error("BOT_TOKEN не задан")
        return None

    try:
        response = requests.post(
            f"{API_URL}/{method}",
            json=payload,
            timeout=20
        )
        app.logger.info(f"TELEGRAM {method}: {response.status_code} {response.text}")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        app.logger.exception(f"Ошибка Telegram API: {e}")
        return None


def send_message(chat_id, text, keyboard=None, remove_keyboard=False):
    payload = {
        "chat_id": chat_id,
        "text": text
    }

    if remove_keyboard:
        payload["reply_markup"] = {"remove_keyboard": True}
    elif keyboard:
        payload["reply_markup"] = {
            "keyboard": keyboard,
            "resize_keyboard": True,
            "one_time_keyboard": False
        }

    telegram_request("sendMessage", payload)


def reset_session(user_id):
    sessions[user_id] = {
        "state": "main",
        "data": {}
    }


def show_main_menu(chat_id, user_id):
    reset_session(user_id)
    send_message(
        chat_id,
        "Здравствуйте! Я ассистент по аренде авто.\n\n"
        "Помогу с условиями аренды, подбором машины и бронированием.",
        keyboard=MAIN_MENU
    )


def send_to_crm(lead_data: dict):
    """
    Если CRM_WEBHOOK_URL не задан, просто пишем заявку в лог.
    Это удобно для демо и кейса.
    """
    app.logger.info(f"CRM PAYLOAD: {lead_data}")

    if not CRM_WEBHOOK_URL:
        return True, "CRM webhook не задан, заявка сохранена в лог"

    try:
        response = requests.post(CRM_WEBHOOK_URL, json=lead_data, timeout=20)
        app.logger.info(f"CRM RESPONSE: {response.status_code} {response.text}")
        response.raise_for_status()
        return True, "Заявка отправлена в CRM"
    except requests.RequestException as e:
        app.logger.exception(f"CRM ERROR: {e}")
        return False, str(e)


def format_car(car):
    return (
        f"🚘 {car['name']}\n"
        f"Класс: {car['class']}\n"
        f"Цена: от {car['price_day']} ₽/сутки\n"
        f"Залог: {car['deposit']}\n"
        f"Город: {', '.join(car['city'])}"
    )


def find_cars(city=None, car_class=None, max_price=None):
    results = []

    for car in CARS:
        if city and city not in car["city"]:
            continue
        if car_class and car_class != "Не важно" and car["class"] != car_class:
            continue
        if max_price is not None and car["price_day"] > max_price:
            continue
        results.append(car)

    return results[:3]


def is_phone_valid(phone: str):
    cleaned = re.sub(r"[^\d+]", "", phone)
    digits = re.sub(r"\D", "", cleaned)
    return len(digits) >= 10


def process_main_menu(chat_id, user_id, text):
    if text == "Условия аренды":
        send_message(chat_id, TERMS_TEXT, keyboard=MAIN_MENU)
        return

    if text == "Подобрать авто":
        sessions[user_id]["state"] = "select_city"
        sessions[user_id]["data"] = {}
        send_message(chat_id, "В каком городе нужна аренда?", keyboard=CITY_MENU)
        return

    if text == "Забронировать":
        sessions[user_id]["state"] = "book_car"
        sessions[user_id]["data"] = {}
        send_message(
            chat_id,
            "Напишите модель авто, которую хотите забронировать.\n"
            "Если ещё не выбрали, напишите: Не выбрал",
            keyboard=[["Не выбрал"], ["В меню"]]
        )
        return

    if text == "Связаться с менеджером":
        send_message(
            chat_id,
            "Оставьте номер телефона, и менеджер свяжется с вами.\n"
            "Пример: +79991234567",
            keyboard=[["В меню"]]
        )
        sessions[user_id]["state"] = "manager_phone"
        return

    send_message(chat_id, "Выберите действие кнопкой ниже.", keyboard=MAIN_MENU)


def process_selection(chat_id, user_id, text):
    state = sessions[user_id]["state"]
    data = sessions[user_id]["data"]

    if state == "select_city":
        if text not in ["Москва", "Санкт-Петербург"]:
            send_message(chat_id, "Выберите город кнопкой ниже.", keyboard=CITY_MENU)
            return
        data["city"] = text
        sessions[user_id]["state"] = "select_class"
        send_message(chat_id, "Какой класс интересует?", keyboard=CLASS_MENU)
        return

    if state == "select_class":
        if text not in ["эконом", "комфорт", "бизнес", "Не важно"]:
            send_message(chat_id, "Выберите класс кнопкой ниже.", keyboard=CLASS_MENU)
            return
        data["class"] = text
        sessions[user_id]["state"] = "select_budget"
        send_message(
            chat_id,
            "Укажите максимальный бюджет в сутки цифрами.\n"
            "Например: 5000\n"
            "Или напишите: Не важно",
            keyboard=[["Не важно"], ["В меню"]]
        )
        return

    if state == "select_budget":
        max_price = None
        if text != "Не важно":
            try:
                max_price = int(re.sub(r"\D", "", text))
            except ValueError:
                send_message(
                    chat_id,
                    "Введите бюджет цифрами, например 5000, либо нажмите Не важно.",
                    keyboard=[["Не важно"], ["В меню"]]
                )
                return

        results = find_cars(
            city=data.get("city"),
            car_class=data.get("class"),
            max_price=max_price
        )

        if not results:
            send_message(
                chat_id,
                "Под заданные параметры авто не найдено.\n"
                "Попробуйте другой бюджет или класс.",
                keyboard=MAIN_MENU
            )
            reset_session(user_id)
            return

        text_blocks = ["Подходящие варианты:\n"]
        for car in results:
            text_blocks.append(format_car(car))
        text_blocks.append(
            "\nЧтобы забронировать, нажмите «Забронировать».\n"
            "Чтобы вернуться в меню, нажмите «В меню»."
        )

        send_message(chat_id, "\n\n".join(text_blocks), keyboard=MAIN_MENU)
        reset_session(user_id)
        return


def process_booking(chat_id, user_id, text):
    state = sessions[user_id]["state"]
    data = sessions[user_id]["data"]

    if state == "book_car":
        data["car_name"] = text
        sessions[user_id]["state"] = "book_city"
        send_message(chat_id, "В каком городе нужна аренда?", keyboard=CITY_MENU)
        return

    if state == "book_city":
        if text not in ["Москва", "Санкт-Петербург"]:
            send_message(chat_id, "Выберите город кнопкой ниже.", keyboard=CITY_MENU)
            return
        data["city"] = text
        sessions[user_id]["state"] = "book_date_from"
        send_message(
            chat_id,
            "Введите дату начала аренды.\nПример: 25.03.2026",
            keyboard=[["В меню"]]
        )
        return

    if state == "book_date_from":
        data["date_from"] = text
        sessions[user_id]["state"] = "book_date_to"
        send_message(
            chat_id,
            "Введите дату окончания аренды.\nПример: 28.03.2026",
            keyboard=[["В меню"]]
        )
        return

    if state == "book_date_to":
        data["date_to"] = text
        sessions[user_id]["state"] = "book_name"
        send_message(chat_id, "Введите ваше имя.", keyboard=[["В меню"]])
        return

    if state == "book_name":
        data["name"] = text
        sessions[user_id]["state"] = "book_phone"
        send_message(
            chat_id,
            "Введите номер телефона.\nПример: +79991234567",
            keyboard=[["В меню"]]
        )
        return

    if state == "book_phone":
        if not is_phone_valid(text):
            send_message(
                chat_id,
                "Введите корректный номер телефона.\nПример: +79991234567",
                keyboard=[["В меню"]]
            )
            return

        data["phone"] = text

        lead = {
            "source": "telegram_bot",
            "type": "booking",
            "name": data.get("name"),
            "phone": data.get("phone"),
            "city": data.get("city"),
            "date_from": data.get("date_from"),
            "date_to": data.get("date_to"),
            "car_name": data.get("car_name"),
            "comment": "Заявка с ИИ-ассистента по аренде авто"
        }

        ok, crm_message = send_to_crm(lead)

        if ok:
            send_message(
                chat_id,
                "Спасибо! Ваша заявка на бронирование принята.\n"
                "Менеджер скоро свяжется с вами для подтверждения.",
                keyboard=MAIN_MENU
            )
        else:
            send_message(
                chat_id,
                "Заявка принята, но CRM временно недоступна.\n"
                "Пожалуйста, свяжитесь с менеджером вручную.",
                keyboard=MAIN_MENU
            )

        app.logger.info(f"BOOKING RESULT: {crm_message}")
        reset_session(user_id)
        return


def process_manager_request(chat_id, user_id, text):
    if not is_phone_valid(text):
        send_message(
            chat_id,
            "Введите корректный номер телефона.\nПример: +79991234567",
            keyboard=[["В меню"]]
        )
        return

    lead = {
        "source": "telegram_bot",
        "type": "callback_request",
        "phone": text,
        "comment": "Клиент запросил связь с менеджером"
    }

    ok, crm_message = send_to_crm(lead)

    if ok:
        send_message(
            chat_id,
            "Спасибо! Передал ваш контакт менеджеру.",
            keyboard=MAIN_MENU
        )
    else:
        send_message(
            chat_id,
            "Контакт записан, но CRM сейчас недоступна.",
            keyboard=MAIN_MENU
        )

    app.logger.info(f"CALLBACK RESULT: {crm_message}")
    reset_session(user_id)


def process_text(chat_id, user_id, text):
    text = (text or "").strip()
    app.logger.info(f"process_text user_id={user_id}, text={text}, session={sessions.get(user_id)}")

    if text.lower() in ["/start", "/restart", "в меню", "начать заново"]:
        show_main_menu(chat_id, user_id)
        return

    if user_id not in sessions:
        show_main_menu(chat_id, user_id)
        return

    state = sessions[user_id]["state"]

    if state == "main":
        process_main_menu(chat_id, user_id, text)
        return

    if state in ["select_city", "select_class", "select_budget"]:
        process_selection(chat_id, user_id, text)
        return

    if state in ["book_car", "book_city", "book_date_from", "book_date_to", "book_name", "book_phone"]:
        process_booking(chat_id, user_id, text)
        return

    if state == "manager_phone":
        process_manager_request(chat_id, user_id, text)
        return

    show_main_menu(chat_id, user_id)


@app.route("/", methods=["GET"])
def home():
    return "Car rental assistant bot is running", 200


@app.route("/set-webhook", methods=["GET"])
def set_webhook():
    if not BOT_TOKEN:
        return jsonify({"ok": False, "error": "BOT_TOKEN is not set"}), 500

    base_url = request.url_root.rstrip("/")
    webhook_url = f"{base_url}/webhook/{BOT_TOKEN}"

    response = telegram_request("setWebhook", {"url": webhook_url})

    if not response or not response.get("ok"):
        return jsonify({
            "ok": False,
            "webhook_url": webhook_url,
            "telegram_response": response
        }), 500

    return jsonify({
        "ok": True,
        "webhook_url": webhook_url,
        "telegram_response": response
    }), 200


@app.route("/webhook/<path:secret>", methods=["POST"])
def webhook(secret):
    if secret != BOT_TOKEN:
        app.logger.warning("Неверный webhook secret")
        return jsonify({"ok": False, "error": "forbidden"}), 403

    update = request.get_json(silent=True) or {}
    app.logger.info(f"INCOMING UPDATE: {update}")

    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat", {})
    user = message.get("from", {})

    chat_id = chat.get("id")
    user_id = str(user.get("id")) if user.get("id") else None
    text = message.get("text", "")

    if chat_id and user_id:
        process_text(chat_id, user_id, text)

    return jsonify({"ok": True}), 200
