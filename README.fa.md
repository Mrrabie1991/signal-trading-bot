<div dir="rtl">

# ربات معامله‌گر سیگنال‌محور (Signal Trading Bot)

> 🇬🇧 English version: [README.md](README.md)

این پروژه یک ربات معامله‌گر کریپتو در سطح تولید (production) است که **سیگنال‌های نمودار** را به **سفارش‌های دارای مدیریت ریسک** تبدیل می‌کند.

سیگنال‌ها می‌توانند از دو منبع بیایند:

- **هشدارهای TradingView** از طریق وب‌هوک
- **استراتژی‌های اندیکاتوری داخلی** مثل Supertrend، تقاطع EMA، RSI و MACD

هر سیگنال از یک مدیر ریسک مشترک عبور می‌کند و سپس یا روی **بیش از ۱۰۰ صرافی از طریق کتابخانه ccxt** اجرا می‌شود، یا در حالت امن **معامله کاغذی (Paper Trading)** شبیه‌سازی می‌شود. برای هر معامله **پیام تلگرام** دریافت می‌کنید و **بک‌تستر** دقیقاً از همان موتوری استفاده می‌کند که در معامله واقعی اجرا می‌شود.

![نمودار بک‌تست](docs/images/backtest_supertrend.png)

---

## امکانات

| بخش | توضیح |
|---|---|
| **منابع سیگنال** | وب‌هوک TradingView، استراتژی‌های داخلی، یا هر دو هم‌زمان |
| **استراتژی‌ها** | Supertrend، تقاطع EMA، بازگشت به میانگین با RSI، MACD با فیلتر روند EMA-200. افزودن استراتژی جدید در حدود ۲۰ خط کد |
| **مدیریت ریسک** | حجم‌دهی بر اساس درصد ریسک ثابت (مثلاً ۱٪ در هر معامله)، حد ضرر بر پایه ATR، حد سود بر اساس نسبت سود به ضرر، سقف اندازه پوزیشن، سقف تعداد پوزیشن باز، **قطع خودکار معاملات پس از ضرر روزانه** |
| **اجرا** | پیش‌فرض: معامله کاغذی · معامله واقعی در Binance، Bybit، OKX، KuCoin و… · پشتیبانی از Testnet · بررسی دقت مقدار و حداقل ارزش سفارش · بستن امن پوزیشن با `reduceOnly` در فیوچرز |
| **بک‌تست** | رویدادمحور، با کارمزد و لغزش قیمت، فرض بدبینانه برای حد ضرر، گزارش بازده، بیشترین افت سرمایه، شارپ، نرخ برد، Profit Factor، نمودار PNG و فایل CSV معاملات |
| **اعلان‌ها** | پیام تلگرام هنگام شروع، ورود، خروج و رد شدن سیگنال |
| **پایداری** | موتور Thread-safe، ذخیره وضعیت روی دیسک (پوزیشن‌ها بعد از ری‌استارت حفظ می‌شوند)، خاموشی امن |
| **امنیت** | بررسی رمز وب‌هوک با مقایسه زمان‌ثابت، لیست مجاز نمادها، اعتبارسنجی سخت‌گیرانه ورودی، نگهداری کلیدها فقط در `.env`، اجرای داکر با کاربر غیر root |
| **کیفیت کد** | ۶۳ تست خودکار (پوشش ۸۷٪)، تست عدم «نگاه به آینده» برای هر استراتژی، Lint با ruff، CI روی GitHub Actions |

## معماری

</div>

```mermaid
flowchart LR
    TV[TradingView alert] -->|HTTP POST JSON| WH[Webhook server]
    EX[(Exchange candles)] --> SR[Strategy runner]
    WH --> EN{{Trading engine}}
    SR --> EN
    EN --> RM[Risk manager]
    EN --> BR[Broker: paper / ccxt]
    EN --> TG[Telegram]
    BT[Backtester] --> EN
```

<div dir="rtl">

نکته کلیدی طراحی: **همه منابع سیگنال از یک تابع واحد (`TradingEngine.handle_signal`) استفاده می‌کنند.** بک‌تستر منطق ساده‌شده جداگانه ندارد و کندل‌های تاریخی را از همان موتور واقعی عبور می‌دهد؛ پس چیزی که تست می‌کنید همان چیزی است که اجرا می‌شود.

## نصب و اجرای سریع

پیش‌نیاز: پایتون ۳٫۱۰ یا بالاتر

</div>

