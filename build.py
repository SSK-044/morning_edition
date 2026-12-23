import datetime
import json
import os
import time
import feedparser
import requests

# === НАЛАШТУВАННЯ ЛОКАЦІЇ (коли поїдеш в Україну — поміняй тут) ===
CITY_NAME = "Тарту, Естонія"
LAT, LON = 58.3780, 26.7290
TIMEZONE = "Europe/Tallinn"

SITE_URL = os.environ.get("SITE_URL", "https://твій-нік.github.io/morning-edition/")
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TG_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

JUNK_KEYWORDS = [
    "sponsored", "deal", "discount", "where to watch", "how to watch",
    "quiz", "podcast", "newsletter", "box office preview", "daily deals",
    "ratings report", "tv ratings", "sweepstakes", "giveaway",
]

WATCHLIST = [
    "Hannah Waddingham", "F1", "Ted Lasso", "documentary", "Козолуп", "Kozolup", "museum", "Tartu",
]

FEEDS = {
    "world": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("The Guardian", "https://www.theguardian.com/world/rss"),
        ("Reuters", "https://news.google.com/rss/search?q=site:reuters.com+world&hl=en&gl=US&ceid=US:en"),
    ],
    "ukraine": [
        ("Укр. медіа", "https://news.google.com/rss/search?q=Україна+новини&hl=uk&gl=UA&ceid=UA:uk"),
    ],
    "culture": [
        ("УП.Культура", "https://news.google.com/rss/search?q=site:life.pravda.com.ua+culture&hl=uk&gl=UA&ceid=UA:uk"),
        ("Локальна історія", "https://news.google.com/rss/search?q=site:localhistory.org.ua&hl=uk&gl=UA&ceid=UA:uk"),
    ],
    "cinema_photo": [
        ("Deadline", "https://deadline.com/feed/"),
        ("IndieWire", "https://www.indiewire.com/feed/"),
        ("MUBI Notebook", "https://mubi.com/notebook/posts.rss"),
        ("Кіно і фото", "https://news.google.com/rss/search?q=film+festival+OR+photography+contest&hl=en&gl=US&ceid=US:en"),
    ],
    "estonia": [
        ("ERR News", "https://news.err.ee/rss"),
        ("ERR Uudised", "https://www.err.ee/rss"),
    ],
    "tech": [
        ("PetaPixel", "https://petapixel.com/feed/"),
        ("DPReview", "https://www.dpreview.com/feeds/news.xml"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Ars Technica", "https://feeds.feedburner.com/arstechnica/index"),
    ],
    "longread": [
        ("Aeon", "https://aeon.co/feed.rss"),
        ("Longreads", "https://longreads.com/feed/"),
        ("Public Domain Review", "https://publicdomainreview.org/rss.xml"),
        ("Psyche", "https://psyche.co/feed.atom"),
        ("New Yorker", "https://newyorker.com/feed/"),
    ],
    "watchlist": [
        ("Радар (EN)", "https://news.google.com/rss/search?q=%22Hannah+Waddingham%22+OR+%22Museum%22+OR+%22Kozolup%22+OR+%22F1%22+OR+%22documentary%22+OR+%22festival%22+OR+%22Ted+Lasso%22+OR+%22Tartu%22&hl=en&gl=US&ceid=US:en"),
        ("Радар (UA)", "https://news.google.com/rss/search?q=%22музей%22+OR+%22Козолуп%22+OR+%22Хранителі+музеїв%22+OR+%22Хмельницький%22+OR+%22Київ%22&hl=uk&gl=UA&ceid=UA:uk"),
    ],
}


def is_clean(entry, max_age_hours=36):
    title_low = entry.get("title", "").lower()
    if any(word in title_low for word in JUNK_KEYWORDS):
        return False
    published = entry.get("published_parsed")
    if published:
        age_hours = (time.time() - time.mktime(published)) / 3600
        if age_hours > max_age_hours:
            return False
    return True


def fetch_weather():
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={LAT}&longitude={LON}"
        f"&current=temperature_2m,apparent_temperature,wind_speed_10m"
        f"&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
        f"&timezone={TIMEZONE}&forecast_days=1"
    )
    data = requests.get(url, timeout=15).json()
    d = data["daily"]
    c = data["current"]
    return {
        "city": CITY_NAME,
        "temp_now": round(c["temperature_2m"]),
        "temp_min": round(d["temperature_2m_min"][0]),
        "temp_max": round(d["temperature_2m_max"][0]),
        "precip": d["precipitation_probability_max"][0],
        "sunrise": d["sunrise"][0].split("T")[1],
        "sunset": d["sunset"][0].split("T")[1],
    }


def fetch_nbu_rates():
    url = "https://bank.gov.ua/NBU_Exchange/exchange?json"
    items = requests.get(url, timeout=15).json()
    rates = {}
    for row in items:
        if row.get("CurrencyCodeL") in ("EUR", "USD"):
            rates[row["CurrencyCodeL"]] = round(float(row["Amount"]), 2)
    return rates


