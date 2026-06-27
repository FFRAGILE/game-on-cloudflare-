import json
import random
import logging                # ایمپورت دقیق برای حل مشکل کرش NameError
from datetime import datetime
from urllib.parse import urlparse
from workers import WorkerEntrypoint, Response

# ایمپورت ابزارهای تبدیل مستقیم پایتون به جاوااسکریپت برای حل قطعی خطای ۱۱۰۱
from js import Object, fetch
from pyodide.ffi import to_js as _to_js

# وارد کردن تنظیمات ادمین از فایل config
import config

# تنظیمات لاگر برای ثبت لاگ‌ها در کلودفلر
logging.basicConfig(level=logging.INFO)

# ─── مبدل اختصاصی دیکشنری پایتون به آبجکت جاوااسکریپت ───
def to_js(obj):
    return _to_js(obj, dict_converter=Object.fromEntries)

# ─── نقشه‌برداری مدل‌های درخواستی شما در OpenRouter ───
AGENT_MAPPING = {
    'nemo': 'nvidia/nemotron-3-ultra-550b-a55b:free',
    'gpt': 'openai/gpt-oss-120b:free',
    'llama': 'meta-llama/llama-3.3-70b-instruct:free',
    'qwen': 'qwen/qwen3-next-80b-a3b-instruct:free'
}

AGENT_DISPLAY_NAMES = {
    'nemo': 'Nemotron 3',
    'gpt': 'GPT-OSS',
    'llama': 'Llama 3.3',
    'qwen': 'Qwen 3'
}

GAME_NAMES = {
    'xo': 'X-O',
    'tug': 'Dicemate',
    'td': 'جرئت یا حقیقت'
}

# لیست بازی‌های فعال ربات
GAMES_LIST = [
    {
        'id': 'xo',
        'title': 'X-O',
        'description': '‌',
        'button_text': 'بیا بازی کنیم',
        'callback_prefix': 'join_',
        'image': config.XO_IMAGE_URL
    },
    {
        'id': 'tug',
        'title': 'Dicemate',
        'description': '‌',
        'button_text': 'بیا بازی کنیم',
        'callback_prefix': 'jointug_',
        'image': config.DICEMATE_IMAGE_URL
    },
    {
        'id': 'td',
        'title': 'جرئت یا حقیقت',
        'description': '‌',
        'button_text': 'بیا بازی کنیم',
        'callback_prefix': 'jointd_',
        'image': config.TD_IMAGE_URL
    }
]

DICE_FACES = {
    1: '⚀', 2: '⚁', 3: '⚂', 4: '⚃', 5: '⚄', 6: '⚅'
}

TRUTHS = [
    "بزرگترین سوتی که توی مدرسه دادی چی بود",
    "تا حالا شده یواشکی گوشی دوستت رو چک کنی",
    "اگر یک روز نامرئی بشی اولین کاری که میکنی چیه",
    "عجیب‌ترین چیزی که توی اینترنت سرچ کردی چی بوده"
]

DARES = [
    "یک اسکرین‌شات از آخرین چتی که توی تلگرام کردی رو واسه حریفت بفرست",
    "به مدت ۱ دقیقه مثل یک مرغ صدا دربیار و بال‌بال بزن",
    "یک وویس ۵ ثانیه‌ای بفرست و توش با صدای بلند آواز بخون",
    "با نوک بینی‌ات یک پیام ۳ کلمه‌ای برای حریفت تایپ کن و بفرست"
]

def escape_html(text):
    if not text:
        return ""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def remove_punctuation(text):
    if not text:
        return ""
    punctuations = ["!", "?", "؟", ".", "،", ":", "«", "»", '"', "'", "!", "(", ")"]
    for char in punctuations:
        text = text.replace(char, "")
    return text.strip()

# ساخت کیبورد دوز به صورت دیکشنری خام تلگرام
def make_board_keyboard_dict(board):
    keyboard = []
    row = []
    for i in range(9):
        text = board[i] if board[i] != ' ' else '-'
        row.append({"text": text, "callback_data": f"click_{i}"})
        if len(row) == 3:
            keyboard.append(row)
            row = []
    return {"inline_keyboard": keyboard}

# ساخت کیبورد ادمین به صورت دیکشنری خام تلگرام
def get_admin_keyboard_dict(cfg):
    total_blocks = cfg['tug_blocks'] + 1
    active_model = cfg['active_agent']
    short_name = "Llama 3.3"
    for k, v in AGENT_MAPPING.items():
        if v == active_model:
            short_name = AGENT_DISPLAY_NAMES.get(k, k.upper())
            break
            
    return {
        "inline_keyboard": [
            [{"text": f"تعداد بلوک‌ها {total_blocks} تایی", "callback_data": "set_blocks"}],
            [{"text": f"شکل مسیر {cfg['tug_path_char']}", "callback_data": "set_path"}],
            [{"text": f"مهره بازی {cfg['tug_marker_char']}", "callback_data": "set_marker"}],
            [{"text": f"🤖 مدل فعلی {short_name}", "callback_data": "set_agent"}],
            [{"text": "❌ بستن پنل", "callback_data": "close_admin"}]
        ]
    }