```bash
git clone https://github.com/Mrrabie1991/signal-trading-bot.git
cd signal-trading-bot
python -m venv .venv && source .venv/bin/activate     # در ویندوز: .venv\Scripts\activate
pip install -e ".[dev]"

pytest                                                 # اجرای تست‌ها

# بک‌تست آفلاین روی داده نمونه
signalbot backtest --data examples/data/synthetic_btc_1h.csv \
    --strategy supertrend --plot reports/backtest.png --trades reports/trades.csv

# بک‌تست روی داده واقعی صرافی (نیاز به اینترنت)
signalbot backtest --fetch --symbol ETH/USDT --timeframe 4h --since 2024-01-01 \
    --strategy ema_cross -p fast=9 -p slow=21
```

<div dir="rtl">

### اجرای ربات در حالت کاغذی

۱. فایل تنظیمات و فایل محرمانه را کپی کنید:

</div>

```bash
cp config/config.example.yaml config/config.yaml
cp .env.example .env
```

<div dir="rtl">

۲. در فایل `.env` رمز وب‌هوک، توکن تلگرام و (در صورت نیاز) کلیدهای API صرافی را وارد کنید.

۳. یکی از حالت‌های زیر را اجرا کنید:

</div>

```bash
signalbot run   --config config/config.yaml                  # فقط استراتژی اندیکاتوری
signalbot serve --config config/config.yaml                  # فقط سرور وب‌هوک TradingView
signalbot serve --config config/config.yaml --with-strategy  # هر دو با هم
```

<div dir="rtl">

### اجرا با داکر

</div>

```bash
docker compose up -d --build
docker compose logs -f
```

<div dir="rtl">

## دستورات خط فرمان

| دستور | کاربرد |
|---|---|
| `signalbot backtest` | بک‌تست روی فایل CSV، داده صرافی یا داده مصنوعی |
| `signalbot run` | اجرای حلقه استراتژی و معامله خودکار |
| `signalbot serve` | راه‌اندازی سرور وب‌هوک |
| `signalbot strategies` | نمایش استراتژی‌ها و پارامترهای پیش‌فرض |
| `signalbot gen-data` | ساخت داده مصنوعی برای دمو |

## اتصال به TradingView

۱. اسکریپت [`supertrend_alerts.pine`](examples/tradingview/supertrend_alerts.pine) را به نمودار اضافه کنید (یا از استراتژی خودتان استفاده کنید).

۲. یک Alert بسازید، گزینه **Webhook URL** را فعال کنید و آدرس `https://<سرور-شما>/webhook` را وارد کنید.

۳. متن پیام هشدار را به این شکل بنویسید:

</div>

```json
{
  "passphrase": "change-me-to-a-long-random-string",
  "symbol": "{{ticker}}",
  "action": "{{strategy.order.action}}",
  "price": {{close}}
}
```

<div dir="rtl">

| فیلد | اجباری | توضیح |
|---|---|---|
| `passphrase` | بله | باید با `WEBHOOK_PASSPHRASE` یکی باشد |
| `symbol` | بله | قالب‌های `BTCUSDT`، `BINANCE:BTCUSDT`، `BTCUSDT.P` و `BTC/USDT` پشتیبانی می‌شوند |
| `action` | بله | `buy`/`long` برای خرید، `sell`/`short` برای فروش، `close`/`exit` برای بستن |
| `stop_loss` و `take_profit` | خیر | جایگزین حد ضرر و حد سود پیش‌فرض |

برای تست بدون TradingView: `./examples/send_test_signal.sh buy BTCUSDT`

مسیرهای دیگر: `GET /health` برای مانیتورینگ و `GET /status` برای دیدن موجودی، پوزیشن‌ها و سود و زیان (نیاز به هدر `X-Passphrase`).

## مدیریت ریسک چطور کار می‌کند؟

</div>

```
stop_loss   = entry − ATR × stop_loss_atr_mult
risk_amount = equity × risk_per_trade_pct / 100
quantity    = risk_amount / |entry − stop_loss|
take_profit = entry + |entry − stop_loss| × take_profit_rr
```

<div dir="rtl">

یعنی اگر `risk_per_trade_pct` برابر ۱ باشد، هر معامله‌ای که به حد ضرر بخورد تقریباً **فقط ۱٪ از سرمایه** را از بین می‌برد؛ مهم نیست بازار چقدر پرنوسان باشد. هرچه حد ضرر دورتر باشد، حجم معامله کمتر می‌شود.

همچنین ربات در این حالت‌ها سیگنال ورود را رد می‌کند:

- تعداد پوزیشن‌های باز به `max_open_positions` رسیده باشد
- ضرر امروز حساب به `daily_loss_limit_pct` رسیده باشد (روز بعد خودکار ریست می‌شود)
- سیگنال فروش استقراضی (Short) باشد ولی `allow_short` خاموش باشد

