# TweetBot-Mac-Version
# 🤖 Google Sheets Crypto Volume Alert Bot

An automated Twitter bot that reads cryptocurrency volume data from Google Sheets and tweets about coins with the highest trading volumes every 30 minutes. The bot intelligently avoids repetition and ensures variety in tweets.

## 🌟 Features

- 📊 **Google Sheets Integration** - Reads live data from your spreadsheet
- 🐦 **Automated Twitter Posting** - Tweets every 30 minutes
- 🚫 **Anti-Repetition System** - 4-hour cooldown per coin to ensure variety
- 💎 **Volume-Based Selection** - Prioritizes coins with highest total volume
- 📱 **Telegram Bot Control** - Manage the bot via Telegram commands
- 🔄 **Smart Caching** - Reduces API calls with intelligent data caching
- 📈 **Real-time Monitoring** - Track tweet history and bot status

## 📋 Prerequisites

- Python 3.9+
- Twitter Developer Account with API access
- Google Cloud Project with Sheets API enabled
- Telegram Bot Token
- Google Sheets with crypto volume data

## 🚀 Quick Start

### 1. Clone the Repository
```bash
git clone <your-repo-url>
cd crypto-volume-bot
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Set Up Google Sheets API

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing one
3. Enable **Google Sheets API** and **Google Drive API**
4. Create a **Service Account**:
   - Go to "IAM & Admin" → "Service Accounts"
   - Click "Create Service Account"
   - Download the JSON credentials file
   - Save it as `credentials.json` in your project folder
5. Share your Google Sheet with the service account email (found in the JSON file)

### 4. Configure Your APIs

Edit the configuration variables in `tweetbot1.py`:

```python
# Telegram Bot Token (get from @BotFather)
TELEGRAM_BOT_TOKEN = "your_telegram_bot_token_here"

# Twitter API credentials
TWITTER_CONFIG = {
    'consumer_key': 'your_twitter_consumer_key',
    'consumer_secret': 'your_twitter_consumer_secret',
    'access_token': 'your_twitter_access_token',
    'access_token_secret': 'your_twitter_access_token_secret',
    'bearer_token': 'your_twitter_bearer_token'
}

# Google Sheets configuration
GOOGLE_SHEETS_CONFIG = {
    'spreadsheet_id': 'your_google_sheets_id',  # From the URL
    'worksheet_name': 'Sheet1',  # Your worksheet tab name
    'credentials_file': 'credentials.json'
}
```

### 5. Prepare Your Google Sheet

Your Google Sheet must have these **exact column headers**:

| Name | Symbol | Volume Change 24h | Total Volume 24h |
|------|--------|------------------|------------------|
| Bitcoin | BTC | 15.5 | 28500000000 |
| Ethereum | ETH | 22.3 | 15200000000 |

**Required Columns:**
- **Name** - Full cryptocurrency name
- **Symbol** - Ticker symbol (BTC, ETH, etc.)
- **Volume Change 24h** - Volume change percentage
- **Total Volume 24h** - Total 24-hour volume in USD

### 6. Run the Bot
```bash
python3 tweetbot1.py
```

## 🎛️ Telegram Commands

Once the bot is running, use these commands in Telegram:

- `/start` - Welcome message and command list
- `/refresh` - Manually refresh data from Google Sheets
- `/volumecheck` - Show current top volume coins
- `/tweet` - Post a manual tweet immediately
- `/test` - Test API connections
- `/status` - Show bot status and recent activity
- `/history` - Show last 15 tweets to monitor patterns

## 🔧 How It Works

### Tweet Selection Algorithm
1. **Primary**: Select coins not tweeted in the last 4 hours
2. **Secondary**: If all recently tweeted, pick the coin tweeted longest ago
3. **Fallback**: Highest volume coin

### Data Processing
- Reads top 50 coins from Google Sheets
- Sorts by total volume (highest first)
- Filters coins with >$500K daily volume
- Caches data for 2 hours to reduce API calls

### Tweet Frequency
- **Every 30 minutes** during operation
- **4-hour cooldown** per individual coin
- **Smart variety** ensures different coins are featured

## 📊 Sample Tweet Formats

The bot generates engaging tweets like:

> 💰 MASSIVE VOLUME! $BTC
> 
> 🪙 Bitcoin
> 📊 24h Volume: $28,500,000,000
> 🔥 Volume Change: +15.5%
> 
> 👀 Major trading activity!
> 
> #Crypto #Volume #BTC

## 🛠️ Configuration Options

### Adjust Tweet Frequency
Change the schedule in `run_scheduler()`:
```python
# Tweet every 30 minutes (default)
schedule.every(30).minutes.do(volume_bot.post_volume_tweet)

# Tweet every hour
schedule.every().hour.do(volume_bot.post_volume_tweet)
```

### Modify Volume Threshold
Change minimum volume in `get_high_volume_coins()`:
```python
# Current: $500K minimum
if coin['volume_24h'] > 500000

# Higher threshold: $1M minimum
if coin['volume_24h'] > 1000000
```

### Adjust Cooldown Period
Change repetition prevention in `was_recently_tweeted()`:
```python
# Current: 4 hours
def was_recently_tweeted(self, coin_symbol: str, hours: int = 4)

# Longer cooldown: 8 hours
def was_recently_tweeted(self, coin_symbol: str, hours: int = 8)
```

## 📁 File Structure
```
crypto-volume-bot/
├── tweetbot1.py              # Main bot code
├── credentials.json          # Google Service Account (not in repo)
├── requirements.txt          # Python dependencies
├── README.md                 # This file
├── .env.example             # Environment variables template
├── .gitignore               # Git ignore file
└── volume_tracker.db        # SQLite database (auto-created)
```

## 🔒 Security Notes

- **Never commit** `credentials.json` or API keys to the repository
- Use environment variables for production deployment
- Keep your `credentials.json` file secure and private
- Regularly rotate your API keys

## 🐛 Troubleshooting

### Common Issues

**1. "VDATA" Error**
- Check your Google Sheets ID in the URL
- Ensure the service account has access to your sheet
- Verify column headers match exactly

**2. Twitter API Errors**
- Confirm your Twitter API keys are correct
- Check if your Twitter app has write permissions
- Verify you're not hitting rate limits

**3. Rate Limit Errors**
- Google Sheets: 100 requests per 100 seconds
- Use `/refresh` command sparingly
- Bot automatically handles retries

**4. No Tweets Posted**
- Check if coins meet volume threshold ($500K+)
- Verify Twitter API connection with `/test`
- Use `/history` to see recent tweet patterns

### Debug Commands
```bash
# Test Google Sheets connection
python3 -c "from tweetbot1 import volume_bot; volume_bot.refresh_data_from_sheets()"

# Check cached data
python3 -c "from tweetbot1 import volume_bot; print(len(volume_bot.cached_data))"
```

## 📈 Monitoring

### Bot Health Checks
- Use `/status` to monitor bot health
- Check `/history` for tweet patterns
- Monitor console logs for errors

### Performance Metrics
- **Data Refresh**: Every 2 hours automatically
- **Tweet Frequency**: Every 30 minutes
- **Cache Duration**: 2 hours
- **Coin Pool**: Top 30 coins by volume

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## 📄 License

This project is for educational and personal use. Ensure compliance with Twitter's Terms of Service and API usage policies.

## ⚠️ Disclaimer

This bot is for informational purposes only. Cryptocurrency trading involves risks. The bot's tweets should not be considered financial advice.

---

**Happy Trading! 🚀📈**
