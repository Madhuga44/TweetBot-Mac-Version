# 🚀 Setup Guide

This guide will walk you through setting up the Google Sheets Crypto Volume Bot step by step.

## 📋 Prerequisites Checklist

- [ ] Python 3.9 or higher installed
- [ ] Git installed (for cloning the repository)
- [ ] Google account
- [ ] Twitter Developer account
- [ ] Telegram account

## 🔧 Step-by-Step Setup

### Step 1: Clone and Install

```bash
# Clone the repository
git clone <your-repo-url>
cd crypto-volume-bot

# Install dependencies
pip install -r requirements.txt
```

### Step 2: Google Cloud Setup

1. **Create Google Cloud Project**
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Click "New Project"
   - Enter project name: `crypto-volume-bot`
   - Click "Create"

2. **Enable APIs**
   - Go to "APIs & Services" → "Library"
   - Search and enable:
     - Google Sheets API
     - Google Drive API

3. **Create Service Account**
   - Go to "IAM & Admin" → "Service Accounts"
   - Click "Create Service Account"
   - Name: `sheets-bot-service`
   - Click "Create and Continue"
   - Skip optional steps, click "Done"

4. **Generate Credentials**
   - Click on your service account
   - Go to "Keys" tab
   - Click "Add Key" → "Create New Key"
   - Choose "JSON" format
   - Download and save as `credentials.json` in your project folder

5. **Note the Service Account Email**
   - Copy the email from the JSON file (looks like: `name@project.iam.gserviceaccount.com`)

### Step 3: Google Sheets Setup

1. **Create or Open Your Crypto Sheet**
   - Open Google Sheets
   - Create a new sheet or use existing one

2. **Set Up Required Headers**
   Your sheet must have these exact column headers in row 1:
   
   | A | B | C | D |
   |---|---|---|---|
   | Name | Symbol | Volume Change 24h | Total Volume 24h |
   
   Example data:
   | Name | Symbol | Volume Change 24h | Total Volume 24h |
   |------|--------|------------------|------------------|
   | Bitcoin | BTC | 15.5 | 28500000000 |
   | Ethereum | ETH | 22.3 | 15200000000 |

3. **Share Sheet with Service Account**
   - Click "Share" button
   - Paste the service account email
   - Give "Editor" permissions
   - Click "Send"

4. **Get Sheet ID**
   - Copy the Sheet ID from URL: `https://docs.google.com/spreadsheets/d/SHEET_ID/edit`

### Step 4: Twitter API Setup

1. **Apply for Twitter Developer Account**
   - Go to [Twitter Developer Portal](https://developer.twitter.com/)
   - Apply for developer access
   - Create a new App

2. **Generate API Keys**
   - Go to your app settings
   - Generate:
     - API Key (Consumer Key)
     - API Secret (Consumer Secret)
     - Access Token
     - Access Token Secret
     - Bearer Token

3. **Set App Permissions**
   - Go to "App permissions"
   - Set to "Read and Write"

### Step 5: Telegram Bot Setup

1. **Create Bot**
   - Message [@BotFather](https://t.me/botfather) on Telegram
   - Send `/newbot`
   - Choose bot name and username
   - Copy the bot token

2. **Start Your Bot**
   - Search for your bot on Telegram
   - Send `/start` to activate it

### Step 6: Configuration

1. **Test Your Google Sheets Setup**
   ```bash
   python3 config_checker.py
   ```
   Follow the prompts to verify your setup.

2. **Configure the Bot**
   Edit `tweetbot1.py` and update these sections:

   ```python
   # Telegram Bot Token
   TELEGRAM_BOT_TOKEN = "your_bot_token_from_botfather"

   # Twitter API credentials
   TWITTER_CONFIG = {
       'consumer_key': 'your_api_key',
       'consumer_secret': 'your_api_secret',
       'access_token': 'your_access_token',
       'access_token_secret': 'your_access_token_secret',
       'bearer_token': 'your_bearer_token'
   }

   # Google Sheets configuration
   GOOGLE_SHEETS_CONFIG = {
       'spreadsheet_id': 'your_sheet_id_from_url',
       'worksheet_name': 'Sheet1',  # or your tab name
       'credentials_file': 'credentials.json'
   }
   ```

### Step 7: Test Run

1. **Start the Bot**
   ```bash
   python3 tweetbot1.py
   ```

2. **Test Commands in Telegram**
   - Send `/start` to your bot
   - Try `/test` to verify API connections
   - Use `/refresh` to load data from your sheet
   - Check `/volumecheck` to see your data

3. **Manual Tweet Test**
   - Use `/tweet` to post a test tweet
   - Verify it appears on your Twitter account

## 🛠️ Troubleshooting

### Common Issues

**"Permission denied" on Google Sheets**
- Make sure you shared the sheet with the service account email
- Check the email address in `credentials.json`

**Twitter API "Unauthorized"**
- Verify all API keys are correct
- Check app permissions are set to "Read and Write"

**"No data found" from Google Sheets**
- Check column headers match exactly
- Ensure there's data in your sheet

**Bot not responding on Telegram**
- Verify bot token is correct
- Make sure you sent `/start` to the bot first

### Debug Commands

```bash
# Test Google Sheets connection
python3 config_checker.py

# Check if credentials file is valid
python3 -c "import json; print(json.load(open('credentials.json'))['client_email'])"

# Test Twitter API
python3 -c "import tweepy; print('Twitter API test')"
```

## 📊 File Structure After Setup

```
crypto-volume-bot/
├── tweetbot1.py              # Main bot (configured)
├── credentials.json          # Google credentials (keep private!)
├── config_checker.py         # Setup verification tool
├── requirements.txt          # Dependencies
├── volume_tracker.db         # Created automatically
├── README.md                 # Documentation
├── SETUP.md                  # This file
└── .env.example             # Environment template
```

## 🎯 Next Steps

1. **Populate Your Google Sheet** with real crypto data
2. **Test the Bot** thoroughly with manual commands
3. **Monitor Performance** using `/status` and `/history`
4. **Customize Settings** (tweet frequency, volume thresholds)
5. **Set Up Monitoring** to ensure continuous operation

## 🔒 Security Checklist

- [ ] `credentials.json` is not committed to git
- [ ] API keys are kept private
- [ ] Bot token is secure
- [ ] Google Sheet permissions are minimal (Editor only for service account)
- [ ] Regular API key rotation scheduled

---

**Ready to Launch! 🚀**

Your bot should now be fully configured and ready to start tweeting about high-volume cryptocurrencies!
