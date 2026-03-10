# Bot configuration
# Get token from @BotFather on Telegram

BOT_TOKEN = "8425261452:AAFGA2_CB9N-bylSXKMSsf68K3GUiZssCpQ"

# How long the sent links are valid (seconds). Message shows a live countdown.
LINKS_VALID_SECONDS = 60

# 3 groups: bot creates temporary invite links. Labels shown as hyperlinks in the message.
# Order: 1st = CHAT, 2nd = CHANNEL, 3rd = SERVICE. Bot must be admin with "Invite Users".
TELEGRAM_INVITE_CHAT_IDS = [
    -1002541108284,   # CHAT
    -1002798098710,   # CHANNEL
    -1003741309982,   # SERVICE
]

# 4th link: ARTICLE (static, always this URL)
ARTICLE_LINK = "https://teletype.in/@rsylocyba_caller/dGIjKY4FGy4#DpyV"

# Time allowed to solve the captcha (seconds). After that, user must /start again.
CAPTCHA_TIMEOUT_SECONDS = 30