# ─── کلاس ورودی اصلی کلودفلر ورکرز ───
class Default(WorkerEntrypoint):
    
    # متد ارسال درخواست به تلگرام
    async def telegram_post(self, method, payload):
        url = f"https://api.telegram.org/bot{config.API_TOKEN}/{method}"
        headers = {"Content-Type": "application/json"}
        return await self.http_post(url, headers, payload)

    # متد ارسال درخواست‌های POST عمومی
    async def http_post(self, url, headers_dict, payload_dict):
        options = {
            "method": "POST",
            "headers": headers_dict,
            "body": json.dumps(payload_dict)
        }
        js_options = to_js(options)
        res = await fetch(url, js_options)
        res_text = await res.text()
        return res.status, json.loads(res_text) if res_text else None

    # توابع لود و ذخیره دیتابیس هوشمند در Cloudflare KV
    async def get_global_config(self):
        saved = await self.env.GAME_KV.get("global_config")
        if saved:
            return json.loads(saved)
        return {
            'tug_blocks': 24,
            'tug_path_char': '═',
            'tug_marker_char': '🚂',
            'active_agent': 'meta-llama/llama-3.3-70b-instruct:free'
        }

    async def save_global_config(self, cfg):
        await self.env.GAME_KV.put("global_config", json.dumps(cfg))

    async def get_user_name(self, user_id):
        name = await self.env.GAME_KV.get(f"user:{user_id}")
        return name if name else "بازیکن"

    async def save_user_name(self, user_id, first_name):
        await self.env.GAME_KV.put(f"user:{user_id}", first_name)

    async def get_game(self, game_id):
        game_data = await self.env.GAME_KV.get(f"game:{game_id}")
        return json.loads(game_data) if game_data else None

    async def save_game(self, game_id, game_data):
        await self.env.GAME_KV.put(f"game:{game_id}", json.dumps(game_data))

    async def delete_game(self, game_id):
        await self.env.GAME_KV.delete(f"game:{game_id}")

    async def load_cached_questions(self):
        data = await self.env.GAME_KV.get("questions_db")
        return json.loads(data) if data else []

    async def save_cached_questions(self, lines):
        await self.env.GAME_KV.put("questions_db", json.dumps(lines))

    async def get_recent_questions_text(self, limit=30):
        lines = await self.load_cached_questions()
        recent_qs = []
        for line in lines:
            parts = line.split("|")
            if len(parts) == 3:
                recent_qs.append(parts[2])
        return recent_qs[-limit:]

    async def increment_game_counter(self, game_type_id):
        today_date = datetime.now().strftime('%Y-%m-%d')
        key = f"counter:{game_type_id}:{today_date}"
        val = await self.env.GAME_KV.get(key)
        count = int(val) if val else 0
        count += 1
        await self.env.GAME_KV.put(key, str(count))
        return count

    # سیستم مانیتورینگ زنده داخل کلاس ربات روی کلودفلر
    async def init_game_log(self, game_type_id, p1_id, p1_name, p2_id, p2_name):
        if not config.LOG_GROUP_ID:
            return None
            
        current_num = await self.increment_game_counter(game_type_id)
        start_time = datetime.now().strftime('%H:%M:%S')
        p1_safe = escape_html(p1_name)
        p2_safe = escape_html(p2_name)
        game_display_name = GAME_NAMES.get(game_type_id, game_type_id)
        
        log_text = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>گزارش زنده بازی {game_display_name}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>شماره بازی امروز</b> {current_num}\n"
            f"<b>ساعت شروع</b> {start_time}\n"
            f"<b>تعداد بازیکنان</b> ۲ نفر\n\n"
            f"👤 <b>بازیکن اول</b> {p1_safe} (آیدی <code>{p1_id}</code>)\n"
            f"👤 <b>بازیکن دوم</b> {p2_safe} (آیدی <code>{p2_id}</code>)\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚙️ <b>آخرین حرکت‌ها</b>\n"
            f"└─ ساعت {start_time} بازی استارت شد"
        )
        
        try:
            status, res = await self.telegram_post("sendMessage", {
                "chat_id": config.LOG_GROUP_ID,
                "text": log_text,
                "parse_mode": "HTML"
            })
            if status == 200:
                return {
                    'log_message_id': res['result']['message_id'],
                    'game_num': current_num,
                    'start_time': start_time,
                    'moves_log': [f"ساعت {start_time} بازی استارت شد"]
                }
        except Exception as e:
            logging.error(f"Error logging start: {e}")
        return None

    async def update_game_log(self, game, action_desc, final_result=None):
        if not config.LOG_GROUP_ID or 'log_info' not in game or not game['log_info']:
            return
            
        log_info = game['log_info']
        msg_id = log_info['log_message_id']
        game_num = log_info['game_num']
        start_time = log_info['start_time']
        
        action_time = datetime.now().strftime('%H:%M:%S')
        log_info['moves_log'].append(f"ساعت {action_time} {remove_punctuation(action_desc)}")
        
        p1_safe = escape_html(game['p1_name'])
        p1_id = game['p1']
        p2_safe = escape_html(game['p2_name'])
        p2_id = game['p2']
        
        game_type_id = game['type']
        game_display_name = GAME_NAMES.get(game_type_id, game_type_id)
            
        moves_str = "\n".join([f"├─ {m}" for m in log_info['moves_log'][:-1]])
        if log_info['moves_log']:
            moves_str += f"\n└─ <b>{log_info['moves_log'][-1]}</b>" if moves_str else f"└─ <b>{log_info['moves_log'][-1]}</b>"
        
        log_text = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>گزارش زنده بازی {game_display_name}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>شماره بازی امروز</b> {game_num}\n"
            f"<b>ساعت شروع</b> {start_time}\n"
            f"<b>تعداد بازیکنان</b> ۲ نفر\n\n"
            f"👤 <b>بازیکن اول</b> {p1_safe} (آیدی <code>{p1_id}</code>)\n"
            f"👤 <b>بازیکن دوم</b> {p2_safe} (آیدی <code>{p2_id}</code>)\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚙️ <b>آخرین حرکت‌ها</b>\n"
            f"{moves_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━"
        )
        
        if final_result:
            log_text += f"\n🏁 <b>نتیجه نهایی بازی</b> {escape_html(remove_punctuation(final_result))}"
            
        try:
            await self.telegram_post("editMessageText", {
                "text": log_text,
                "chat_id": config.LOG_GROUP_ID,
                "message_id": msg_id,
                "parse_mode": "HTML"
            })
        except Exception as e:
            logging.error(f"Error editing log in group: {e}")

    # متدهای لود هوشمند سوالات از کلودفلر و هوش مصنوعی
    async def fetch_multiple_questions_from_api(self, type_key):
        api_key = config.OPENROUTER_API_KEY
        if not api_key or "sk-or-" not in api_key:
            return []

        url = "https://openrouter.ai/api/v1/chat/completions"
        cfg = await self.get_global_config()
        active_model = cfg.get('active_agent', 'meta-llama/llama-3.3-70b-instruct:free')
        
        prompt_type = "Truth (حقیقت) questions" if type_key == "truth" else "Dare (جرئت) challenges"
        all_past_qs = await self.get_recent_questions_text(limit=25)
        
        avoid_instruction = ""
        if all_past_qs:
            past_list = "\n".join([f"- {q}" for q in all_past_qs])
            avoid_instruction = (
                f"\n⚠️ خیلی مهم: به هیچ وجه سوالات تکراری ننویس و اصلاً چالش‌هایی شبیه به این موارد اخیر طراحی نکن:\n"
                f"{past_list}"
            )
            
        prompt = (
            f"You are a friendly, funny, and highly creative Persian/Farsi game host (Agent) for a Truth or Dare game.\n"
            f"Generate exactly 10 distinct, extremely funny, unexpected, and non-cliché '{prompt_type}' for two close friends.\n\n"
            f"STRICT RULES:\n"
            f"1. AVOID standard, boring, or cliché questions. Be highly unexpected, unique, and cheeky!\n"
            f"2. Write in extremely informal, colloquial Persian (Farsi خودمونی).\n"
            f"3. Each challenge MUST be short (under 15 words) and occupy exactly ONE line.\n"
            f"4. Do NOT number them, do not use bullet points (like -, *, 1, 2), do not include any English text, emojis, quotation marks, or explanations.\n"
            f"5. Just output the 10 challenges, each on a new line. Exactly 10 lines of text."
        )
        
        payload = {
            "model": active_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 1.0,
            "max_tokens": 500
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        start_time = datetime.now()
        try:
            status, res_data = await self.http_post(url, headers, payload)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            if status == 200:
                logging.info(f"OpenRouter API completed | Model: {active_model} | Latency: {latency:.0f}ms")
                raw_text = res_data['choices'][0]['message']['content'].strip()
                raw_lines = raw_text.split("\n")
                cleaned_questions = []
                for line in raw_lines:
                    q = remove_punctuation(line).strip()
                    q = q.lstrip("0123456789.-*•()_[]/ ").strip()
                    if q:
                        cleaned_questions.append(q)
                return cleaned_questions[:10]
        except Exception as e:
            logging.error(f"Error calling OpenRouter API: {e}")
        return []

    async def get_challenge_from_cache_or_api(self, choice_type):
        type_key = "truth" if choice_type == "حقیقت" else "dare"
        lines = await self.load_cached_questions()
        
        unused_indices = []
        for idx, line in enumerate(lines):
            parts = line.split("|")
            if len(parts) == 3:
                q_type, status, q_text = parts
                if q_type == type_key and status == "unused":
                    unused_indices.append(idx)
                    
        if unused_indices:
            chosen_idx = random.choice(unused_indices)
            parts = lines[chosen_idx].split("|")
            lines[chosen_idx] = f"{type_key}|used|{parts[2]}"
            await self.save_cached_questions(lines)
            return escape_html(parts[2])
            
        logging.info(f"No unused {type_key} challenges in cache. Fetching 10 new ones from API...")
        new_questions = await self.fetch_multiple_questions_from_api(type_key)
        
        if not new_questions:
            fallback = random.choice(TRUTHS if choice_type == "حقیقت" else DARES)
            return escape_html(remove_punctuation(fallback))
            
        for q in new_questions:
            lines.append(f"{type_key}|unused|{q}")
            
        unused_indices = [i for i in range(len(lines)) if lines[i].startswith(f"{type_key}|unused|")]
        chosen_idx = random.choice(unused_indices)
        parts = lines[chosen_idx].split("|")
        lines[chosen_idx] = f"{type_key}|used|{parts[2]}"
        await self.save_cached_questions(lines)
        return escape_html(parts[2])

    async def fetch(self, request):
        url_obj = urlparse(str(request.url))
        path = url_obj.path
        
        if path == "/set_webhook":
            webhook_url = f"https://{url_obj.hostname}/"
            status, res = await self.telegram_post("setWebhook", {"url": webhook_url})
            return Response(f"Webhook setting request sent to {webhook_url}. Response: {json.dumps(res)}")
            
        if request.method == "POST":
            try:
                body_text = await request.text()
                update = json.loads(body_text)
                await self.handle_update(update)
            except Exception as e:
                logging.error(f"Error handling webhook request: {e}")
                
        return Response("OK")

    async def handle_update(self, update):
        if "inline_query" in update:
            await self.handle_inline_query(update["inline_query"])
        elif "callback_query" in update:
            await self.handle_callback(update["callback_query"])
        elif "message" in update:
            await self.handle_message(update["message"])

    async def handle_message(self, message):
        user_id = message["from"]["id"]
        user_name = message["from"]["first_name"]
        text = message.get("text", "")
        
        await self.save_user_name(user_id, user_name)
        
        if text.startswith("/start") or text.startswith("/help"):
            welcome_text = (
                "درودددددد جیگر\n\n"
                "  واسه بازی کردن باید ایدی رباتو توی پیوی کسی که میخوای باهاش بازی کنی بنویسی  "
                "بعدش یکم صبر کنی تا لیست بازیا بالا بیاد بعدش بازیتو انتخاب کنی"
            )
            await self.telegram_post("sendMessage", {
                "chat_id": user_id,
                "text": welcome_text
            })

    async def handle_inline_query(self, query):
        user_id = query["from"]["id"]
        user_name = query["from"]["first_name"]
        query_id = query["id"]
        
        await self.save_user_name(user_id, user_name)
        search_text = query.get("query", "").strip().lower()
        results = []
        
        if user_id == config.ADMIN_ID:
            results.append({
                "type": "article",
                "id": "admin_settings",
                "title": "🛠 تنظیمات ربات مدیریت",
                "description": "تغییر جاده مهره‌ها و بلوک‌های بازی فقط شما می‌بینید",
                "input_message_content": {
                    "message_text": "پنل مدیریت ربات باز شد\nبرای تغییر تنظیمات زنده ربات روی دکمه زیر کلیک کنید"
                },
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "⚙️ باز کردن پنل تنظیمات", "callback_data": "admin_panel"}]
                    ]
                },
                "thumbnail_url": "https://img.icons8.com/color/100/000000/settings.png",
                "thumbnail_width": 100,
                "thumbnail_height": 100
            })
            
        for game in GAMES_LIST:
            if (not search_text or 
                search_text in game['title'].lower() or 
                search_text in game['description'].lower() or 
                search_text in game['id']):
                
                results.append({
                    "type": "article",
                    "id": game['id'],
                    "title": game['title'],
                    "description": game['description'],
                    "input_message_content": {
                        "message_text": f"{user_name} تو رو به بازی {game['title']} دعوت کرده رو دکمه زیر بزن تا شروع کنیم"
                    },
                    "reply_markup": {
                        "inline_keyboard": [
                            [{"text": game['button_text'], "callback_data": f"{game['callback_prefix']}{user_id}"}]
                        ]
                    },
                    "thumbnail_url": game['image'],
                    "thumbnail_width": 100,
                    "thumbnail_height": 100
                })
                
        await self.telegram_post("answerInlineQuery", {
            "inline_query_id": query_id,
            "results": results,
            "cache_time": 1
        })

    async def handle_callback(self, callback):
        game_id = callback.get("inline_message_id")
        clicker_id = callback["from"]["id"]
        clicker_name = escape_html(callback["from"]["first_name"])
        callback_id = callback["id"]
        data = callback["data"]

        if data == "admin_panel":
            if clicker_id != config.ADMIN_ID:
                try:
                    await self.telegram_post("answerCallbackQuery", {
                        "callback_query_id": callback_id,
                        "text": "شما ادمین ربات نیستید جیگر",
                        "show_alert": True
                    })
                except Exception: pass
                return
            cfg = await self.get_global_config()
            await self.telegram_post("editMessageText", {
                "text": "<b>⚙️ پنل مدیریت ربات</b>\nتنظیمات فعلی دایس‌میت را از منوی زیر تغییر دهید",
                "inline_message_id": game_id,
                "reply_markup": get_admin_keyboard_dict(cfg),
                "parse_mode": "HTML"
            })
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        elif data == "set_agent":
            if clicker_id != config.ADMIN_ID: return
            markup = {
                "inline_keyboard": [
                    [
                        {"text": "Nemotron 3 🟢", "callback_data": "save_agent_nemo"},
                        {"text": "GPT-OSS 🔵", "callback_data": "save_agent_gpt"}
                    ],
                    [
                        {"text": "Llama 3.3 🦙", "callback_data": "save_agent_llama"},
                        {"text": "Qwen 3 🔴", "callback_data": "save_agent_qwen"}
                    ],
                    [{"text": "🔙 برگشت", "callback_data": "admin_panel"}]
                ]
            }
            await self.telegram_post("editMessageText", {
                "text": "🤖 مدل هوش مصنوعی OpenRouter را برای بخش جرئت یا حقیقت انتخاب کنید",
                "inline_message_id": game_id,
                "reply_markup": markup,
                "parse_mode": "HTML"
            })
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        elif data.startswith("save_agent_"):
            if clicker_id != config.ADMIN_ID: return
            key = data.replace("save_agent_", "")
            if key in AGENT_MAPPING:
                cfg = await self.get_global_config()
                cfg['active_agent'] = AGENT_MAPPING[key]
                await self.save_global_config(cfg)
                try:
                    await self.telegram_post("answerCallbackQuery", {
                        "callback_query_id": callback_id,
                        "text": "مدل فعال تغییر یافت"
                    })
                except Exception: pass
                
            cfg = await self.get_global_config()
            await self.telegram_post("editMessageText", {
                "text": "<b>⚙️ پنل مدیریت ربات</b>\nتنظیمات فعلی دایس‌میت را از منوی زیر تغییر دهید",
                "inline_message_id": game_id,
                "reply_markup": get_admin_keyboard_dict(cfg),
                "parse_mode": "HTML"
            })
            return

        elif data == "set_blocks":
            if clicker_id != config.ADMIN_ID: return
            markup = {
                "inline_keyboard": [
                    [{"text": "۱۷ تایی ۸ تا هر طرف", "callback_data": "save_blocks_16"}],
                    [{"text": "۲۵ تایی ۱۲ تا هر طرف", "callback_data": "save_blocks_24"}],
                    [{"text": "🔙 برگشت", "callback_data": "admin_panel"}]
                ]
            }
            await self.telegram_post("editMessageText", {
                "text": "📏 تعداد کل خانه‌های بازی دایس‌میت را انتخاب کنید",
                "inline_message_id": game_id,
                "reply_markup": markup
            })
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        elif data.startswith("save_blocks_"):
            if clicker_id != config.ADMIN_ID: return
            new_blocks = int(data.replace("save_blocks_", ""))
            cfg = await self.get_global_config()
            cfg['tug_blocks'] = new_blocks
            await self.save_global_config(cfg)
            try:
                await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "تعداد خانه‌ها تغییر کرد"})
            except Exception: pass
            
            cfg = await self.get_global_config()
            await self.telegram_post("editMessageText", {
                "text": "<b>⚙️ پنل مدیریت ربات</b>\nتنظیمات فعلی دایس‌میت را از منوی زیر تغییر دهید",
                "inline_message_id": game_id,
                "reply_markup": get_admin_keyboard_dict(cfg),
                "parse_mode": "HTML"
            })
            return

        elif data == "set_path":
            if clicker_id != config.ADMIN_ID: return
            markup = {
                "inline_keyboard": [
                    [{"text": "طرح ریل ═", "callback_data": "save_path_═"}],
                    [{"text": "طرح جاده ─", "callback_data": "save_path_─"}],
                    [{"text": "طرح بافت‌دار ░", "callback_data": "save_path_░"}],
                    [{"text": "طرح دایره ○", "callback_data": "save_path_○"}],
                    [{"text": "🔙 برگشت", "callback_data": "admin_panel"}]
                ]
            }
            await self.telegram_post("editMessageText", {
                "text": "🛣 شکل ظاهری مسیر حرکت را انتخاب کنید",
                "inline_message_id": game_id,
                "reply_markup": markup
            })
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        elif data.startswith("save_path_"):
            if clicker_id != config.ADMIN_ID: return
            new_path = data.replace("save_path_", "")
            cfg = await self.get_global_config()
            cfg['tug_path_char'] = new_path
            await self.save_global_config(cfg)
            try:
                await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "طرح مسیر تغییر کرد"})
            except Exception: pass
            
            cfg = await self.get_global_config()
            await self.telegram_post("editMessageText", {
                "text": "<b>⚙️ پنل مدیریت ربات</b>\nتنظیمات فعلی دایس‌میت را از منوی زیر تغییر دهید",
                "inline_message_id": game_id,
                "reply_markup": get_admin_keyboard_dict(cfg),
                "parse_mode": "HTML"
            })
            return

        elif data == "set_marker":
            if clicker_id != config.ADMIN_ID: return
            markup = {
                "inline_keyboard": [
                    [{"text": "قطار 🚂", "callback_data": "save_marker_🚂"}],
                    [{"text": "ماشین 🏎", "callback_data": "save_marker_🏎"}],
                    [{"text": "سفینه 🛸", "callback_data": "save_marker_🛸"}],
                    [{"text": "دایره سرخ 🔴", "callback_data": "save_marker_🔴"}],
                    [{"text": "🔙 برگشت", "callback_data": "admin_panel"}]
                ]
            }
            await self.telegram_post("editMessageText", {
                "text": "🎯 مهره متحرک وسط بازی را انتخاب کنید",
                "inline_message_id": game_id,
                "reply_markup": markup
            })
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        elif data.startswith("save_marker_"):
            if clicker_id != config.ADMIN_ID: return
            new_marker = data.replace("save_marker_", "")
            cfg = await self.get_global_config()
            cfg['tug_marker_char'] = new_marker
            await self.save_global_config(cfg)
            try:
                await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "مهره تغییر کرد"})
            except Exception: pass
            
            cfg = await self.get_global_config()
            await self.telegram_post("editMessageText", {
                "text": "<b>⚙️ پنل مدیریت ربات</b>\nتنظیمات فعلی دایس‌میت را از منوی زیر تغییر دهید",
                "inline_message_id": game_id,
                "reply_markup": get_admin_keyboard_dict(cfg),
                "parse_mode": "HTML"
            })
            return

        elif data == "close_admin":
            if clicker_id != config.ADMIN_ID: return
            try:
                await self.telegram_post("editMessageText", {
                    "text": "🛠 پنل مدیریت بسته شد",
                    "inline_message_id": game_id,
                    "reply_markup": None
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass
            return

        if not game_id:
            try:
                await self.telegram_post("answerCallbackQuery", {
                    "callback_query_id": callback_id,
                    "text": "این دکمه فقط واسه بازی‌های اینلاین کار میکنه",
                    "show_alert": True
                })
            except Exception: pass
            return

        if data.startswith("join_"):
            p1_id = int(data.split("_")[1])
            p2_id = clicker_id
            
            if p1_id == p2_id:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "نمی‌تونی با خودت بازی کنی", "show_alert": True})
                except Exception: pass
                return
                
            active_game = await self.get_game(game_id)
            if active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "این بازی قبلاً شروع شده"})
                except Exception: pass
                return
                
            p1_name = await self.get_user_name(p1_id)
            
            game_data = {
                'type': 'xo',
                'p1': p1_id,
                'p2': p2_id,
                'p1_name': p1_name,
                'p2_name': clicker_name,
                'board': [' '] * 9,
                'turn': p1_id,
                'log_info': None
            }
            
            log_info = await self.init_game_log("xo", p1_id, p1_name, p2_id, clicker_name)
            if log_info:
                game_data['log_info'] = log_info
                
            await self.save_game(game_id, game_data)
            
            start_text = f"بازی شروع شد نوبت {p1_name} X\nبازیکن دوم {clicker_name} O"
            markup = make_board_keyboard_dict(game_data['board'])
            try:
                await self.telegram_post("editMessageText", {
                    "text": start_text,
                    "inline_message_id": game_id,
                    "reply_markup": markup
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی شروع شد"})
            except Exception: pass

        elif data.startswith("jointug_"):
            p1_id = int(data.split("_")[1])
            p2_id = clicker_id
            
            if p1_id == p2_id:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "نمی‌تونی با خودت بازی کنی", "show_alert": True})
                except Exception: pass
                return
                
            active_game = await self.get_game(game_id)
            if active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "این بازی قبلاً شروع شده"})
                except Exception: pass
                return
                
            p1_name = await self.get_user_name(p1_id)
            cfg = await self.get_global_config()
            center_pos = cfg['tug_blocks'] // 2
            
            game_data = {
                'type': 'tug',
                'p1': p1_id,
                'p2': p2_id,
                'p1_name': p1_name,
                'p2_name': clicker_name,
                'position': center_pos,
                'blocks': cfg['tug_blocks'],
                'path_char': cfg['tug_path_char'],
                'marker_char': cfg['tug_marker_char'],
                'turn': p1_id,
                'rolls_log': [],
                'log_info': None
            }
            
            log_info = await self.init_game_log("tug", p1_id, p1_name, p2_id, clicker_name)
            if log_info:
                game_data['log_info'] = log_info
                
            await self.save_game(game_id, game_data)
            
            track_str = render_tug_track(center_pos, game_data['blocks'], game_data['path_char'], game_data['marker_char'])
            p1_mention = f'<a href="tg://user?id={p1_id}">{p1_name}</a>'
            p2_mention = f'<a href="tg://user?id={p2_id}">{clicker_name}</a>'
            
            markup = {"inline_keyboard": [[{"text": "تاس بنداز", "callback_data": "roll_dice"}]]}
            start_text = f"{p1_mention} {track_str} {p2_mention}\n\nنوبت: {p1_name} (راست)"
            
            try:
                await self.telegram_post("editMessageText", {
                    "text": start_text,
                    "inline_message_id": game_id,
                    "reply_markup": markup,
                    "parse_mode": "HTML"
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی شروع شد"})
            except Exception: pass

        elif data.startswith("jointd_"):
            p1_id = int(data.split("_")[1])
            p2_id = clicker_id
            
            if p1_id == p2_id:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "نمی‌تونی با خودت بازی کنی", "show_alert": True})
                except Exception: pass
                return
                
            active_game = await self.get_game(game_id)
            if active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "این بازی قبلاً شروع شده"})
                except Exception: pass
                return
                
            p1_name = await self.get_user_name(p1_id)
            
            game_data = {
                'type': 'td',
                'p1': p1_id,
                'p2': p2_id,
                'p1_name': p1_name,
                'p2_name': clicker_name,
                'turn': p1_id,
                'state': 'choose',
                'log_info': None
            }
            
            log_info = await self.init_game_log("td", p1_id, p1_name, p2_id, clicker_name)
            if log_info:
                game_data['log_info'] = log_info
                
            await self.save_game(game_id, game_data)
            
            p1_mention = f'<a href="tg://user?id={p1_id}">{p1_name}</a>'
            p2_mention = f'<a href="tg://user?id={p2_id}">{clicker_name}</a>'
            
            markup = {
                "inline_keyboard": [
                    [
                        {"text": "حقیقت", "callback_data": "td_truth"},
                        {"text": "جرئت", "callback_data": "td_dare"}
                    ],
                    [{"text": "❌ پایان بازی", "callback_data": "td_end"}]
                ]
            }
            start_text = f"بازیکنان: {p1_mention} vs {p2_mention}\n\n{p1_mention} نوبت توئه جیگر! جرئت یا حقیقت؟\n🤖 ایجنت منتظر انتخابته..."
            
            try:
                await self.telegram_post("editMessageText", {
                    "text": start_text,
                    "inline_message_id": game_id,
                    "reply_markup": markup,
                    "parse_mode": "HTML"
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی شروع شد"})
            except Exception: pass

        elif data in ["td_truth", "td_dare"]:
            active_game = await self.get_game(game_id)
            if not active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی پیدا نشد یا خیلی وقته ازش گذشته.", "show_alert": True})
                except Exception: pass
                return
                
            if clicker_id != active_game['turn']:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "هنوز نوبتت نشده جیگر!", "show_alert": True})
                except Exception: pass
                return
                
            if active_game.get('state') == 'task':
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "ایجنت داره فکر میکنه کمی صبر کن", "show_alert": True})
                except Exception: pass
                return
                
            choice_type = "حقیقت" if data == "td_truth" else "جرئت"
            active_game['state'] = 'task'
            
            loading_markup = {"inline_keyboard": [[{"text": "⏳ ایجنت در حال فکر کردن...", "callback_data": "td_loading_prevent"}]]}
            try:
                await self.telegram_post("editMessageText", {
                    "text": f"🤖 ایجنت در حال طرح چالش {choice_type} جدید بدون تکرار است...",
                    "inline_message_id": game_id,
                    "reply_markup": loading_markup
                })
            except Exception: pass
            
            prompt = await self.get_challenge_from_cache_or_api(choice_type)
            cfg = await self.get_global_config()
            active_agent = cfg.get('active_agent', 'meta-llama/llama-3.3-70b-instruct:free')
            agent_display_name = "LLAMA 3.3"
            for k, v in AGENT_MAPPING.items():
                if v == active_agent:
                    agent_display_name = AGENT_DISPLAY_NAMES.get(k, k.upper()).upper()
                    break
                    
            player_mention = f'<a href="tg://user?id={clicker_id}">{clicker_name}</a>'
            opp_id = active_game['p2'] if clicker_id == active_game['p1'] else active_game['p1']
            opp_name = active_game['p2_name'] if clicker_id == active_game['p1'] else active_game['p1_name']
            opp_mention = f'<a href="tg://user?id={opp_id}">{opp_name}</a>'
            
            markup = {"inline_keyboard": [[{"text": "انجام دادم / نوبت بعدی", "callback_data": "td_next"}]]}
            task_text = f"حریفت: {opp_mention}\n\nنوبت: {player_mention}\nانتخاب: <b>{choice_type}</b>\n\n🤖 **چالش ایجنت ({agent_display_name}):**\n« {prompt} »"
            
            await self.save_game(game_id, active_game)
            
            await self.update_game_log(active_game, f"گزینه {choice_type} انتخاب شد. ایجنت {agent_display_name} پرسید: « {prompt} »")
            
            try:
                await self.telegram_post("editMessageText", {
                    "text": task_text,
                    "inline_message_id": game_id,
                    "reply_markup": markup,
                    "parse_mode": "HTML"
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": f"شما {choice_type} رو با ایجنت {active_agent.upper()} انتخاب کردی"})
            except Exception: pass

        elif data == "td_next":
            active_game = await self.get_game(game_id)
            if not active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی پیدا نشد یا خیلی وقته ازش گذشته.", "show_alert": True})
                except Exception: pass
                return
                
            if clicker_id != active_game['turn']:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "هنوز نوبتت نشده جیگر!", "show_alert": True})
                except Exception: pass
                return
                
            await self.update_game_log(active_game, f"چالش را انجام داد و نوبت را واگذار کرد.")
            
            active_game['turn'] = active_game['p2'] if clicker_id == active_game['p1'] else active_game['p1']
            active_game['state'] = 'choose'
            await self.save_game(game_id, active_game)
            
            next_player_id = active_game['turn']
            next_player_name = active_game['p1_name'] if next_player_id == active_game['p1'] else active_game['p2_name']
            next_player_mention = f'<a href="tg://user?id={next_player_id}">{next_player_name}</a>'
            
            p1_mention = f'<a href="tg://user?id={active_game["p1"]}">{active_game["p1_name"]}</a>'
            p2_mention = f'<a href="tg://user?id={active_game["p2"]}">{active_game["p2_name"]}</a>'
            
            markup = {
                "inline_keyboard": [
                    [
                        {"text": "حقیقت", "callback_data": "td_truth"},
                        {"text": "جرئت", "callback_data": "td_dare"}
                    ],
                    [{"text": "❌ پایان بازی", "callback_data": "td_end"}]
                ]
            }
            choose_text = f"بازیکنان: {p1_mention} vs {p2_mention}\n\n{next_player_mention} نوبت توئه جیگر! جرئت یا حقیقت؟\n🤖 ایجنت منتظر انتخابته..."
            
            try:
                await self.telegram_post("editMessageText", {
                    "text": choose_text,
                    "inline_message_id": game_id,
                    "reply_markup": markup,
                    "parse_mode": "HTML"
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "نوبت با موفقیت عوض شد"})
            except Exception: pass

        elif data == "td_end":
            active_game = await self.get_game(game_id)
            if not active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی پیدا نشد یا خیلی وقته ازش گذشته.", "show_alert": True})
                except Exception: pass
                return
                
            if clicker_id != active_game['p1'] and clicker_id != active_game['p2']:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "شما عضو این بازی نیستید!", "show_alert": True})
                except Exception: pass
                return
                
            await self.update_game_log(active_game, f"دکمه اتمام بازی را زد.", final_result="بازی توسط بازیکنان به پایان رسید.")
            await self.delete_game(game_id)
            
            try:
                await self.telegram_post("editMessageText", {
                    "text": "بازی جرئت یا حقیقت به پایان رسید.",
                    "inline_message_id": game_id,
                    "reply_markup": None
                })
            except Exception: pass
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی به پایان رسید"})
            except Exception: pass

        elif data == "td_loading_prevent":
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "کمی صبر کن جیگر، ایجنت داره چالش برات مینویسه", "show_alert": True})
            except Exception: pass

        elif data == "roll_dice":
            active_game = await self.get_game(game_id)
            if not active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی پیدا نشد یا خیلی وقته ازش گذشته.", "show_alert": True})
                except Exception: pass
                return
                
            if clicker_id != active_game['turn']:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "هنوز نوبتت نشده", "show_alert": True})
                except Exception: pass
                return
                
            roll = random.randint(1, 6)
            dice_icon = DICE_FACES[roll]
            roller_name = active_game['p1_name'] if clicker_id == active_game['p1'] else active_game['p2_name']
            blocks_limit = active_game.get('blocks', 24)
            
            if clicker_id == active_game['p1']:
                active_game['position'] += roll
                direction_text = "راست"
            else:
                active_game['position'] -= roll
                direction_text = "چپ"
                
            active_game['position'] = max(0, min(blocks_limit, active_game['position']))
            pos = active_game['position']
            
            active_game['rolls_log'].append(f"{roller_name}: {dice_icon} ({roll}) 👈 سمت {direction_text}")
            action_desc = f"{roller_name} تاس {dice_icon} {roll} انداخت و مهره به {direction_text} رفت"
            
            p1_mention = f'<a href="tg://user?id={active_game["p1"]}">{active_game["p1_name"]}</a>'
            p2_mention = f'<a href="tg://user?id={active_game["p2"]}">{active_game["p2_name"]}</a>'
            log_str = "\n".join(active_game['rolls_log'])
            
            if pos == blocks_limit:
                track_str = render_tug_track(blocks_limit, blocks_limit, active_game['path_char'], active_game['marker_char'])
                text = f"{p1_mention} {track_str} {p2_mention}\n\n<b>لاگ تاس‌ها</b>\n{log_str}\n\nبازی تموم شد {active_game['p1_name']} برنده شد"
                
                await self.update_game_log(active_game, action_desc, final_result=f"بازیکن {active_game['p1_name']} برنده شد")
                await self.delete_game(game_id)
                try:
                    await self.telegram_post("editMessageText", {
                        "text": text,
                        "inline_message_id": game_id,
                        "reply_markup": None,
                        "parse_mode": "HTML"
                    })
                except Exception: pass
                
            elif pos <= 0:
                track_str = render_tug_track(0, blocks_limit, active_game['path_char'], active_game['marker_char'])
                text = f"{p1_mention} {track_str} {p2_mention}\n\n<b>لاگ تاس‌ها</b>\n{log_str}\n\nبازی تموم شد {active_game['p2_name']} برنده شد"
                
                await self.update_game_log(active_game, action_desc, final_result=f"بازیکن {active_game['p2_name']} برنده شد")
                await self.delete_game(game_id)
                try:
                    await self.telegram_post("editMessageText", {
                        "text": text,
                        "inline_message_id": game_id,
                        "reply_markup": None,
                        "parse_mode": "HTML"
                    })
                except Exception: pass
                
            else:
                active_game['turn'] = active_game['p2'] if clicker_id == active_game['p1'] else active_game['p1']
                await self.save_game(game_id, active_game)
                
                next_player_name = active_game['p1_name'] if active_game['turn'] == active_game['p1'] else active_game['p2_name']
                next_direction = "راست" if active_game['turn'] == active_game['p1'] else "چپ"
                
                await self.update_game_log(active_game, action_desc)
                track_str = render_tug_track(pos, blocks_limit, active_game['path_char'], active_game['marker_char'])
                
                markup = {"inline_keyboard": [[{"text": "تاس بنداز", "callback_data": "roll_dice"}]]}
                update_text = f"{p1_mention} {track_str} {p2_mention}\n\n<b>لاگ تاس‌ها</b>\n{log_str}\n\nنوبت {next_player_name} {next_direction}"
                try:
                    await self.telegram_post("editMessageText", {
                        "text": update_text,
                        "inline_message_id": game_id,
                        "reply_markup": markup,
                        "parse_mode": "HTML"
                    })
                except Exception: pass
                
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": f"تاس شما {roll}"})
            except Exception: pass

        elif data.startswith("click_"):
            active_game = await self.get_game(game_id)
            if not active_game:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "بازی پیدا نشد یا خیلی وقته ازش گذشته", "show_alert": True})
                except Exception: pass
                return
                
            if clicker_id != active_game['turn']:
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "هنوز نوبتت نشده", "show_alert": True})
                except Exception: pass
                return
                
            cell_index = int(data.split("_")[1])
            if active_game['board'][cell_index] != ' ':
                try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id, "text": "این خانه قبلاً پر شده", "show_alert": True})
                except Exception: pass
                return
                
            symbol = 'X' if clicker_id == active_game['p1'] else 'O'
            active_game['board'][cell_index] = symbol
            
            action_desc = f"علامت {symbol} را در خانه شماره {cell_index + 1} قرار داد"
            
            winner = check_winner(active_game['board'])
            if winner:
                if winner == 'Draw':
                    text = " مساوی "
                    final_result = "بازی مساوی شد"
                else:
                    winner_name = active_game['p1_name'] if winner == 'X' else active_game['p2_name']
                    text = f"{winner_name} برنده شد {winner}"
                    final_result = f"بازیکن {winner_name} برنده شد"
                    
                await self.update_game_log(active_game, action_desc, final_result=final_result)
                await self.delete_game(game_id)
                try:
                    await self.telegram_post("editMessageText", {
                        "text": text,
                        "inline_message_id": game_id,
                        "reply_markup": None
                    })
                except Exception: pass
            else:
                await self.update_game_log(active_game, action_desc)
                active_game['turn'] = active_game['p2'] if clicker_id == active_game['p1'] else active_game['p1']
                await self.save_game(game_id, active_game)
                
                next_player_name = active_game['p1_name'] if active_game['turn'] == active_game['p1'] else active_game['p2_name']
                current_symbol = 'X' if active_game['turn'] == active_game['p1'] else 'O'
                
                markup = make_board_keyboard_dict(active_game['board'])
                try:
                    await self.telegram_post("editMessageText", {
                        "text": f"در حال بازی...\nنوبت {next_player_name} {current_symbol}",
                        "inline_message_id": game_id,
                        "reply_markup": markup
                    })
                except Exception: pass
                
            try: await self.telegram_post("answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception: pass