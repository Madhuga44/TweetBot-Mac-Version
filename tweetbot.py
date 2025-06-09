import os
import tweepy
import schedule
import time
import sqlite3
import threading
import random
import warnings
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
import gspread
from google.oauth2.service_account import Credentials

# Suppress SSL warnings
warnings.filterwarnings('ignore', message='urllib3 v2 only supports OpenSSL 1.1.1+')
warnings.filterwarnings('ignore', message='Unverified HTTPS request')

# Set up your API keys and tokens
TELEGRAM_BOT_TOKEN = ""

# Twitter API credentials
TWITTER_CONFIG = {
    'consumer_key': '',
    'consumer_secret': '',
    'access_token': '',
    'access_token_secret': '',
    'bearer_token': ''
}

# Google Sheets configuration
GOOGLE_SHEETS_CONFIG = {
    'spreadsheet_id': '',  # Your Google Sheets ID from the URL
    'worksheet_name': 'Sheet1',  # Name of the worksheet
    'credentials_file': 'credentials.json'  # Path to your service account JSON file
}

class GoogleSheetsVolumeBot:
    def __init__(self):
        # Initialize Twitter API
        try:
            self.twitter_api = tweepy.Client(
                bearer_token=TWITTER_CONFIG['bearer_token'],
                consumer_key=TWITTER_CONFIG['consumer_key'],
                consumer_secret=TWITTER_CONFIG['consumer_secret'],
                access_token=TWITTER_CONFIG['access_token'],
                access_token_secret=TWITTER_CONFIG['access_token_secret'],
                wait_on_rate_limit=True
            )
            print("✅ Twitter API initialized successfully")
        except Exception as e:
            print(f"❌ Error initializing Twitter API: {e}")
            self.twitter_api = None
        
        # Initialize Google Sheets API
        try:
            scope = [
                'https://www.googleapis.com/auth/spreadsheets.readonly',
                'https://www.googleapis.com/auth/drive.readonly'
            ]
            
            creds = Credentials.from_service_account_file(
                GOOGLE_SHEETS_CONFIG['credentials_file'], 
                scopes=scope
            )
            self.gc = gspread.authorize(creds)
            print("✅ Google Sheets API initialized successfully")
        except Exception as e:
            print(f"❌ Error initializing Google Sheets API: {e}")
            self.gc = None
        
        self.db_path = "volume_tracker.db"
        self.cached_data = []
        self.last_refresh = None
        self.init_database()
        
    def init_database(self):
        """Initialize SQLite database to track tweeted coins"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tweeted_coins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    coin_symbol TEXT,
                    coin_name TEXT,
                    tweet_time TEXT,
                    volume_increase REAL,
                    total_volume REAL
                )
            ''')
            
            conn.commit()
            conn.close()
            print("✅ Database initialized successfully")
        except Exception as e:
            print(f"❌ Database initialization error: {e}")
    
    def refresh_data_from_sheets(self, retries=3):
        """Fetch fresh data from Google Sheets with rate limit handling"""
        for attempt in range(retries):
            try:
                if not self.gc:
                    print("❌ Google Sheets API not available")
                    return False
                    
                print(f"📡 Refreshing data from Google Sheets (attempt {attempt + 1}/{retries})...")
                
                # Debug: Print configuration
                print(f"🔍 Spreadsheet ID: {GOOGLE_SHEETS_CONFIG['spreadsheet_id']}")
                print(f"🔍 Worksheet: {GOOGLE_SHEETS_CONFIG['worksheet_name']}")
                
                # Open the spreadsheet
                try:
                    sheet = self.gc.open_by_key(GOOGLE_SHEETS_CONFIG['spreadsheet_id'])
                    print("✅ Spreadsheet opened successfully")
                except Exception as e:
                    print(f"❌ Error opening spreadsheet: {e}")
                    if "quota" in str(e).lower() or "limit" in str(e).lower():
                        wait_time = 60 * (attempt + 1)
                        print(f"⏳ Rate limit hit, waiting {wait_time} seconds...")
                        time.sleep(wait_time)
                        continue
                    return False
                
                try:
                    worksheet = sheet.worksheet(GOOGLE_SHEETS_CONFIG['worksheet_name'])
                    print("✅ Worksheet accessed successfully")
                except Exception as e:
                    print(f"❌ Error accessing worksheet: {e}")
                    print(f"Available worksheets: {[ws.title for ws in sheet.worksheets()]}")
                    return False
                
                # Get all data with rate limit handling
                try:
                    data = worksheet.get_all_records()
                    print(f"✅ Data retrieved: {len(data)} rows")
                    break  # Success, exit retry loop
                    
                except Exception as e:
                    print(f"❌ Error getting records: {e}")
                    if "quota" in str(e).lower() or "limit" in str(e).lower():
                        wait_time = 120 * (attempt + 1)  # Longer wait for data retrieval
                        print(f"⏳ Rate limit hit, waiting {wait_time} seconds...")
                        if attempt < retries - 1:
                            time.sleep(wait_time)
                            continue
                        else:
                            print("❌ Max retries reached, using cached data if available")
                            return False
                    
                    # Try alternative method
                    try:
                        print("🔄 Trying alternative data retrieval...")
                        all_values = worksheet.get_all_values()
                        if len(all_values) < 2:
                            print("❌ No data rows found")
                            return False
                        
                        headers = all_values[0]
                        print(f"📋 Headers found: {headers}")
                        
                        data = []
                        for row in all_values[1:]:
                            if len(row) >= len(headers):
                                row_dict = dict(zip(headers, row))
                                data.append(row_dict)
                        
                        print(f"✅ Manual parsing successful: {len(data)} rows")
                        break
                        
                    except Exception as e2:
                        print(f"❌ Alternative method also failed: {e2}")
                        if attempt < retries - 1:
                            wait_time = 60 * (attempt + 1)
                            print(f"⏳ Waiting {wait_time} seconds before retry...")
                            time.sleep(wait_time)
                            continue
                        return False
                
            except Exception as e:
                print(f"❌ Unexpected error in refresh_data_from_sheets: {e}")
                if attempt < retries - 1:
                    time.sleep(30)
                    continue
                return False
        
        if not data:
            print("⚠️ No data found in Google Sheets")
            return False
        
        # Process and validate data
        processed_data = []
        for row in data:
            try:
                # Match your exact Google Sheet column names
                coin_data = {
                    'symbol': str(row.get('Symbol', '')).upper(),
                    'name': str(row.get('Name', '')),
                    'volume_24h': float(row.get('Total Volume 24h', 0)),
                    'volume_change': float(row.get('Volume Change 24h', 0)),
                    'price': float(row.get('Price', 1.0)),  # Default to 1.0 if no price column
                    'price_change_24h': float(row.get('Price Change 24h', 0)),  # Default to 0 if no price change
                    'market_cap': float(row.get('Market Cap', 0))  # Default to 0 if no market cap
                }
                
                # Only include coins with valid data
                if coin_data['symbol'] and coin_data['volume_24h'] > 0:
                    processed_data.append(coin_data)
                    
            except (ValueError, TypeError) as e:
                continue  # Skip rows with invalid data
        
        # Sort by total volume (highest first) and keep top 50
        processed_data.sort(key=lambda x: x['volume_24h'], reverse=True)
        self.cached_data = processed_data[:50]
        self.last_refresh = datetime.now()
        
        print(f"✅ Data refreshed! Found {len(self.cached_data)} coins")
        if self.cached_data:
            print(f"🔝 Top volume coin: {self.cached_data[0]['symbol']} (${self.cached_data[0]['volume_24h']:,.0f} volume)")
        
        return True
    
    def get_high_volume_coins(self):
        """Get coins with highest total volume from cached data"""
        try:
            # If no cached data, try to refresh (but don't fail if rate limited)
            if not self.cached_data:
                print("📊 No cached data, attempting to refresh...")
                self.refresh_data_from_sheets()
                
                # If still no data after refresh attempt, return empty
                if not self.cached_data:
                    print("⚠️ No cached data available, possibly due to rate limits")
                    return []
            
            # Check if data is too old (more than 2 hours)
            if self.last_refresh and (datetime.now() - self.last_refresh).total_seconds() > 7200:
                print("📊 Cached data is old (>2 hours), attempting refresh...")
                self.refresh_data_from_sheets()
            
            # Return more coins for better variety - get all coins from cache with decent volume
            high_volume_coins = [
                coin for coin in self.cached_data 
                if coin['volume_24h'] > 100000  # Lowered threshold from $500K to $100K for even more options
            ]
            
            print(f"📊 Found {len(high_volume_coins)} coins with significant volume (>$100K)")
            return high_volume_coins[:50]  # Return all available coins for maximum selection variety
            
        except Exception as e:
            print(f"❌ Error getting high volume coins: {e}")
            return []
    
    def was_recently_tweeted(self, coin_symbol: str, days: int = 1) -> bool:
        """Check if coin was tweeted in the last N days (24-hour cooldown)"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cutoff_time = datetime.now() - timedelta(days=days)
            cutoff_time_str = cutoff_time.isoformat()
            cursor.execute(
                "SELECT COUNT(*) FROM tweeted_coins WHERE coin_symbol = ? AND tweet_time > ?",
                (coin_symbol, cutoff_time_str)
            )
            
            count = cursor.fetchone()[0]
            conn.close()
            
            return count > 0
        except Exception as e:
            print(f"Database error in was_recently_tweeted: {e}")
            return False
    
    def get_next_coin_to_tweet(self, high_volume_coins):
        """Smart selection of next coin to tweet to ensure variety with 24-hour cooldown"""
        try:
            # First, try to find coins that haven't been tweeted recently (24 hours)
            untweeted_coins = []
            for coin in high_volume_coins:
                if not self.was_recently_tweeted(coin['symbol'], days=1):
                    untweeted_coins.append(coin)
            
            if untweeted_coins:
                print(f"📊 Found {len(untweeted_coins)} coins not tweeted in last 24 hours")
                return untweeted_coins[0]  # Return highest volume untweeted coin
            
            # If all coins tweeted in last 24 hours, find the one tweeted longest ago
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get the last tweet time for each coin in our list
            coin_last_tweet = {}
            for coin in high_volume_coins:
                cursor.execute(
                    "SELECT tweet_time FROM tweeted_coins WHERE coin_symbol = ? ORDER BY tweet_time DESC LIMIT 1",
                    (coin['symbol'],)
                )
                result = cursor.fetchone()
                if result:
                    try:
                        last_tweet_time = datetime.fromisoformat(result[0])
                        coin_last_tweet[coin['symbol']] = last_tweet_time
                    except ValueError:
                        # Handle old format if any
                        coin_last_tweet[coin['symbol']] = datetime.min
                else:
                    # Never been tweeted
                    print(f"📊 Found coin never tweeted: {coin['symbol']}")
                    return coin
            
            conn.close()
            
            # Find the coin that was tweeted longest ago
            if coin_last_tweet:
                oldest_tweet_symbol = min(coin_last_tweet.keys(), key=lambda x: coin_last_tweet[x])
                for coin in high_volume_coins:
                    if coin['symbol'] == oldest_tweet_symbol:
                        oldest_tweet_time = coin_last_tweet[oldest_tweet_symbol]
                        time_since = datetime.now() - oldest_tweet_time
                        hours_since = time_since.total_seconds() / 3600
                        print(f"📊 Selected {oldest_tweet_symbol} (last tweeted {hours_since:.1f} hours ago)")
                        return coin
            
            # Fallback to highest volume coin
            print("📊 Fallback: selecting highest volume coin")
            return high_volume_coins[0]
            
        except Exception as e:
            print(f"❌ Error in get_next_coin_to_tweet: {e}")
            return high_volume_coins[0] if high_volume_coins else None
    
    def record_tweet(self, coin: dict):
        """Record that we tweeted about this coin"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            tweet_time_str = datetime.now().isoformat()
            cursor.execute(
                "INSERT INTO tweeted_coins (coin_symbol, coin_name, tweet_time, volume_increase, total_volume) VALUES (?, ?, ?, ?, ?)",
                (coin['symbol'], coin['name'], tweet_time_str, coin['volume_change'], coin['volume_24h'])
            )
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Database error in record_tweet: {e}")
    
    def create_tweet_content(self, coin: dict) -> str:
        """Create engaging tweet content for high volume coins"""
        templates = [
            "💰 MASSIVE VOLUME! ${symbol}\n\n🪙 {name}\n📊 24h Volume: ${total_volume:,.0f}\n🔥 Volume Change: +{volume_change:.1f}%\n\n👀 Major trading activity!\n\n#Crypto #Volume #{symbol}",
            
            "📊 TOP VOLUME ALERT! ${symbol}\n\n🚀 {name}\n💎 24h Volume: ${total_volume:,.0f}\n📈 Volume: +{volume_change:.1f}%\n\n🎯 Traders are watching!\n\n#CryptoVolume #{symbol}",
            
            "🔥 VOLUME LEADER! ${symbol}\n\n💰 {name}\n📊 ${total_volume:,.0f} in 24h volume\n📈 +{volume_change:.1f}% volume spike\n\n⚡ Big moves detected!\n\n#VolumeAlert #{symbol}",
            
            "🚨 HIGH VOLUME DETECTED! ${symbol}\n\n🪙 {name}\n💎 24h Vol: ${total_volume:,.0f}\n🔥 Change: +{volume_change:.1f}%\n\n👀 Something's happening!\n\n#Crypto #{symbol}",
            
            "📈 VOLUME CHAMPION! ${symbol}\n\n🌟 {name}\n💰 Volume: ${total_volume:,.0f}\n📊 Surge: +{volume_change:.1f}%\n\n🚀 On the radar now!\n\n#{symbol} #TradingVolume",
            
            "⚡ VOLUME POWERHOUSE! ${symbol}\n\n🎯 {name}\n💎 ${total_volume:,.0f} daily volume\n🔥 +{volume_change:.1f}% increase\n\n📊 Major activity zone!\n\n#Volume #{symbol}",
            
            "🌊 VOLUME TSUNAMI! ${symbol}\n\n💫 {name}\n📊 24h: ${total_volume:,.0f}\n📈 Spike: +{volume_change:.1f}%\n\n🚨 High activity alert!\n\n#{symbol} #CryptoAlert",
            
            "💎 VOLUME SPOTLIGHT! ${symbol}\n\n✨ {name}\n📊 Trading Volume: ${total_volume:,.0f}\n🔥 24h Change: +{volume_change:.1f}%\n\n🎯 Market attention!\n\n#{symbol} #CryptoSpotlight",
            
            "🚀 VOLUME BREAKOUT! ${symbol}\n\n🌟 {name}\n💰 Daily Vol: ${total_volume:,.0f}\n📈 Surge: +{volume_change:.1f}%\n\n⚡ High momentum!\n\n#{symbol} #VolumeBreakout"
        ]
        
        template = random.choice(templates)
        
        return template.format(
            symbol=coin['symbol'],
            name=coin['name'],
            volume_change=coin['volume_change'],
            total_volume=coin['volume_24h']
        )
    
    def post_volume_tweet(self):
        """Main function to check volumes and post tweet every 30 minutes"""
        try:
            print(f"\n🤖 [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting 30-min volume check...")
            
            if not self.twitter_api:
                print("❌ Twitter API not available, skipping tweet")
                return
            
            # Get coins with volume surge
            high_volume_coins = self.get_high_volume_coins()
            
            if not high_volume_coins:
                print("📊 No high volume coins found")
                return
            
            # Smart selection of next coin to avoid repetition (24-hour cooldown)
            coin_to_tweet = self.get_next_coin_to_tweet(high_volume_coins)
            
            if not coin_to_tweet:
                print("❌ No suitable coin found to tweet")
                return
            
            # Create and post tweet
            tweet_content = self.create_tweet_content(coin_to_tweet)
            print(f"📝 Preparing tweet for {coin_to_tweet['symbol']} (${coin_to_tweet['volume_24h']:,.0f} total volume)")
            
            # Post tweet with retry logic
            for attempt in range(3):
                try:
                    print(f"🐦 Posting tweet (attempt {attempt + 1}/3)...")
                    response = self.twitter_api.create_tweet(text=tweet_content)
                    
                    if response.data:
                        tweet_id = response.data['id']
                        print(f"✅ Tweet posted successfully!")
                        print(f"🔗 https://twitter.com/i/web/status/{tweet_id}")
                        print(f"📊 {coin_to_tweet['symbol']}: ${coin_to_tweet['volume_24h']:,.0f} total volume")
                        
                        # Record the tweet
                        self.record_tweet(coin_to_tweet)
                        return
                    else:
                        print("❌ Tweet response data is empty")
                        
                except tweepy.Unauthorized:
                    print("❌ Twitter: Unauthorized - Check API credentials")
                    break
                    
                except tweepy.Forbidden:
                    print("❌ Twitter: Forbidden - Check app permissions")
                    break
                    
                except tweepy.TooManyRequests:
                    print("❌ Twitter: Rate limit exceeded, waiting...")
                    time.sleep(900)  # Wait 15 minutes
                    
                except Exception as e:
                    print(f"❌ Tweet error (attempt {attempt + 1}): {e}")
                    if attempt < 2:
                        time.sleep(10)
            
            print("❌ Failed to post tweet after all attempts")
                
        except Exception as e:
            print(f"❌ Critical error in post_volume_tweet: {e}")
            import traceback
            traceback.print_exc()

# Initialize bot
print("🚀 Initializing Google Sheets Volume Bot...")
volume_bot = GoogleSheetsVolumeBot()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 Welcome to Google Sheets Volume Alert Bot!\n\n"
        "Commands:\n"
        "/refresh - Refresh data from Google Sheets\n"
        "/volumecheck - Check current high volume coins\n"
        "/tweet - Post a manual tweet\n"
        "/test - Test API connections\n"
        "/status - Show bot status\n"
        "/history - Show recent tweet history\n\n"
        "🐦 Auto-tweets every 30 minutes about volume surges!\n"
        "📊 Data sourced from Google Sheets\n"
        "⏰ 24-hour cooldown per coin to ensure variety"
    )

async def refresh_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manually refresh data from Google Sheets"""
    try:
        await update.message.reply_text("📡 Refreshing data from Google Sheets...")
        success = volume_bot.refresh_data_from_sheets()
        
        if success:
            count = len(volume_bot.cached_data)
            top_coin = volume_bot.cached_data[0]['symbol'] if volume_bot.cached_data else 'None'
            top_volume = f"${volume_bot.cached_data[0]['volume_24h']:,.0f}" if volume_bot.cached_data else 'N/A'
            await update.message.reply_text(
                f"✅ Data refreshed successfully!\n"
                f"📊 Found {count} coins\n"
                f"🔝 Top volume coin: {top_coin} ({top_volume})\n"
                f"⏰ Last updated: {volume_bot.last_refresh.strftime('%H:%M:%S')}"
            )
        else:
            await update.message.reply_text("❌ Failed to refresh data from Google Sheets")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def volume_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await update.message.reply_text("📡 Checking highest volume coins from Google Sheets...")
        high_volume_coins = volume_bot.get_high_volume_coins()

        if high_volume_coins:
            message = "💰 Top Volume Coins (by Total Volume):\n\n"
            for i, coin in enumerate(high_volume_coins[:15]):  # Show top 15 for more variety
                # Check if coin was tweeted recently
                recently_tweeted = volume_bot.was_recently_tweeted(coin['symbol'], days=1)
                status_emoji = "🔒" if recently_tweeted else "🟢"
                
                coin_message = f"{status_emoji} {i+1}. {coin['name']} (${coin['symbol']})\n   💎 24h Vol: ${coin['volume_24h']:,.0f}\n   📊 Vol Change: +{coin['volume_change']:.1f}%\n\n"
                if len(message) + len(coin_message) > 4000:
                    await update.message.reply_text(message)
                    message = ""
                message += coin_message
            
            if message:
                await update.message.reply_text(message)
                
            last_update = volume_bot.last_refresh.strftime('%H:%M:%S') if volume_bot.last_refresh else 'Never'
            await update.message.reply_text(
                f"📊 Total: {len(high_volume_coins)} coins\n"
                f"⏰ Last update: {last_update}\n"
                f"🟢 Available to tweet | 🔒 24h cooldown"
            )
        else:
            await update.message.reply_text("📊 No high volume coins found. Try /refresh to update data.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def test_apis(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Test both APIs to check connectivity"""
    await update.message.reply_text("🔧 Testing API connections...")
    
    # Test Google Sheets API
    try:
        success = volume_bot.refresh_data_from_sheets()
        if success:
            await update.message.reply_text(f"✅ Google Sheets API: Working! Found {len(volume_bot.cached_data)} coins")
        else:
            await update.message.reply_text("❌ Google Sheets API: Connection failed")
    except Exception as e:
        await update.message.reply_text(f"❌ Google Sheets API: {str(e)}")
    
    # Test Twitter API
    try:
        if volume_bot.twitter_api:
            me = volume_bot.twitter_api.get_me()
            if me.data:
                await update.message.reply_text(f"✅ Twitter API: Working! Logged in as @{me.data.username}")
            else:
                await update.message.reply_text("❌ Twitter API: Connection failed")
        else:
            await update.message.reply_text("❌ Twitter API: Not initialized")
    except Exception as e:
        await update.message.reply_text(f"❌ Twitter API: {str(e)}")

async def manual_tweet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manual command to post a tweet immediately"""
    try:
        await update.message.reply_text("🐦 Posting manual tweet...")
        volume_bot.post_volume_tweet()
        await update.message.reply_text("✅ Manual tweet completed! Check logs for details.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error posting tweet: {str(e)}")

async def tweet_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show recent tweet history to check for repetition"""
    try:
        conn = sqlite3.connect(volume_bot.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT coin_symbol, coin_name, tweet_time, total_volume FROM tweeted_coins ORDER BY tweet_time DESC LIMIT 20")
        recent_tweets = cursor.fetchall()
        conn.close()
        
        if recent_tweets:
            message = "📜 Recent Tweet History (Last 20):\n\n"
            for symbol, name, tweet_time, volume in recent_tweets:
                try:
                    dt = datetime.fromisoformat(tweet_time)
                    time_str = dt.strftime('%m/%d %H:%M')
                    hours_ago = (datetime.now() - dt).total_seconds() / 3600
                    
                    # Show if coin is still in cooldown
                    cooldown_emoji = "🔒" if hours_ago < 24 else "🟢"
                    
                except ValueError:
                    time_str = tweet_time
                    cooldown_emoji = "❓"
                
                message += f"{cooldown_emoji} {symbol} - {time_str}\n  {name[:25]}{'...' if len(name) > 25 else ''}\n  Vol: ${volume:,.0f}\n\n"
                
                if len(message) > 3500:
                    await update.message.reply_text(message)
                    message = ""
            
            if message:
                await update.message.reply_text(message)
                
            await update.message.reply_text("🟢 Ready to tweet | 🔒 24h cooldown | ❓ Unknown")
        else:
            await update.message.reply_text("📜 No tweet history found")
            
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show bot status"""
    try:
        # Check recent tweets
        conn = sqlite3.connect(volume_bot.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT coin_symbol, tweet_time, volume_increase FROM tweeted_coins ORDER BY tweet_time DESC LIMIT 5")
        recent_tweets = cursor.fetchall()
        conn.close()
        
        status_msg = "📊 Bot Status:\n\n"
        status_msg += f"🐦 Twitter API: {'✅ Connected' if volume_bot.twitter_api else '❌ Not connected'}\n"
        status_msg += f"📊 Google Sheets: {'✅ Connected' if volume_bot.gc else '❌ Not connected'}\n"
        status_msg += f"💾 Cached coins: {len(volume_bot.cached_data)}\n"
        status_msg += f"⏰ Cooldown period: 24 hours\n"
        
        if volume_bot.last_refresh:
            status_msg += f"🔄 Last refresh: {volume_bot.last_refresh.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        else:
            status_msg += "🔄 Last refresh: Never\n\n"
        
        if recent_tweets:
            status_msg += "🕒 Recent tweets:\n"
            for symbol, tweet_time, volume in recent_tweets:
                try:
                    dt = datetime.fromisoformat(tweet_time)
                    hours_ago = (datetime.now() - dt).total_seconds() / 3600
                    cooldown_status = "🔒" if hours_ago < 24 else "🟢"
                    status_msg += f"{cooldown_status} {symbol} (+{volume:.1f}%) - {dt.strftime('%m/%d %H:%M')}\n"
                except ValueError:
                    # Handle old timestamp format if any exist
                    status_msg += f"❓ {symbol} (+{volume:.1f}%) - {tweet_time}\n"
        else:
            status_msg += "🕒 No tweets yet\n"
            
        await update.message.reply_text(status_msg)
    except Exception as e:
        await update.message.reply_text(f"❌ Error getting status: {str(e)}")

def run_scheduler():
    """Run the scheduler in a separate thread"""
    print("⏰ Starting 30-minute tweet scheduler...")
    print("🔒 24-hour cooldown period per coin for maximum variety")
    
    # Schedule tweets every 30 minutes
    schedule.every(30).minutes.do(volume_bot.post_volume_tweet)
    
    # Initial data refresh
    print("📊 Loading initial data from Google Sheets...")
    volume_bot.refresh_data_from_sheets()
    
    # Optional: Post immediately on start (comment out if you don't want this)
    print("🚀 Posting initial tweet...")
    volume_bot.post_volume_tweet()
    
    while True:
        schedule.run_pending()
        time.sleep(60)  # Check every minute

def main():
    print("=" * 60)
    print("🤖 GOOGLE SHEETS CRYPTO VOLUME ALERT BOT")
    print("📅 24-HOUR ANTI-REPETITION SYSTEM")
    print("=" * 60)
    
    # Start the scheduler in a separate thread
    scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()
    
    # Start Telegram bot
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("refresh", refresh_data))
    application.add_handler(CommandHandler("volumecheck", volume_check))
    application.add_handler(CommandHandler("tweet", manual_tweet))
    application.add_handler(CommandHandler("test", test_apis))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("history", tweet_history))
    
    print("🤖 Telegram bot starting...")
    print("🐦 Twitter scheduler running (every 30 minutes)...")
    print("📊 Google Sheets integration active...")
    print("⏰ 24-hour cooldown ensures maximum coin variety...")
    print("💡 Available commands: /start, /refresh, /volumecheck, /tweet, /test, /status, /history")
    print("=" * 60)
    
    application.run_polling()

if __name__ == '__main__':
    main()