def fetch_feeds(limit_per_feed=20):
    collected = {}
    for section, sources in FEEDS.items():
        items = []
        for source_name, url in sources:
            parsed = feedparser.parse(url)
            count = 0
            for entry in parsed.entries:
                if not is_clean(entry):
                    continue
                items.append({
                    "source": source_name,
                    "title": entry.get("title", ""),
                    "link": entry.get("link", ""),
                    "summary": entry.get("summary", "")[:300],
                })
                count += 1
                if count >= limit_per_feed:
                    break
        collected[section] = items
    return collected


def edit_with_gemini(news_data):
    prompt = f"""
    Сьогоднішня дата: {datetime.datetime.now().strftime('%d.%m.%Y')}.
Ти суворий випусковий редактор ранкової газети в стилі The New Yorker українською мовою.
Твоя головна задача — відсіяти шлак і залишити лише справді важливе.
КРИТИЧНО: використовуй ТІЛЬКИ реальні `link` із вхідних даних. НЕ вигадуй URL.
КРИТИЧНО ПРО МОВУ: УСІ заголовки (`title`) та короткі перекази (`summary`) з англомовних і естонськомовних джерел (особливо ERR Uudised / ERR News) ОБОВ'ЯЗКОВО перекладай на живу українську мову. 
У фінальному JSON не повинно залишитися жодного заголовка чи опису естонською або англійською (крім власних назв брендів і фільмів).
ПРАВИЛО ЯКОСТІ: краще 1-2 справді важливі новини, ніж 4 посередні. Якщо за темою сьогодні нічого значного немає — повертай порожній список [].

Оціни кожну новину подумки від 1 до 10 і бери ТІЛЬКИ ті, що мають 7+ балів:
- ІГНОРУЙ (шлак): плітки про зірок, чутки без підтвердження, дрібні тизери/постери, "10 фактів про", рейтинги переглядів за вихідні, прохідні прес-релізи, рекламу та дублікати (об'єднуй в 1 пункт із найкращим посиланням).
- БЕРИ (важливо):
  * world (до 5): геополітика, великі рішення урядів, економічні й безпекові зсуви.
  * ukraine (до 5): головні події українського контексту.
  * culture (до 5): знакові виставки, музейні проєкти, важливі знахідки, культурні відкриття/втрати.
  * cinema_photo (3-4): головні новини кіно- і телеіндустрії — підтверджені нові фільми та серіали, угоди студій, стрімінги, кастинги, страйки/правила індустрії, перемоги й прем'єри фестивалів із Deadline/IndieWire, критика та великі фотоконкурси.
  * estonia (до 3): важливі події в Естонії/Тарту, оборона, інфраструктура та БУДЬ-ЯКІ сигнали по лінії Естонія–Росія / НАТО.
  * tech (2-3): нові камери, об'єктиви, кіно- та фототехнології, софт для монтажу й обробки, а також цікаві технологічні новинки без реклами й дрібних гаджет-розпродажів.
  * longread (1): одне глибоке есе чи стаття "на подумати" (до 15 хв читання) з несподіваної теми.
  * holidays (2-3): які сьогодні свята, пам'ятні або міжнародні дні (українські, естонські чи цікаві світові), коротко по 1 реченню.
  * on_this_day (2-3): що цікавого сталося в цей день в історії (культура, кіно, мистецтво, наука або важливі світові події), із роком на початку, по 1 реченню.

 ПРАВИЛО НАПОВНЕННЯ:
1. Спочатку збери ПОВНОЦІННИЙ штатний випуск для КОЖНОЇ рубрики незалежно від ключових слів (world: 5, ukraine: 5, culture: 5, cinema_photo: 3-4, estonia: 3, longread: 1). Ігноруй очевидний шлак, рекламу, плітки й дублі, але не залишай рубрики порожніми, якщо є нормальні актуальні новини.
2. Ключові слова (WATCHLIST) — це ДОДАТКОВИЙ бонус, а НЕ фільтр. Якщо в будь-якій стрічці (включно з watchlist) трапляється згадка з цього списку — просто ДОДАЙ її понад базову кількість у відповідну рубрику (або в найбільш підходящу за темою).
Список WATCHLIST: {", ".join(WATCHLIST)}

Поверни ЛИШЕ валідний JSON такої структури:
{{
  "lead_title": "Головний стриманий заголовок дня (1 речення)",
  "lead_summary": "Коротке резюме дня (2-3 речення)",
  "world": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "ukraine": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "culture": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "cinema_photo": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "estonia": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "tech": [{{"title": "...", "summary": "1-2 речення", "source": "...", "link": "..."}}],
  "holidays": ["Коротко про свято 1", "Коротко про свято 2"],
  "on_this_day": ["1925 — коротка подія", "1972 — коротка подія"],
  "longread": {{"title": "...", "why_read": "Чому варто прочитати (до 15 хв)", "source": "...", "link": "..."}}
}}

Вхідні дані:
{json.dumps(news_data, ensure_ascii=False)}
"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    models = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]

    last_error = None
    for model in models:
        api_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        for attempt in range(2):
            resp = requests.post(api_url, json=payload, timeout=60)
            if resp.status_code in (429, 500, 503):
                last_error = resp
                time.sleep(8 * (attempt + 1))
                continue
            resp.raise_for_status()
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`").removeprefix("json").strip()
            try:
                return json.loads(raw_text)
            except json.JSONDecodeError as err:
                last_error = err
                time.sleep(3)
                continue

    if hasattr(last_error, "raise_for_status"):
        last_error.raise_for_status()
    raise last_error


def render_items(items):
    if not items:
        return '<p class="ny-empty">Сьогодні без значних подій у цій рубриці.</p>'
    blocks = []
    for it in items:
        blocks.append(
            f'<article class="ny-item">'
            f'<h3><a href="{it["link"]}" target="_blank" rel="noopener">{it["title"]}</a></h3>'
            f'<p>{it["summary"]}</p>'
            f'<span class="ny-source">{it["source"]}</span>'
            f'</article>'
        )
    return "\n".join(blocks)


def send_telegram(weather, rates, lead_title):
    if not (TG_BOT_TOKEN and TG_CHAT_ID):
        return
    tasks_text = ""
    if os.path.exists("tasks.txt"):
        with open("tasks.txt", "r", encoding="utf-8") as f:
            tasks_text = f.read().strip()

    msg = (
        f"☕ <b>Ранковий випуск готовий</b>\n"
        f"{lead_title}\n\n"
        f"🌤 {weather['city']}: {weather['temp_min']}…{weather['temp_max']}°C | "
        f"Схід {weather['sunrise']} · Захід {weather['sunset']}\n"
        f"💱 EUR {rates.get('EUR', '—')} · USD {rates.get('USD', '—')} грн\n\n"
        f"📰 <a href=\"{SITE_URL}\">Відкрити газету</a>"
    )
    if tasks_text:
        msg += f"\n\n📌 <b>Справи на сьогодні:</b>\n{tasks_text}"

    requests.post(
        f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
        json={"chat_id": TG_CHAT_ID, "text": msg, "parse_mode": "HTML"},
        timeout=15,
    )


def main():
    weather = fetch_weather()
    rates = fetch_nbu_rates()
    raw_news = fetch_feeds()
    edition = edit_with_gemini(raw_news)
    today_str = datetime.date.today().strftime("%d.%m.%Y")

    with open("template.html", "r", encoding="utf-8") as f:
        html = f.read()

    longread = edition.get("longread") or {}
    longread_items = [
        {
            "title": longread["title"],
            "summary": longread.get("why_read", ""),
            "source": longread.get("source", ""),
            "link": longread["link"],
        }
    ] if longread.get("title") and longread.get("link") else []

    replacements = {
        "{{DATE}}": today_str,
        "{{CITY}}": weather["city"],
        "{{WEATHER_LINE}}": f"{weather['temp_now']}°C (від {weather['temp_min']}° до {weather['temp_max']}°C), опади {weather['precip']}%",
        "{{SUNRISE}}": weather["sunrise"],
        "{{SUNSET}}": weather["sunset"],
        "{{EUR}}": str(rates.get("EUR", "—")),
        "{{USD}}": str(rates.get("USD", "—")),
        "{{LEAD_TITLE}}": edition.get("lead_title", ""),
        "{{LEAD_SUMMARY}}": edition.get("lead_summary", ""),
        "{{WORLD_HTML}}": render_items(edition.get("world", [])),
        "{{UKRAINE_HTML}}": render_items(edition.get("ukraine", [])),
        "{{CULTURE_HTML}}": render_items(edition.get("culture", [])),
        "{{CINEMA_PHOTO_HTML}}": render_items(edition.get("cinema_photo", [])),
        "{{ESTONIA_HTML}}": render_items(edition.get("estonia", [])),
        "{{TECH_HTML}}": render_items(edition.get("tech", [])),
        "{{HOLIDAYS_HTML}}": "<ul>" + "".join(f"<li>{h}</li>" for h in edition.get("holidays", [])) + "</ul>",
        "{{ON_THIS_DAY_HTML}}": "<ul>" + "".join(f"<li>{e}</li>" for e in edition.get("on_this_day", [])) + "</ul>",
        "{{LONGREAD_HTML}}": render_items(longread_items),
    }
    for key, val in replacements.items():
        html = html.replace(key, val)

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

    send_telegram(weather, rates, edition.get("lead_title", ""))


if __name__ == "__main__":
    main()
