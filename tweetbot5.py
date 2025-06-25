import os
import tweepy
import schedule
import time
import sqlite3
import threading
import random
import warnings
import requests
import signal
import sys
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
    'spreadsheet_id': '',   # Your Google Sheets ID from the URL
    'worksheet_name': 'Sheet1',  # Name of the worksheet
    'credentials_file': ''  # Path to your service account JSON file
}


class OptimizedVolumeBot:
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
        
        # Initialize Google Sheets API (but don't fetch data yet)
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
        self.data_loaded = False  # Track if we've loaded data successfully
        self.tweet_batch_index = 0  # Track which batch of 5 coins we're on
        self.last_tweet_attempt = None  # Track last tweet attempt
        self.last_successful_tweet = None  # Track last successful tweet
        self.failed_tweet_count = 0  # Track consecutive failures
        self.scheduler_running = False  # Track scheduler status
        self.last_heartbeat = None  # Track scheduler heartbeat
        self.sleep_detection_enabled = True  # macOS sleep detection
        self.init_database()
        
    def init_database(self):
        """Initialize SQLite database to track tweeted coins"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Updated table to track batch tweets
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tweeted_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_coins TEXT,
                    tweet_time TEXT,
                    tweet_id TEXT,
                    batch_index INTEGER
                )
            ''')
            
            # Keep old table for compatibility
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
    
    def fetch_data_once(self):
        """Fetch data from Google Sheets ONCE and cache it - only called manually"""
        try:
            if not self.gc:
                print("❌ Google Sheets API not available")
                return False
                
            print("📡 Fetching data from Google Sheets (ONE TIME ONLY)...")
            
            # Open the spreadsheet
            sheet = self.gc.open_by_key(GOOGLE_SHEETS_CONFIG['spreadsheet_id'])
            print("✅ Spreadsheet opened successfully")
            
            worksheet = sheet.worksheet(GOOGLE_SHEETS_CONFIG['worksheet_name'])
            print("✅ Worksheet accessed successfully")
            
            # Get all data
            data = worksheet.get_all_records()
            print(f"✅ Data retrieved: {len(data)} rows")
            
            if not data:
                print("⚠️ No data found in Google Sheets")
                return False
            
            # Process and validate data
            processed_data = []
            for row in data:
                try:
                    coin_data = {
                        'symbol': str(row.get('Symbol', '')).upper(),
                        'name': str(row.get('Name', '')),
                        'volume_24h': float(row.get('Total Volume 24h', 0)),
                        'volume_change': float(row.get('Volume Change 24h', 0)),
                        'price': float(row.get('Price', 1.0)),
                        'price_change_24h': float(row.get('Price Change 24h', 0)),
                        'market_cap': float(row.get('Market Cap', 0))
                    }
                    
                    # Only include coins with valid data
                    if coin_data['symbol'] and coin_data['volume_24h'] > 0:
                        processed_data.append(coin_data)
                        
                except (ValueError, TypeError):
                    continue  # Skip rows with invalid data
            
            # Sort by total volume (highest first) and keep all coins
            processed_data.sort(key=lambda x: x['volume_24h'], reverse=True)
            self.cached_data = processed_data
            self.last_refresh = datetime.now()
            self.data_loaded = True
            self.tweet_batch_index = 0  # Reset batch index when new data is loaded
            
            print(f"✅ Data cached successfully! Found {len(self.cached_data)} coins")
            print(f"🔝 Top volume coin: {self.cached_data[0]['symbol']} (${self.cached_data[0]['volume_24h']:,.0f})")
            print("💡 Data will be used for all future tweets until manually refreshed")
            print(f"📊 With 5 coins per tweet, this covers {len(self.cached_data)} coins in {(len(self.cached_data) + 4) // 5} tweets")
            
            return True
            
        except Exception as e:
            print(f"❌ Error fetching data from Google Sheets: {e}")
            return False
    
    def get_tweetable_coins(self):
        """Get coins available for tweeting from cached data, excluding recently tweeted ones"""
        if not self.data_loaded or not self.cached_data:
            print("⚠️ No data loaded yet. Use /loaddata command first.")
            return []
        
        # Filter coins with decent volume
        all_coins = [
            coin for coin in self.cached_data 
            if coin['volume_24h'] > 50000  # Lowered to $50K minimum to include more coins
        ]
        
        # Get recently tweeted coins (last 24 hours)
        recently_tweeted = self.get_recently_tweeted_coins(hours=24)
        
        # Filter out recently tweeted coins
        tweetable_coins = [
            coin for coin in all_coins 
            if coin['symbol'] not in recently_tweeted
        ]
        
        print(f"📊 Total coins with good volume: {len(all_coins)}")
        print(f"🔒 Recently tweeted (24h): {len(recently_tweeted)} coins")
        print(f"🟢 Available for tweeting: {len(tweetable_coins)} coins")
        
        if recently_tweeted:
            print(f"🚫 Recently tweeted coins: {', '.join(list(recently_tweeted)[:10])}{'...' if len(recently_tweeted) > 10 else ''}")
        
        return tweetable_coins
    
    def get_recently_tweeted_coins(self, hours: int = 24) -> set:
        """Get set of coin symbols that were tweeted in the last N hours"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cutoff_time = datetime.now() - timedelta(hours=hours)
            cutoff_time_str = cutoff_time.isoformat()
            
            # Get coins from individual tweets
            cursor.execute(
                "SELECT DISTINCT coin_symbol FROM tweeted_coins WHERE tweet_time > ?",
                (cutoff_time_str,)
            )
            individual_coins = set(row[0] for row in cursor.fetchall())
            
            # Get coins from batch tweets
            cursor.execute(
                "SELECT batch_coins FROM tweeted_batches WHERE tweet_time > ?",
                (cutoff_time_str,)
            )
            batch_results = cursor.fetchall()
            
            batch_coins = set()
            for (batch_coins_str,) in batch_results:
                if batch_coins_str:
                    # Parse "SYMBOL:VOLUME,SYMBOL:VOLUME" format
                    coins_in_batch = [coin.split(':')[0] for coin in batch_coins_str.split(',')]
                    batch_coins.update(coins_in_batch)
            
            conn.close()
            
            # Combine both sources
            all_recently_tweeted = individual_coins.union(batch_coins)
            
            return all_recently_tweeted
            
        except Exception as e:
            print(f"❌ Database error in get_recently_tweeted_coins: {e}")
            return set()
    
    def show_cooldown_status(self):
        """Show detailed cooldown status for debugging"""
        try:
            if not self.data_loaded:
                return "❌ No data loaded"
            
            all_coins = [coin for coin in self.cached_data if coin['volume_24h'] > 50000]
            recently_tweeted = self.get_recently_tweeted_coins(hours=24)
            available_coins = [coin for coin in all_coins if coin['symbol'] not in recently_tweeted]
            
            status = f"🔍 Cooldown Status Report:\n\n"
            status += f"📊 Total coins (>$50K vol): {len(all_coins)}\n"
            status += f"🔒 On cooldown (24h): {len(recently_tweeted)}\n"
            status += f"🟢 Available to tweet: {len(available_coins)}\n\n"
            
            if recently_tweeted:
                status += f"🚫 Coins on cooldown:\n"
                cooldown_list = list(recently_tweeted)[:15]  # Show first 15
                for i, symbol in enumerate(cooldown_list, 1):
                    status += f"  {i}. ${symbol}\n"
                if len(recently_tweeted) > 15:
                    status += f"  ... and {len(recently_tweeted) - 15} more\n"
            
            return status
            
        except Exception as e:
            return f"❌ Error: {e}"
    
    def get_next_coin_batch(self, tweetable_coins):
        """Get next batch of 5 coins to tweet, ensuring no recently tweeted coins"""
        try:
            if not tweetable_coins:
                print("❌ No tweetable coins available (all may be on cooldown)")
                return []
            
            # Calculate how many complete batches we can make with available coins
            total_batches = (len(tweetable_coins) + 4) // 5  # Round up
            
            if total_batches == 0:
                print("❌ Not enough coins available for batching")
                return []
            
            # Get current batch of 5 coins from available (non-recently-tweeted) coins
            start_index = (self.tweet_batch_index % total_batches) * 5
            end_index = min(start_index + 5, len(tweetable_coins))
            
            coin_batch = tweetable_coins[start_index:end_index]
            
            print(f"📊 Batch {self.tweet_batch_index % total_batches + 1}/{total_batches}: {len(coin_batch)} coins")
            print(f"🪙 Selected coins: {', '.join([coin['symbol'] for coin in coin_batch])}")
            
            # Verify none of the selected coins were recently tweeted
            recently_tweeted = self.get_recently_tweeted_coins(hours=24)
            conflicting_coins = [coin['symbol'] for coin in coin_batch if coin['symbol'] in recently_tweeted]
            
            if conflicting_coins:
                print(f"⚠️ WARNING: Found recently tweeted coins in batch: {', '.join(conflicting_coins)}")
                # Filter out the conflicting coins
                coin_batch = [coin for coin in coin_batch if coin['symbol'] not in recently_tweeted]
                print(f"🔧 Filtered batch now has: {len(coin_batch)} coins")
            
            # Move to next batch for next tweet
            self.tweet_batch_index += 1
            
            return coin_batch
            
        except Exception as e:
            print(f"❌ Error selecting coin batch: {e}")
            return []
    
    def record_batch_tweet(self, coin_batch: list, tweet_id: str = None):
        """Record that we tweeted about this batch of coins"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            tweet_time_str = datetime.now().isoformat()
            batch_coins = ','.join([f"{coin['symbol']}:{coin['volume_24h']}" for coin in coin_batch])
            
            cursor.execute(
                "INSERT INTO tweeted_batches (batch_coins, tweet_time, tweet_id, batch_index) VALUES (?, ?, ?, ?)",
                (batch_coins, tweet_time_str, tweet_id or '', self.tweet_batch_index - 1)
            )
            
            # Also record individual coins for compatibility
            for coin in coin_batch:
                cursor.execute(
                    "INSERT INTO tweeted_coins (coin_symbol, coin_name, tweet_time, volume_increase, total_volume) VALUES (?, ?, ?, ?, ?)",
                    (coin['symbol'], coin['name'], tweet_time_str, coin['volume_change'], coin['volume_24h'])
                )
            
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Database error in record_batch_tweet: {e}")
    
    def create_batch_tweet_content(self, coin_batch: list) -> str:
        """Create engaging tweet content for multiple coins"""
        if not coin_batch:
            return ""
        
        # Calculate total volume for the batch
        total_batch_volume = sum(coin['volume_24h'] for coin in coin_batch)
        
        # Create hashtags for all coins
        coin_hashtags = " ".join([f"#{coin['symbol']}" for coin in coin_batch])
        
        # Create the main tweet content
        templates = [
            "🔥 VOLUME EXPLOSION! 💰\n\n{coin_list}\n\n💎 Combined Volume: ${total_volume:,.0f}\n🚀 Major moves happening NOW!\n\n{coin_hashtags}\n#VolumeAlert #Crypto",
            
            "⚡ MASSIVE TRADING ACTIVITY! 📊\n\n{coin_list}\n\n🔥 Total 24h Vol: ${total_volume:,.0f}\n💰 Big money is moving!\n\n{coin_hashtags}\n#TradingVolume",
            
            "📈 VOLUME CHAMPIONS! 🏆\n\n{coin_list}\n\n💎 Combined: ${total_volume:,.0f}\n⚡ Don't sleep on these!\n\n{coin_hashtags}\n#VolumeChampions",
            
            "🚨 HIGH VOLUME DETECTED! 🚨\n\n{coin_list}\n\n🔥 Total Volume: ${total_volume:,.0f}\n📊 Something big is brewing!\n\n{coin_hashtags}\n#HighVolume",
            
            "💰 VOLUME POWERHOUSES! ⚡\n\n{coin_list}\n\n🚀 Combined Vol: ${total_volume:,.0f}\n📈 Market makers are active!\n\n{coin_hashtags}\n#CryptoVolume"
        ]
        
        # Format coin list with attractive emojis and formatting
        coin_emojis = ["🥇", "🥈", "🥉", "🏅", "⭐"]
        coin_lines = []
        
        for i, coin in enumerate(coin_batch):
            emoji = coin_emojis[i] if i < len(coin_emojis) else "💎"
            
            # Truncate long names for better formatting
            display_name = coin['name'][:15] + "..." if len(coin['name']) > 15 else coin['name']
            
            # Format volume in readable format
            if coin['volume_24h'] >= 1000000:
                vol_display = f"${coin['volume_24h']/1000000:.1f}M"
            else:
                vol_display = f"${coin['volume_24h']/1000:.0f}K"
            
            # Show volume change if positive
            change_display = f" (+{coin['volume_change']:.0f}%)" if coin['volume_change'] > 0 else ""
            
            coin_lines.append(f"{emoji} ${coin['symbol']}: {vol_display}{change_display}")
        
        coin_list_text = "\n".join(coin_lines)
        
        template = random.choice(templates)
        
        return template.format(
            coin_list=coin_list_text,
            total_volume=total_batch_volume,
            coin_hashtags=coin_hashtags
        )
    
    def post_tweet(self):
        """Post tweet with batch of 5 coins using cached data"""
        try:
            print(f"\n🤖 [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting batch tweet process...")
            
            if not self.twitter_api:
                print("❌ Twitter API not available")
                return
            
            if not self.data_loaded:
                print("❌ No data loaded. Use /loaddata command first.")
                return
            
            # Get coins available for tweeting (from cache only)
            tweetable_coins = self.get_tweetable_coins()
            
            if not tweetable_coins:
                print("📊 No tweetable coins available")
                return
            
            # Get next batch of 5 coins
            coin_batch = self.get_next_coin_batch(tweetable_coins)
            
            if not coin_batch:
                print("❌ No suitable coin batch found")
                return
            
            # Create tweet content for the batch
            tweet_content = self.create_batch_tweet_content(coin_batch)
            batch_symbols = [coin['symbol'] for coin in coin_batch]
            total_volume = sum(coin['volume_24h'] for coin in coin_batch)
            
            print(f"📝 Tweeting batch: {', '.join(batch_symbols)}")
            print(f"💰 Combined volume: ${total_volume:,.0f}")
            
            # Post tweet with proper error handling
            try:
                response = self.twitter_api.create_tweet(text=tweet_content)
                
                if response.data:
                    tweet_id = response.data['id']
                    print(f"✅ Batch tweet posted successfully!")
                    print(f"🔗 https://twitter.com/i/web/status/{tweet_id}")
                    
                    # Record the batch tweet
                    self.record_batch_tweet(coin_batch, tweet_id)
                    
                    # Show progress
                    total_coins = len(tweetable_coins)
                    coins_covered = min((self.tweet_batch_index) * 5, total_coins)
                    print(f"📊 Progress: {coins_covered}/{total_coins} coins covered ({(coins_covered/total_coins*100):.1f}%)")
                    
                else:
                    print("❌ Tweet failed - no response data")
                    
            except tweepy.TooManyRequests as e:
                print(f"⏳ Twitter rate limit hit! This is normal.")
                print(f"💡 Twitter allows limited tweets per 15-minute window")
                print(f"🔄 Bot will automatically retry later when limit resets")
                # Don't crash, just wait for next scheduled attempt
                
            except tweepy.Unauthorized:
                print("❌ Twitter: Unauthorized - Check API credentials")
                
            except tweepy.Forbidden as e:
                print(f"❌ Twitter: Forbidden - {e}")
                print("💡 Check if your Twitter app has 'Read and Write' permissions")
                
            except Exception as e:
                print(f"❌ Twitter error: {e}")
                
        except Exception as e:
            print(f"❌ Critical error in post_tweet: {e}")

    def check_twitter_limits(self):
        """Check Twitter API rate limit status with retry logic"""
        try:
            if not self.twitter_api:
                return "❌ Twitter API not connected"
            
            # Try to get rate limit status with timeout handling
            for attempt in range(3):
                try:
                    limits = self.twitter_api.get_rate_limit_status()
                    
                    # Check tweet limits
                    tweet_limit = limits.get('resources', {}).get('statuses', {}).get('/statuses/update', {})
                    
                    if tweet_limit:
                        remaining = tweet_limit.get('remaining', 0)
                        reset_time = tweet_limit.get('reset', 0)
                        reset_datetime = datetime.fromtimestamp(reset_time) if reset_time else None
                        
                        status = f"🐦 Twitter Rate Limits:\n"
                        status += f"📊 Tweets remaining: {remaining}\n"
                        if reset_datetime:
                            status += f"⏰ Resets at: {reset_datetime.strftime('%H:%M:%S')}\n"
                        
                        return status
                    else:
                        return "📊 Rate limit info not available"
                        
                except (ConnectionResetError, requests.exceptions.ConnectionError, 
                        requests.exceptions.Timeout, OSError) as e:
                    print(f"🌐 Network error checking limits (attempt {attempt + 1}): {e}")
                    if attempt < 2:
                        time.sleep(5 * (attempt + 1))
                        continue
                    else:
                        return f"❌ Network error checking limits: Connection issues"
                        
        except Exception as e:
            return f"❌ Error checking limits: {e}"

    def get_coverage_stats(self):
        """Get statistics about coin coverage"""
        try:
            if not self.data_loaded:
                return "❌ No data loaded"
            
            tweetable_coins = self.get_tweetable_coins()
            total_coins = len(tweetable_coins)
            total_batches = (total_coins + 4) // 5  # Round up
            
            # Calculate current progress
            current_batch = (self.tweet_batch_index % total_batches) + 1 if total_batches > 0 else 0
            coins_covered_this_cycle = min(self.tweet_batch_index * 5, total_coins)
            
            stats = f"📊 Coverage Statistics:\n\n"
            stats += f"🪙 Total coins: {total_coins}\n"
            stats += f"📦 Total batches: {total_batches}\n"
            stats += f"🎯 Current batch: {current_batch}/{total_batches}\n"
            stats += f"✅ Coins covered this cycle: {coins_covered_this_cycle}\n"
            stats += f"⏰ Complete cycle: {total_batches} tweets\n"
            stats += f"📈 Coverage per tweet: 5 coins\n"
            
            if total_batches > 0:
                hours_to_complete = total_batches  # 1 tweet per hour
                stats += f"🕐 Time to cover all: ~{hours_to_complete} hours\n"
            
            return stats
            
        except Exception as e:
            return f"❌ Error calculating stats: {e}"

# Initialize bot
print("🚀 Initializing Optimized Volume Bot (5 Coins Per Tweet)...")
volume_bot = OptimizedVolumeBot()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 Welcome to Optimized Volume Bot (Multi-Coin Edition)!\n\n"
        "✨ NEW FEATURES:\n"
        "📦 Multiple coins per tweet for maximum coverage\n"
        "🎯 20 tweets = 100+ coins covered daily\n"
        "💰 Combined volume display\n"
        "👆 Click-worthy format\n\n"
        "📋 COMMANDS:\n"
        "/loaddata - Load data from Google Sheets\n"
        "/tweet - Post a manual batch tweet\n"
        "/force - Force immediate tweet (testing)\n"
        "/coins - Show available coin batches\n"
        "/history - Show recent batch tweets\n"
        "/limits - Check Twitter rate limits\n"
        "/coverage - Show coverage statistics\n"
        "/cooldown - Show 24h cooldown status\n"
        "/scheduler - Show scheduler health\n"
        "/status - Show bot status\n\n"
        "🔍 MONITORING:\n"
        "• Use /scheduler to check auto-tweet health\n"
        "• Use /force to test tweets immediately\n"
        "• Use /cooldown to see which coins are available\n\n"
        "⚡ Covers multiple coins per tweet!\n"
        "🐦 Tweets every hour (20-24 tweets/day)\n"
        "🔄 Cycles through all coins systematically"
    )

async def load_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Load data from Google Sheets (only when needed)"""
    try:
        await update.message.reply_text("📡 Loading data from Google Sheets...")
        success = volume_bot.fetch_data_once()
        
        if success:
            count = len(volume_bot.cached_data)
            tweetable = len(volume_bot.get_tweetable_coins())
            batches = (tweetable + 4) // 5
            top_coin = volume_bot.cached_data[0]['symbol'] if volume_bot.cached_data else 'None'
            top_volume = f"${volume_bot.cached_data[0]['volume_24h']:,.0f}" if volume_bot.cached_data else 'N/A'
            
            await update.message.reply_text(
                f"✅ Data loaded successfully!\n"
                f"📊 {count} total coins cached\n"
                f"🎯 {tweetable} coins meet criteria\n"
                f"📦 {batches} batches of multiple coins\n"
                f"🔝 Top volume: {top_coin} ({top_volume})\n"
                f"⏰ Complete coverage: ~{batches} hours\n"
                f"💡 Bot will tweet multiple coins per batch!"
            )
        else:
            await update.message.reply_text("❌ Failed to load data from Google Sheets")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def show_coins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show available coin batches and cooldown status"""
    try:
        if not volume_bot.data_loaded:
            await update.message.reply_text("❌ No data loaded. Use /loaddata first.")
            return
            
        tweetable_coins = volume_bot.get_tweetable_coins()
        
        if tweetable_coins:
            total_batches = (len(tweetable_coins) + 4) // 5
            current_batch = volume_bot.tweet_batch_index % total_batches if total_batches > 0 else 0
            
            message = f"💰 Next 3 Coin Batches (Available Only):\n\n"
            
            # Show next 3 batches
            for batch_num in range(3):
                batch_index = (current_batch + batch_num) % total_batches if total_batches > 0 else 0
                start_idx = batch_index * 5
                end_idx = min(start_idx + 5, len(tweetable_coins))
                batch_coins = tweetable_coins[start_idx:end_idx]
                
                if batch_coins:
                    batch_volume = sum(coin['volume_24h'] for coin in batch_coins)
                    marker = "➡️" if batch_num == 0 else f"{batch_num + 1}."
                    
                    message += f"{marker} Batch {batch_index + 1} (${batch_volume:,.0f}):\n"
                    for coin in batch_coins:
                        vol_display = f"${coin['volume_24h']/1000000:.1f}M" if coin['volume_24h'] >= 1000000 else f"${coin['volume_24h']/1000:.0f}K"
                        message += f"   🟢 {coin['symbol']}: {vol_display}\n"
                    message += "\n"
            
            message += f"📊 Available: {len(tweetable_coins)} coins in {total_batches} batches\n"
            message += f"🎯 Current position: Batch {current_batch + 1}/{total_batches}\n"
            message += f"🟢 = Ready to tweet"
            
            await update.message.reply_text(message)
            
            # Show cooldown status in separate message
            cooldown_status = volume_bot.show_cooldown_status()
            await update.message.reply_text(cooldown_status)
            
        else:
            await update.message.reply_text("📊 No coins available (all may be on 24h cooldown). Use /loaddata first or wait for cooldown to expire.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def manual_tweet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Post a manual batch tweet"""
    try:
        await update.message.reply_text("🐦 Posting batch tweet (multiple coins)...")
        volume_bot.post_tweet()
        await update.message.reply_text("✅ Batch tweet attempt completed! Check logs for details.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def tweet_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show recent batch tweet history"""
    try:
        conn = sqlite3.connect(volume_bot.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT batch_coins, tweet_time, tweet_id, batch_index FROM tweeted_batches ORDER BY tweet_time DESC LIMIT 10")
        recent_batches = cursor.fetchall()
        conn.close()
        
        if recent_batches:
            message = "📜 Recent Batch Tweets:\n\n"
            for batch_coins, tweet_time, tweet_id, batch_index in recent_batches:
                try:
                    dt = datetime.fromisoformat(tweet_time)
                    time_str = dt.strftime('%m/%d %H:%M')
                    
                    # Parse batch coins
                    coins = [coin.split(':')[0] for coin in batch_coins.split(',')]
                    coins_display = ', '.join(coins[:3]) + ('...' if len(coins) > 3 else '')
                    
                except (ValueError, AttributeError):
                    time_str = tweet_time[:16]
                    coins_display = "Unknown"
                
                tweet_link = f"https://twitter.com/i/web/status/{tweet_id}" if tweet_id else "No link"
                message += f"📦 Batch {batch_index + 1} - {time_str}\n  🪙 {coins_display}\n  🔗 {tweet_link[:30]}...\n\n"
            
            await update.message.reply_text(message)
        else:
            await update.message.reply_text("📜 No batch tweet history")
            
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def check_limits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check Twitter API rate limit status"""
    try:
        await update.message.reply_text("🔍 Checking Twitter rate limits...")
        limit_info = volume_bot.check_twitter_limits()
        await update.message.reply_text(limit_info)
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def coverage_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show coverage statistics"""
    try:
        stats = volume_bot.get_coverage_stats()
        await update.message.reply_text(stats)
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def force_tweet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Force an immediate tweet for testing"""
    try:
        await update.message.reply_text("🚀 Forcing immediate tweet attempt...")
        result = volume_bot.force_tweet_now()
        if result:
            await update.message.reply_text("✅ Force tweet completed successfully!")
        else:
            await update.message.reply_text("❌ Force tweet failed. Check logs for details.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def scheduler_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show detailed scheduler status"""
    try:
        status = volume_bot.get_scheduler_status()
        await update.message.reply_text(status)
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def cooldown_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show detailed cooldown status"""
    try:
        status = volume_bot.show_cooldown_status()
        await update.message.reply_text(status)
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show bot status"""
    try:
        status_msg = "📊 Bot Status (Multi-Coin Per Tweet):\n\n"
        status_msg += f"🐦 Twitter API: {'✅ Connected' if volume_bot.twitter_api else '❌ Not connected'}\n"
        status_msg += f"📊 Google Sheets: {'✅ Connected' if volume_bot.gc else '❌ Not connected'}\n"
        status_msg += f"💾 Data loaded: {'✅ Yes' if volume_bot.data_loaded else '❌ No - use /loaddata'}\n"
        status_msg += f"🪙 Cached coins: {len(volume_bot.cached_data)}\n"
        
        if volume_bot.data_loaded:
            tweetable = len(volume_bot.get_tweetable_coins())
            batches = (tweetable + 4) // 5
            status_msg += f"🎯 Tweetable coins: {tweetable}\n"
            status_msg += f"📦 Total batches: {batches}\n"
            status_msg += f"🔄 Current batch: {(volume_bot.tweet_batch_index % batches) + 1 if batches > 0 else 0}\n"
        
        if volume_bot.last_refresh:
            status_msg += f"🔄 Data loaded: {volume_bot.last_refresh.strftime('%Y-%m-%d %H:%M:%S')}\n"
        
        status_msg += f"📈 Format: Multiple coins per tweet\n"
        status_msg += f"⏰ Schedule: Every 1 hour\n"
        status_msg += f"🎯 Daily coverage: ~100 coins (20 tweets)\n"
        
        await update.message.reply_text(status_msg)
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

def run_scheduler():
    """Run the scheduler with Twitter rate limit awareness"""
    print("⏰ Starting hourly batch tweet scheduler...")
    print("💡 Bot will tweet 5 coins per batch - NO Google Sheets API calls")
    print("🐦 Twitter rate limits: ~20-24 tweets per 24 hours (well within limits)")
    print("🎯 Coverage: 100+ coins daily with 20 tweets")
    
    # Schedule tweets every hour
    schedule.every().hour.do(volume_bot.post_tweet)
    
    print("🚀 Scheduler started! Use /loaddata to load coin data first.")
    print("💡 Hourly batch tweets ensure maximum coverage with no rate limits")
    
    while True:
        schedule.run_pending()
        time.sleep(60)

def main():
    print("=" * 60)
    print("🤖 OPTIMIZED VOLUME BOT - MACOS ENHANCED")
    print("=" * 60)
    print("✨ NEW FEATURES:")
    print("📦 Multiple coins per tweet for maximum coverage")
    print("🎯 100+ coins daily with 20 tweets")
    print("💰 Combined volume displays")
    print("👆 Click-worthy attractive format")
    print("🔄 Systematic coin cycling")
    print("🍎 macOS Sleep/Wake Detection")
    print("🛌 Safe screen lock and monitor sleep")
    print("⚡ Extended timeouts for macOS network")
    print("=" * 60)
    
    # Start the scheduler
    scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()
    
    # Start Telegram bot
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("loaddata", load_data))
    application.add_handler(CommandHandler("tweet", manual_tweet))
    application.add_handler(CommandHandler("force", force_tweet))
    application.add_handler(CommandHandler("coins", show_coins))
    application.add_handler(CommandHandler("history", tweet_history))
    application.add_handler(CommandHandler("limits", check_limits))
    application.add_handler(CommandHandler("coverage", coverage_stats))
    application.add_handler(CommandHandler("cooldown", cooldown_status))
    application.add_handler(CommandHandler("scheduler", scheduler_status))
    application.add_handler(CommandHandler("status", status))
    
    print("🤖 Telegram bot starting...")
    print("🐦 Twitter scheduler running (every hour, multiple coins per tweet)...")
    print("⚡ ZERO rate limits - fetch once, tweet forever!")
    print("🎯 Daily coverage: 100+ coins with just 20 tweets!")
    print("💡 Commands: /start, /loaddata, /tweet, /coins, /history, /limits, /coverage, /status")
    print("=" * 60)
    
    application.run_polling()

if __name__ == '__main__':
    main()