سیگنال هم‌جهت با پوزیشن باز نادیده گرفته می‌شود (برای جلوگیری از افزایش ناخواسته حجم) و سیگنال مخالف، پوزیشن را می‌بندد یا معکوس می‌کند.

## تنظیم اعلان تلگرام

۱. در تلگرام به [@BotFather](https://t.me/BotFather) پیام دهید، دستور `/newbot` را بزنید و توکن را کپی کنید.

۲. یک پیام به ربات خود بفرستید، سپس آدرس `https://api.telegram.org/bot<TOKEN>/getUpdates` را باز کنید و مقدار `chat.id` را بردارید.

۳. هر دو مقدار را در `.env` بگذارید و در تنظیمات `telegram.enabled: true` را فعال کنید.

## نتایج بک‌تست

داده موجود در پروژه **مصنوعی** است (۳۰۰۰ کندل یک‌ساعته با دوره‌های روند متفاوت) تا همه‌چیز بدون اینترنت و قابل تکرار اجرا شود. این اعداد فقط برای نمایش ابزار هستند و **وعده سود نیستند**. قبل از هر نتیجه‌گیری، بک‌تست را روی داده واقعی (`--fetch`) اجرا کنید.

| استراتژی | بازده | بیشترین افت | شارپ | تعداد معامله | نرخ برد |
|---|---:|---:|---:|---:|---:|
| `supertrend` | ‎+2.55%‎ | ‎−9.39%‎ | 0.77 | 33 | 39.4% |
| `rsi_reversion` | ‎+1.10%‎ | ‎−7.22%‎ | 0.37 | 36 | 36.1% |
| `macd_trend` | ‎−2.65%‎ | ‎−6.64%‎ | −0.90 | 55 | 30.9% |
| `ema_cross` | ‎−3.37%‎ | ‎−12.64%‎ | −0.93 | 47 | 29.8% |

برای مقایسه، استراتژی «خرید و نگهداری» روی همین داده ‎+2.48%‎ بازده داشت ولی بیش از ۵۰٪ افت سرمایه را تجربه کرد. نکته مهم این جدول: مدیریت ریسک، افت سرمایه را در حدود ۱۰٪ نگه داشته است.

## افزودن استراتژی جدید

یک کلاس در `src/signalbot/strategies/builtin.py` بسازید که متد `generate` آن برای هر کندل یکی از مقادیر `1` (خرید)، `-1` (فروش) یا `0` (بدون اقدام) را برگرداند، سپس آن را در `STRATEGIES` ثبت کنید. نمونه کامل در [README انگلیسی](README.md#adding-a-strategy) آمده است.

## ساختار پروژه

| مسیر | کاربرد |
|---|---|
| `src/signalbot/engine.py` | قلب ربات: سیگنال ← ریسک ← سفارش ← ثبت معامله |
| `src/signalbot/risk.py` | محاسبه حجم، حد ضرر، حد سود و قطع اضطراری |
| `src/signalbot/indicators.py` | اندیکاتورها با فرمول‌های TradingView |
| `src/signalbot/strategies/` | استراتژی‌ها |
| `src/signalbot/brokers/` | بروکر کاغذی و بروکر واقعی ccxt |
| `src/signalbot/webhook.py` | سرور دریافت هشدار TradingView |
| `src/signalbot/backtest.py` | بک‌تستر، معیارها و نمودار |
| `src/signalbot/notifiers/` | تلگرام |
| `tests/` | ۶۳ تست خودکار |

## چک‌لیست ورود به معامله واقعی

۱. بک‌تست روی داده واقعی بگیرید و حداقل چند هفته در حالت کاغذی اجرا کنید.

۲. کلید API را **فقط با دسترسی معامله و بدون دسترسی برداشت** بسازید و به IP سرور محدود کنید.

۳. ابتدا `mode: live` را همراه با `exchange.sandbox: true` (تست‌نت) امتحان کنید.

۴. با ریسک کم شروع کنید (مثلاً `risk_per_trade_pct: 0.25`).

۵. وب‌هوک را پشت HTTPS قرار دهید و از یک رمز طولانی و تصادفی استفاده کنید.

> ⚠️ توجه: کاربران ایرانی ممکن است توسط برخی صرافی‌ها محدود شوند. قبل از اتصال حساب واقعی، قوانین صرافی را بررسی کنید.

## سلب مسئولیت

این نرم‌افزار برای اهداف آموزشی است. معامله رمزارز پرریسک است و ممکن است کل سرمایه از دست برود. نتایج گذشته یا شبیه‌سازی‌شده تضمینی برای آینده نیست.

## مجوز

[MIT](LICENSE)

</div>
