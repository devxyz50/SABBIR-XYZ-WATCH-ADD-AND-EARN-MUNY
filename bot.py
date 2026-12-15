import os
import time
import random
import string
import requests
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# ================= CONFIG =================
ADMIN_ID = int(os.getenv("ADMIN_ID", "8752830051"))
BOT_TOKEN = os.getenv("BOT_TOKEN", "9068034950:AAFzckcKze0R57NwnUTEkOEN_pM3xBTVwVo")
VPLINK_TOKEN = os.getenv("VPLINK_TOKEN", "0bde4487a78ea474097abaf20aaf0ec176431f29")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "https://custom-sms-210u.onrender.com").rstrip("/")
REWARD_AMOUNT = float(os.getenv("REWARD_AMOUNT", "5.0"))  # প্রতি এডে কত টাকা
AD_COOLDOWN = 15  # সেকেন্ড (একই ইউজার বারবার যেন টাকা না নিতে পারে)

# ================= STORAGE =================
# মেমোরি স্টোরেজ (Render রিস্টার্ট হলে রিসেট হবে, প্রয়োজনে DB ব্যবহার করা যাবে)
users = {}         # { user_id: {"balance": 0.0, "ads": 0, "last_ad": 0, "pending": 0} }
admin_state = {}   # { admin_id: {"step": "url"|"token", "url": "..."} }

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================= TELEGRAM HELPERS =================
def tg_api(method: str, payload: dict):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    try:
        r = requests.post(url, json=payload, timeout=15)
        return r.json()
    except Exception as e:
        print("TG API Error:", e)
        return {"ok": False, "description": str(e)}

def send_message(chat_id, text, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendMessage", payload)

def edit_message(chat_id, message_id, text, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("editMessageText", payload)

def answer_callback(callback_id, text=""):
    return tg_api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

# ================= VPLINK SHORTENER =================
def shorten_url(long_url: str) -> str | None:
    """VPLINK API দিয়ে শর্টলিংক তৈরি করে"""
    api_url = f"https://vplink.in/api?api={VPLINK_TOKEN}&url={requests.utils.quote(long_url, safe='')}&format=text"
    try:
        res = requests.get(api_url, timeout=15)
        text = res.text.strip()
        if text.startswith("http"):
            return text
        print("VPLINK unexpected response:", text)
        return None
    except Exception as e:
        print("VPLINK Error:", e)
        return None

# ================= USER DATA HELPERS =================
def get_user(user_id: int):
    if user_id not in users:
        users[user_id] = {
            "balance": 0.0,
            "ads": 0,
            "last_ad": 0,
            "pending": 0
        }
    return users[user_id]

# ================= KEYBOARDS =================
def main_menu_keyboard(user_id: int):
    rows = [
        [{"text": "📺 Watch Ad (এড দেখুন)", "callback_data": "watch_ad"}],
        [
            {"text": "💰 ব্যালেন্স", "callback_data": "check_balance"},
            {"text": "👤 প্রোফাইল", "callback_data": "profile"},
        ]
    ]
    if user_id == ADMIN_ID:
        rows.append([{"text": "⚙️ Admin Panel", "callback_data": "admin_panel"}])
    return {"inline_keyboard": rows}

# ================= WEBHOOK HANDLER =================
@app.post("/webhook")
async def telegram_webhook(request: Request):
    global BOT_TOKEN, BASE_URL
    try:
        update = await request.json()
    except Exception:
        return JSONResponse({"ok": True})

    # ---- Message Handling ----
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        user_id = msg["from"]["id"]
        text = (msg.get("text") or "").strip()

        # Admin State Check
        if user_id == ADMIN_ID and user_id in admin_state:
            state = admin_state[user_id]

            if state["step"] == "url":
                new_url = text.rstrip("/")
                if not new_url.startswith("http"):
                    send_message(chat_id, "❌ ভুল URL! অবশ্যই `https://` দিয়ে শুরু হতে হবে।\nআবার সঠিক Render URL দিন:")
                    return JSONResponse({"ok": True})
                admin_state[user_id] = {"step": "token", "url": new_url}
                send_message(chat_id, "🔑 এখন আপনার <b>Bot Token</b> পাঠান:")
                return JSONResponse({"ok": True})

            elif state["step"] == "token":
                new_token = text.strip()
                new_base = state["url"]
                admin_state.pop(user_id, None)

                # টেস্ট ওয়েবহুক সেটআপ
                webhook_url = f"{new_base}/webhook"
                test_resp = requests.get(
                    f"https://api.telegram.org/bot{new_token}/setWebhook",
                    params={"url": webhook_url},
                    timeout=15
                ).json()

                if test_resp.get("ok"):
                    # সফল হলে বটের গ্লোবাল কনফিগ আপডেট
                    BOT_TOKEN = new_token
                    BASE_URL = new_base
                    send_message(
                        chat_id,
                        f"✅ <b>ওয়েবহুক সফলভাবে সেটআপ হয়েছে!</b>\n\n"
                        f"🔗 URL: <code>{webhook_url}</code>\n"
                        f"🤖 নতুন টোকেন অ্যাক্টিভ হয়েছে।\n\nএখন বটে /start দিয়ে টেস্ট করুন।"
                    )
                else:
                    err = test_resp.get("description", "Unknown error")
                    send_message(
                        chat_id,
                        f"❌ <b>ওয়েবহুক সেটআপ ব্যর্থ!</b>\nকারণ: <code>{err}</code>\n\nআবার /admin দিয়ে চেষ্টা করুন।"
                    )
                return JSONResponse({"ok": True})

        # Normal Commands
        if text.startswith("/start"):
            u = get_user(user_id)
            welcome = (
                f"👋 <b>স্বাগতম Watch Ad & Earn বটে!</b>\n\n"
                f"💰 আপনার বর্তমান ব্যালেন্স: <b>৳{u['balance']:.2f}</b>\n"
                f"📺 মোট দেখা এড: <b>{u['ads']}</b>\n\n"
                f"নিচের বাটনে ক্লিক করে এড দেখে টাকা ইনকাম করুন 👇"
            )
            send_message(chat_id, welcome, main_menu_keyboard(user_id))

        elif text.startswith("/admin"):
            if user_id != ADMIN_ID:
                send_message(chat_id, "⛔ আপনি এই কমান্ড ব্যবহার করার অনুমতি নেই।")
                return JSONResponse({"ok": True})

            admin_state[user_id] = {"step": "url"}
            send_message(
                chat_id,
                "⚙️ <b>Admin Webhook Setup</b>\n\n"
                "ধাপ ১: আপনার নতুন <b>Render URL</b> দিন (যেমন: <code>https://my-bot.onrender.com</code>):"
            )

        elif text.startswith("/balance"):
            u = get_user(user_id)
            send_message(chat_id, f"💰 আপনার বর্তমান ব্যালেন্স: <b>৳{u['balance']:.2f}</b>")

        else:
            send_message(chat_id, "বাটনগুলো ব্যবহার করুন 👇", main_menu_keyboard(user_id))

    # ---- Callback Query Handling ----
    elif "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb["id"]
        user_id = cb["from"]["id"]
        chat_id = cb["message"]["chat"]["id"]
        msg_id = cb["message"]["message_id"]
        data = cb.get("data", "")

        if data == "watch_ad":
            u = get_user(user_id)
            now = time.time()
            if now - u["last_ad"] < AD_COOLDOWN:
                wait = int(AD_COOLDOWN - (now - u["last_ad"]))
                answer_callback(cb_id, f"⏳ অপেক্ষা করুন {wait} সেকেন্ড")
                return JSONResponse({"ok": True})

            answer_callback(cb_id, "এড লোড হচ্ছে...")
            edit_message(chat_id, msg_id, "⏳ <b>এড লোড হচ্ছে... অনুগ্রহ করে অপেক্ষা করুন...</b>")

            # ১ সেকেন্ড পর শর্টলিংক তৈরি করে বাটন পাঠাবে
            u["pending"] = now
            verify_url = f"{BASE_URL}/verify/{user_id}"
            short_link = shorten_url(verify_url)

            if not short_link:
                edit_message(
                    chat_id, msg_id,
                    "❌ দুঃখিত, এড লিংক তৈরি করা যায়নি। কিছুক্ষণ পর আবার চেষ্টা করুন।",
                    main_menu_keyboard(user_id)
                )
            else:
                kb = {
                    "inline_keyboard": [
                        [{"text": "🚀 এড কমপ্লিট করতে ক্লিক করুন", "url": short_link}],
                        [{"text": "🔙 মেনুতে ফিরুন", "callback_data": "back_menu"}]
                    ]
                }
                edit_message(
                    chat_id, msg_id,
                    f"✅ <b>এড লোড সম্পন্ন!</b>\n\n"
                    f"নিচের বাটনে ক্লিক করে এড সম্পন্ন করুন।\n"
                    f"এড শেষ হলে আপনাকে অটোমেটিক <b>৳{REWARD_AMOUNT:.2f}</b> যোগ করা হবে।",
                    kb
                )

        elif data == "check_balance":
            u = get_user(user_id)
            answer_callback(cb_id, f"ব্যালেন্স: ৳{u['balance']:.2f}")
            edit_message(
                chat_id, msg_id,
                f"💰 <b>আপনার ব্যালেন্স</b>\n\n"
                f"বর্তমান ব্যালেন্স: <b>৳{u['balance']:.2f}</b>\n"
                f"মোট এড: <b>{u['ads']}</b>",
                {"inline_keyboard": [[{"text": "🔙 মেনু", "callback_data": "back_menu"}]]}
            )

        elif data == "profile":
            u = get_user(user_id)
            answer_callback(cb_id, "প্রোফাইল")
            edit_message(
                chat_id, msg_id,
                f"👤 <b>প্রোফাইল</b>\n\n"
                f"🆔 আইডি: <code>{user_id}</code>\n"
                f"💰 ব্যালেন্স: <b>৳{u['balance']:.2f}</b>\n"
                f"📺 মোট এড: <b>{u['ads']}</b>",
                {"inline_keyboard": [[{"text": "🔙 মেনু", "callback_data": "back_menu"}]]}
            )

        elif data == "admin_panel":
            if user_id != ADMIN_ID:
                answer_callback(cb_id, "⛔ অনুমতি নেই")
            else:
                answer_callback(cb_id, "Admin Panel")
                masked_token = BOT_TOKEN[:10] + "..." + BOT_TOKEN[-6:]
                edit_message(
                    chat_id, msg_id,
                    f"⚙️ <b>Admin Panel</b>\n\n"
                    f"🔗 বর্তমান URL: <code>{BASE_URL}</code>\n"
                    f"🔑 টোকেন: <code>{masked_token}</code>\n\n"
                    f"URL ও টোকেন পরিবর্তন করতে <code>/admin</code> কমান্ড দিন।"
                )

        elif data == "back_menu":
            answer_callback(cb_id, "")
            u = get_user(user_id)
            edit_message(
                chat_id, msg_id,
                f"👋 <b>মূল মেনু</b>\n\n💰 ব্যালেন্স: <b>৳{u['balance']:.2f}</b>\n📺 মোট এড: <b>{u['ads']}</b>",
                main_menu_keyboard(user_id)
            )

    return JSONResponse({"ok": True})


# ================= VERIFICATION LANDING PAGE =================
@app.get("/verify/{user_id}", response_class=HTMLResponse)
async def verify_ad(user_id: int):
    u = get_user(user_id)
    now = time.time()
    rewarded = False
    new_balance = u["balance"]

    # চেক করুন ইউজার সত্যিই এড শুরু করেছিল কিনা এবং কুলডাউন পাশ করেছে কিনা
    if u["pending"] > 0 and (now - u["last_ad"] >= AD_COOLDOWN):
        u["balance"] += REWARD_AMOUNT
        u["ads"] += 1
        u["last_ad"] = now
        u["pending"] = 0
        rewarded = True
        new_balance = u["balance"]

        # বট নোটিফিকেশন পাঠান
        send_message(
            user_id,
            f"🎉 <b>অভিনন্দন! আপনার এড কমপ্লিট হয়েছে!</b>\n\n"
            f"💰 আপনার একাউন্টে <b>৳{REWARD_AMOUNT:.2f}</b> অ্যাড করা হয়েছে।\n"
            f"🏦 বর্তমান ব্যালেন্স: <b>৳{new_balance:.2f}</b>\n\n"
            f"আরও টাকা ইনকাম করতে নিচের বাটনে ক্লিক করুন 👇",
            {"inline_keyboard": [[{"text": "📺 আবার এড দেখুন", "callback_data": "watch_ad"}]]}
        )

    status_text = (
        f"🎉 এড সফলভাবে সম্পন্ন হয়েছে!<br>আপনার একাউন্টে <b>৳{REWARD_AMOUNT:.2f}</b> যোগ করা হয়েছে।"
        if rewarded else
        "✅ এড ভেরিফিকেশন সম্পন্ন হয়েছে!<br>আপনি ইতিমধ্যে এই এডের রিওয়ার্ড পেয়েছেন অথবা এটি মেয়াদোত্তীর্ণ।"
    )

    html_content = f"""
    <!DOCTYPE html>
    <html lang="bn">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Ad Completed - Watch & Earn</title>
        <style>
            * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, sans-serif; }}
            body {{
                min-height: 100vh;
                display: flex;
                align-items: center;
                justify-content: center;
                background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0f172a 100%);
                color: #fff;
                padding: 20px;
            }}
            .card {{
                background: rgba(30, 41, 59, 0.9);
                border: 1px solid rgba(56, 189, 248, 0.35);
                border-radius: 24px;
                padding: 36px 28px;
                max-width: 420px;
                width: 100%;
                text-align: center;
                box-shadow: 0 20px 50px rgba(0, 0, 0, 0.5);
                animation: popIn 0.5s ease-out;
            }}
            @keyframes popIn {{
                0% {{ transform: scale(0.85); opacity: 0; }}
                100% {{ transform: scale(1); opacity: 1; }}
            }}
            .check-circle {{
                width: 84px;
                height: 84px;
                margin: 0 auto 20px;
                border-radius: 50%;
                background: linear-gradient(135deg, #10b981, #059669);
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 44px;
                box-shadow: 0 0 25px rgba(16, 185, 129, 0.6);
                animation: pulse 1.5s infinite;
            }}
            @keyframes pulse {{
                0%, 100% {{ box-shadow: 0 0 20px rgba(16, 185, 129, 0.5); }}
                50% {{ box-shadow: 0 0 40px rgba(16, 185, 129, 0.9); }}
            }}
            h1 {{ font-size: 22px; margin-bottom: 10px; color: #34d399; }}
            p {{ font-size: 15px; color: #cbd5e1; line-height: 1.6; margin-bottom: 18px; }}
            .reward {{
                font-size: 28px;
                font-weight: 800;
                color: #fbbf24;
                margin: 14px 0;
            }}
            .timer {{
                margin-top: 18px;
                font-size: 14px;
                color: #94a3b8;
                background: rgba(15, 23, 42, 0.7);
                padding: 10px 16px;
                border-radius: 12px;
                display: inline-block;
            }}
            .progress {{
                width: 100%;
                height: 8px;
                background: #334155;
                border-radius: 99px;
                overflow: hidden;
                margin-top: 14px;
            }}
            .progress-bar {{
                height: 100%;
                width: 100%;
                background: linear-gradient(90deg, #38bdf8, #10b981);
                animation: shrink 3s linear forwards;
            }}
            @keyframes shrink {{
                from {{ width: 100%; }}
                to {{ width: 0%; }}
            }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="check-circle">✓</div>
            <h1>এড কমপ্লিট হয়েছে!</h1>
            <p>{status_text}</p>
            <div class="reward">৳{new_balance:.2f}</div>
            <div class="timer" id="status">বটে ফিরে যাওয়া হচ্ছে... <span id="sec">3</span> সেকেন্ড</div>
            <div class="progress"><div class="progress-bar"></div></div>
        </div>
        <script>
            let count = 3;
            const secEl = document.getElementById('sec');
            const interval = setInterval(() => {{
                count--;
                if (secEl) secEl.textContent = count;
                if (count <= 0) {{
                    clearInterval(interval);
                    document.getElementById('status').innerHTML = "✅ টেলিগ্রাম বটে ফিরে যান এবং চেক করুন!";
                }}
            }}, 1000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


# ================= ROOT & STARTUP =================
@app.get("/")
async def root():
    return {"status": "Watch & Earn Bot is running", "webhook": f"{BASE_URL}/webhook"}

@app.on_event("startup")
def startup_event():
    # Render এ ওঠার সময় অটোমেটিক ওয়েবহুক সেট করার চেষ্টা করবে
    if BASE_URL and BOT_TOKEN:
        webhook_url = f"{BASE_URL}/webhook"
        try:
            r = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
                params={"url": webhook_url},
                timeout=10
            ).json()
            print("Startup Webhook Setup:", r)
        except Exception as e:
            print("Startup webhook error:", e)


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run("bot:app", host="0.0.0.0", port=port)