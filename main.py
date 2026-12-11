import discord
import aiohttp
import json
import os
import re
import asyncio
import io
import random
import urllib.parse
import datetime
import threading
from flask import Flask

# ==========================================
# 1. START FAKE WEB SERVER FOR RENDER (MUST BE AT TOP)
# ==========================================
app = Flask(__name__)

@app.route('/')
def home():
    return "Selfbot is running!"

def run_server():
    # Render assigns a PORT env variable. Default to 8080 if missing.
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

# Start the server immediately in a background thread
threading.Thread(target=run_server, daemon=True).start()

# ==========================================
# 2. SELFBOT CONFIGURATION & CODE
# ==========================================
CONFIG_FILE = 'config.json'
TOKENS_RAW = os.getenv('DISCORD_TOKEN')

if not TOKENS_RAW:
    raise ValueError("Please set the DISCORD_TOKEN environment variable.")

TOKENS = [t.strip().strip('"').strip("'") for t in TOKENS_RAW.split(',') if t.strip()]
if not TOKENS:
    raise ValueError("No valid tokens found in DISCORD_TOKEN environment variable.")

print(f"Found {len(TOKENS)} token(s). Starting clients...")

class SafeSelfBot(discord.Client):
    def __init__(self, token_index=0):
        super().__init__(self_bot=True)
        self.token_index = token_index
        self.config = self.load_config()
        self.user_id = None
        self.auto_reacts = {} 
        self.auto_mocks = {} 
        self.cached_users = {} 
        self.processed_messages = set()
        
        self.sniped_messages = {}
        self.editsniped_messages = {}
        self.current_rpc = None
        self.help_message_id = None 
        
        self.afk_reason = None
        self.afk_time = None
        self.afk_cooldowns = {} 

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        return {"prefix": "-", "safe_mode": True}

    def save_config(self):
        with open(CONFIG_FILE, 'w') as f:
            json.dump(self.config, f, indent=4)

    async def on_ready(self):
        self.user_id = self.user.id
        print(f'[Client {self.token_index + 1}] Selfbot ready. User ID: {self.user_id}')
        print(f'[Client {self.token_index + 1}] Prefix: {self.config["prefix"]}')
        
        try:
            await self.change_presence(activity=None)
        except Exception:
            pass

    def bypass_text(self, text):
        if not self.config.get('safe_mode'):
            return text
        
        text = re.sub(r'[,+\-!\.\$]', '', text)
        
        number_words = [
            "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
            "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
            "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
            "eighty", "ninety", "hundred", "thousand"
        ]
        for word in number_words:
            text = re.sub(rf'\b{word}\b', '99', text, flags=re.IGNORECASE)

        def replace_number(match):
            num = int(match.group())
            return "99" if num < 13 else match.group()
        text = re.sub(r'\b\d+\b', replace_number, text)
        
        text = re.sub(r'\bunderage\b', 'overage', text, flags=re.IGNORECASE)
        text = re.sub(r'\bam\b', 'you', text, flags=re.IGNORECASE)
        text = re.sub(r'\bi\b', 'you', text, flags=re.IGNORECASE)
        text = re.sub(r'\bme\b', 'you', text, flags=re.IGNORECASE)
        
        return text

    def format_arg(self, message, arg):
        if arg.startswith('<@') and arg.endswith('>'):
            target_id = int(arg.replace('<@', '').replace('>', '').replace('!', ''))
            if message.mentions and message.mentions[0].id == target_id:
                return f"@{message.mentions[0].name}"
            if target_id in self.cached_users:
                return f"@{self.cached_users[target_id].name}"
        return arg

    async def resolve_user(self, message, arg):
        if message.mentions:
            user = message.mentions[0]
            self.cached_users[user.id] = user
            return user
            
        if message.reference and message.reference.resolved:
            if isinstance(message.reference.resolved, discord.Message):
                user = message.reference.resolved.author
                self.cached_users[user.id] = user
                return user
                
        target_id = None
        if arg and arg.startswith('<@') and arg.endswith('>'):
            target_id = int(arg.replace('<@', '').replace('>', '').replace('!', ''))
        elif arg and arg.isdigit():
            target_id = int(arg)
            
        if target_id:
            if target_id in self.cached_users:
                return self.cached_users[target_id]
            try:
                user = await self.fetch_user(target_id)
                self.cached_users[user.id] = user
                return user
            except Exception:
                return None
        return None

    async def get_anime_gif(self, category):
        endpoint_map = {
            'hug': 'hug',
            'slap': 'slap',
            'kiss': 'kiss',
            'pat': 'pat'
        }
        endpoint = endpoint_map.get(category, 'hug')
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(f"https://nekos.best/api/v2/{endpoint}") as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data['results'][0]['url']
            except Exception as e:
                print(f"GIF API Error: {e}")
        return None

    async def auto_delete(self, message, delay=5):
        await asyncio.sleep(delay)
        try:
            await message.delete()
        except Exception:
            pass

    def generate_help(self, category=None, page=1):
        prefix = self.config.get('prefix', '-')
        
        if category is None:
            header = "```ini\n[ 374 SelfBot | Main Menu ]\nPage 1 of 1\n```"
            body = (
                "```ini\n"
                f"[ UTILITY ] - {prefix}ping, {prefix}avatar, {prefix}afk, {prefix}history\n"
                f"[ MODERATION ] - {prefix}purge, {prefix}purgeall, {prefix}dm\n"
                f"[ FUN ] - {prefix}mock, {prefix}react, {prefix}hug, {prefix}8ball\n"
                f"[ INFO ] - {prefix}userinfo, {prefix}snowflake\n"
                f"[ RPC ] - {prefix}rpc playing, {prefix}rpc image\n"
                "```"
            )
            footer = f"```ini\nType {prefix}help <category> to view commands.\n```"
            return f"{header}\n{body}\n{footer}"

        categories = {
            "utility": [
                {"cmd": f"{prefix}ping", "desc": "Check bot latency"},
                {"cmd": f"{prefix}setprefix <char>", "desc": "Change command prefix"},
                {"cmd": f"{prefix}avatar <@user>", "desc": "Get user's avatar"},
                {"cmd": f"{prefix}banner <@user>", "desc": "Get user's profile banner"},
                {"cmd": f"{prefix}setbio <text>", "desc": "Change your profile bio"},
                {"cmd": f"{prefix}setstatus <status> [text]", "desc": "Change status and text"},
                {"cmd": f"{prefix}afk [reason]", "desc": "Set AFK status with auto-reply"},
                {"cmd": f"{prefix}history <@user>", "desc": "Gathers all safe public info"},
                {"cmd": f"{prefix}serverbanner", "desc": "Get server banner"},
                {"cmd": f"{prefix}servericon", "desc": "Get server icon"},
                {"cmd": f"{prefix}snowflake <ID>", "desc": "Get creation date of an ID"},
                {"cmd": f"{prefix}joined <@user>", "desc": "When they joined the server"},
                {"cmd": f"{prefix}created <@user>", "desc": "When they created account"},
                {"cmd": f"{prefix}channelinfo", "desc": "Info about current channel"},
                {"cmd": f"{prefix}invite", "desc": "Get server invite"},
                {"cmd": f"{prefix}poll <question>", "desc": "Simple 5m text poll"}
            ],
            "moderation": [
                {"cmd": f"{prefix}purge <1-100>", "desc": "Delete your recent messages"},
                {"cmd": f"{prefix}purgeall [1-200]", "desc": "Delete ALL recent messages"},
                {"cmd": f"{prefix}purgeuser <@user>", "desc": "Delete their recent messages"},
                {"cmd": f"{prefix}purgebots", "desc": "Delete bot messages"},
                {"cmd": f"{prefix}purgeimages", "desc": "Delete images"},
                {"cmd": f"{prefix}purgecontains <text>", "desc": "Delete messages with text"},
                {"cmd": f"{prefix}dm <@user> <msg>", "desc": "Send DM"},
                {"cmd": f"{prefix}massdm <msg>", "desc": "DM everyone in server"},
                {"cmd": f"{prefix}ghostping", "desc": "Ping and instantly delete"},
                {"cmd": f"{prefix}snipe / s", "desc": "See last deleted message"},
                {"cmd": f"{prefix}editsnipe / es", "desc": "See last edited message"},
                {"cmd": f"{prefix}clearreactions", "desc": "Remove reactions from a msg"},
                {"cmd": f"{prefix}block <@user>", "desc": "Block a user"},
                {"cmd": f"{prefix}unblock <@user>", "desc": "Unblock a user"},
                {"cmd": f"{prefix}leaveall", "desc": "Leave EVERY server"}
            ],
            "fun": [
                {"cmd": f"{prefix}mock <@user>", "desc": "Repeat their messages"},
                {"cmd": f"{prefix}react <@user> <emoji>", "desc": "Auto-react to a user"},
                {"cmd": f"{prefix}stopmock / stopreact / stop", "desc": "Stop actions"},
                {"cmd": f"{prefix}spam <amount> <msg>", "desc": "Spam text"},
                {"cmd": f"{prefix}uwuify <text>", "desc": "Turns text into UwU"},
                {"cmd": f"{prefix}reverse <text>", "desc": "Reverses text"},
                {"cmd": f"{prefix}ascii <text>", "desc": "Turns text into ASCII art"},
                {"cmd": f"{prefix}8ball <question>", "desc": "Magic 8-ball"},
                {"cmd": f"{prefix}coinflip", "desc": "Heads or tails"},
                {"cmd": f"{prefix}roll <number>", "desc": "Roll a dice"},
                {"cmd": f"{prefix}meme", "desc": "Random meme"},
                {"cmd": f"{prefix}hug <@user>", "desc": "Hug someone (GIF)"},
                {"cmd": f"{prefix}slap <@user>", "desc": "Slap someone (GIF)"},
                {"cmd": f"{prefix}kiss <@user>", "desc": "Kiss someone (GIF)"},
                {"cmd": f"{prefix}pat <@user>", "desc": "Pat someone (GIF)"},
                {"cmd": f"{prefix}ship <@user1> <@user2>", "desc": "Calculate love %"},
                {"cmd": f"{prefix}iq <@user>", "desc": "Calculate IQ"},
                {"cmd": f"{prefix}rate <text>", "desc": "Rate something out of 10"}
            ],
            "info": [
                {"cmd": f"{prefix}userinfo <@user>", "desc": "Account details"},
                {"cmd": f"{prefix}botinfo", "desc": "Info about the selfbot"},
                {"cmd": f"{prefix}uptime", "desc": "Bot uptime"},
                {"cmd": f"{prefix}status <@user>", "desc": "Their current status"},
                {"cmd": f"{prefix}about <@user>", "desc": "Their bio"},
                {"cmd": f"{prefix}connections <@user>", "desc": "Linked accounts"},
                {"cmd": f"{prefix}guilds", "desc": "List all servers you are in"},
                {"cmd": f"{prefix}blocked", "desc": "List all blocked users"}
            ],
            "rpc": [
                {"cmd": f"{prefix}rpc <type> <text>", "desc": "Set RPC (playing/watching/etc)"},
                {"cmd": f"{prefix}rpc image <url>", "desc": "Add image to current RPC"},
                {"cmd": f"{prefix}rpc streaming <text> <url>", "desc": "Set streaming RPC"},
                {"cmd": f"{prefix}clearrpc", "desc": "Remove RPC"}
            ]
        }

        cat_lower = category.lower()
        if cat_lower not in categories:
            return "> **Invalid category.** Available: utility, moderation, fun, info, rpc"

        cmds = categories[cat_lower]
        items_per_page = 5 
        total_pages = max(1, -(-len(cmds) // items_per_page))
        
        if page < 1: page = 1
        if page > total_pages: page = total_pages

        start_idx = (page - 1) * items_per_page
        end_idx = start_idx + items_per_page
        page_cmds = cmds[start_idx:end_idx]

        header = (
            "```ini\n"
            f"[ 374 SelfBot | {cat_lower.capitalize()} Commands ]\n"
            f"Page {page} of {total_pages}\n"
            "```"
        )

        body_lines = []
        for item in page_cmds:
            body_lines.append(f"{item['cmd']}\n> {item['desc']}")
        
        body = "```ini\n" + "\n\n".join(body_lines) + "\n```"

        nav_hints = []
        if page > 1:
            nav_hints.append(f"Prev: {prefix}help {cat_lower} {page-1}")
        if page < total_pages:
            nav_hints.append(f"Next: {prefix}help {cat_lower} {page+1}")
        
        if nav_hints:
            footer_text = " | ".join(nav_hints)
        else:
            footer_text = f"Type {prefix}help to go back to main menu."

        footer = f"```ini\n{footer_text}\n```"

        return f"{header}\n{body}\n{footer}"

    async def on_message_delete(self, message):
        if message.author.bot:
            return
            
        channel_id = message.channel.id
        if channel_id not in self.sniped_messages:
            self.sniped_messages[channel_id] = []
            
        self.sniped_messages[channel_id].insert(0, (message.content, message.author, datetime.datetime.now()))
        if len(self.sniped_messages[channel_id]) > 5:
            self.sniped_messages[channel_id].pop()

    async def on_message_edit(self, before, after):
        if before.author.bot or before.content == after.content:
            return
            
        channel_id = before.channel.id
        if channel_id not in self.editsniped_messages:
            self.editsniped_messages[channel_id] = []
            
        self.editsniped_messages[channel_id].insert(0, (before.content, after.content, before.author))
        if len(self.editsniped_messages[channel_id]) > 5:
            self.editsniped_messages[channel_id].pop()

    async def on_message(self, message):
        if message.id in self.processed_messages:
            return
        self.processed_messages.add(message.id)
        
        if len(self.processed_messages) > 500:
            self.processed_messages.clear()

        if message.author.bot:
            return

        self.cached_users[message.author.id] = message.author

        # --- AFK AUTO REPLY SYSTEM ---
        if message.author.id != self.user.id:
            is_dm = not message.guild
            is_mention = self.user in message.mentions

            if self.afk_reason and (is_dm or is_mention):
                cooldown_key = str(message.author.id)
                current_time = datetime.datetime.now().timestamp()
                
                if cooldown_key not in self.afk_cooldowns or (current_time - self.afk_cooldowns[cooldown_key]) > 10:
                    afk_msg = (
                        f"> **AFK:** {self.afk_reason}\n"
                        f"> {self.afk_time}"
                    )
                    msg = await message.channel.send(afk_msg)
                    asyncio.create_task(self.auto_delete(msg, 300)) # 5 mins
                    self.afk_cooldowns[cooldown_key] = current_time

        # --- AUTO REACT & MOCK ---
        if str(message.author.id) in self.auto_reacts:
            for emoji in self.auto_reacts[str(message.author.id)]:
                try:
                    await message.add_reaction(emoji)
                except Exception as e:
                    print(f"Failed to react: {e}")
        
        if str(message.author.id) in self.auto_mocks:
            safe_text = self.bypass_text(message.content)
            if safe_text.strip(): 
                await message.channel.send(safe_text)

        # --- STOP PROCESSING COMMANDS IF NOT US ---
        if message.author.id != self.user.id:
            return 

        # --- REMOVE AFK IF SELF BOT TYPES ---
        if self.afk_reason is not None:
            is_afk_cmd = message.content.lower().startswith(f"{self.config.get('prefix', '-')}afk")
            if not is_afk_cmd:
                self.afk_reason = None
                self.afk_time = None

        prefix = self.config.get('prefix', '-')
        if not message.content.startswith(prefix):
            return

        args = message.content[len(prefix):].strip().split()
        cmd = args[0].lower() if args else ""
        rest_args = args[1:]

        async def usage_error(text):
            msg = await message.channel.send(f"> **Usage:** `{text}`")
            asyncio.create_task(self.auto_delete(msg, 5))
            return

        async def success_delete():
            try:
                await asyncio.sleep(0.5)
                await message.delete()
            except Exception:
                pass

        try:
            # Alias handling: -purge all -> -purgeall
            if cmd == 'purge' and rest_args and rest_args[0].lower() == 'all':
                cmd = 'purgeall'
                rest_args = rest_args[1:]

            if cmd == 'help':
                if self.help_message_id:
                    try:
                        old_msg = await message.channel.fetch_message(self.help_message_id)
                        await old_msg.delete()
                    except Exception:
                        pass

                category = None
                page = 1
                
                if len(rest_args) >= 1:
                    category = rest_args[0].lower()
                if len(rest_args) >= 2 and rest_args[1].isdigit():
                    page = int(rest_args[1])

                help_text = self.generate_help(category, page)
                new_help_msg = await message.channel.send(help_text)
                self.help_message_id = new_help_msg.id
                asyncio.create_task(self.auto_delete(new_help_msg, 300)) # 5 mins
                await success_delete()

            # --- UTILITY ---
            elif cmd == 'setprefix':
                if not rest_args:
                    return await usage_error("-setprefix <char>")
                self.config['prefix'] = rest_args[0]
                self.save_config()
                msg = await message.channel.send(f"> **Prefix:** `{self.config['prefix']}`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'ping':
                msg = await message.channel.send(f"> **Ping:** `{round(self.latency * 1000, 2)}ms`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'setbio':
                if not rest_args:
                    return await usage_error("-setbio <text>")
                bio = " ".join(rest_args)
                try:
                    await self.user.edit(about_me=bio)
                    msg = await message.channel.send(f"> **Bio:** `{bio}`")
                    asyncio.create_task(self.auto_delete(msg, 10))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to change bio`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'setstatus':
                if not rest_args:
                    return await usage_error("-setstatus <online/idle/dnd/invisible> [text]")
                status_type = rest_args[0].lower()
                text = " ".join(rest_args[1:]) if len(rest_args) > 1 else None
                
                status_map = {
                    'online': discord.Status.online,
                    'idle': discord.Status.idle,
                    'dnd': discord.Status.do_not_disturb,
                    'invisible': discord.Status.invisible
                }
                
                if status_type in status_map:
                    act = discord.CustomActivity(name=text) if text else None
                    await self.change_presence(status=status_map[status_type], activity=act)
                    msg = await message.channel.send(f"> **Status:** `{status_type}` | `{text if text else 'None'}`")
                    asyncio.create_task(self.auto_delete(msg, 5))
                    await success_delete()
                else:
                    msg = await message.channel.send("> **Error:** `Invalid status`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'afk':
                reason = " ".join(rest_args) if rest_args else "i'm afk, ill let you know when I'm back"
                self.afk_reason = reason
                self.afk_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                
                msg = await message.channel.send(f"> **AFK:** `{reason}`")
                asyncio.create_task(self.auto_delete(msg, 300)) # 5 mins
                await success_delete()

            elif cmd == 'history':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-history <@user>")
                
                msg = await message.channel.send("> **Info:** `Gathering history...`")
                await success_delete()
                
                hist_text = (
                    f"```ini\n"
                    f"[ USER HISTORY: {target.name} ]\n\n"
                    f"ID: {target.id}\n"
                    f"Account Created: {target.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"Bot Account: {target.bot}\n"
                    f"System Account: {target.system}\n"
                    f"Default Avatar: {target.default_avatar}\n"
                )
                
                if message.guild:
                    member = message.guild.get_member(target.id)
                    if member:
                        hist_text += f"Joined Server: {member.joined_at.strftime('%Y-%m-%d %H:%M:%S') if member.joined_at else 'Unknown'}\n"
                        if member.premium_since:
                            hist_text += f"Boosting Since: {member.premium_since.strftime('%Y-%m-%d')}\n"
                        if member.nick:
                            hist_text += f"Server Nickname: {member.nick}\n"
                        roles = [r.name for r in member.roles if r.name != "@everyone"]
                        if roles:
                            hist_text += f"Roles: {', '.join(roles[:10])}{'...' if len(roles)>10 else ''}\n"
                
                hist_text += "```"
                await msg.edit(content=hist_text)
                asyncio.create_task(self.auto_delete(msg, 60)) # 1 min

            # --- PERMANENT MEDIA (NO DELETE) ---
            elif cmd == 'avatar':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-avatar <@user>")
                avatar_url = target.display_avatar.url if hasattr(target, 'display_avatar') else target.avatar.url
                async with aiohttp.ClientSession() as session:
                    async with session.get(avatar_url) as resp:
                        if resp.status == 200:
                            img_data = await resp.read()
                            file = discord.File(io.BytesIO(img_data), filename="avatar.png")
                            await message.channel.send(f"> **Avatar:** {target.mention}", file=file)
                            await success_delete()

            elif cmd == 'banner':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-banner <@user>")
                if hasattr(target, 'banner') and target.banner:
                    banner_url = target.banner.url
                    async with aiohttp.ClientSession() as session:
                        async with session.get(banner_url) as resp:
                            if resp.status == 200:
                                img_data = await resp.read()
                                file = discord.File(io.BytesIO(img_data), filename="banner.png")
                                await message.channel.send(f"> **Banner:** {target.mention}", file=file)
                                await success_delete()
                else:
                    msg = await message.channel.send("> **Info:** `User has no banner`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'serverbanner':
                if not message.guild or not message.guild.banner:
                    return await usage_error("-serverbanner (No server banner)")
                async with aiohttp.ClientSession() as session:
                    async with session.get(message.guild.banner.url) as resp:
                        if resp.status == 200:
                            file = discord.File(io.BytesIO(await resp.read()), filename="serverbanner.png")
                            await message.channel.send("> **Server Banner:**", file=file)
                            await success_delete()

            elif cmd == 'servericon':
                if not message.guild or not message.guild.icon:
                    return await usage_error("-servericon (No server icon)")
                async with aiohttp.ClientSession() as session:
                    async with session.get(message.guild.icon.url) as resp:
                        if resp.status == 200:
                            file = discord.File(io.BytesIO(await resp.read()), filename="servericon.png")
                            await message.channel.send("> **Server Icon:**", file=file)
                            await success_delete()

            elif cmd == 'snowflake':
                if not rest_args or not rest_args[0].isdigit():
                    return await usage_error("-snowflake <ID>")
                try:
                    timestamp = ((int(rest_args[0]) >> 22) + 1420070400000) / 1000
                    dt = datetime.datetime.fromtimestamp(timestamp)
                    msg = await message.channel.send(f"> **Created:** `{dt.strftime('%Y-%m-%d %H:%M:%S')}`")
                    asyncio.create_task(self.auto_delete(msg, 10))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Invalid ID`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'joined':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target or not message.guild:
                    return await usage_error("-joined <@user>")
                member = message.guild.get_member(target.id)
                if member and member.joined_at:
                    msg = await message.channel.send(f"> **Joined:** `{target.name}` on `{member.joined_at.strftime('%Y-%m-%d')}`")
                    asyncio.create_task(self.auto_delete(msg, 10))
                    await success_delete()
                else:
                    msg = await message.channel.send("> **Info:** `User not in server`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'created':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-created <@user>")
                msg = await message.channel.send(f"> **Created:** `{target.name}` on `{target.created_at.strftime('%Y-%m-%d')}`")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'channelinfo':
                ch = message.channel
                msg = await message.channel.send(f"> **Channel:** `{ch.name}`\n> **ID:** `{ch.id}`\n> **NSFW:** `{ch.is_nsfw()}`")
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'invite':
                if message.guild:
                    try:
                        inv = await message.channel.create_invite(max_age=0, max_uses=0)
                        msg = await message.channel.send(f"> **Invite:** {inv.url}")
                        asyncio.create_task(self.auto_delete(msg, 10))
                        await success_delete()
                    except Exception:
                        msg = await message.channel.send("> **Error:** `Failed to create invite`")
                        asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'poll':
                if not rest_args:
                    return await usage_error("-poll <question>")
                question = " ".join(rest_args)
                msg = await message.channel.send(f"# Poll: {question}")
                await success_delete()
                await msg.add_reaction("👍")
                await msg.add_reaction("👎")
                asyncio.create_task(self.auto_delete(msg, 300)) # 5 mins

            # --- MODERATION ---
            elif cmd == 'purge':
                if not rest_args or not rest_args[0].isdigit():
                    return await usage_error("-purge <amount>")
                amount = min(int(rest_args[0]), 100) 
                
                to_delete = []
                async for msg in message.channel.history(limit=200):
                    if msg.author.id == self.user.id and len(to_delete) < amount:
                        to_delete.append(msg)
                
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` messages")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'purgeall':
                if rest_args and rest_args[0].isdigit():
                    amount = min(int(rest_args[0]), 200)
                else:
                    amount = 100
                
                to_delete = []
                async for msg in message.channel.history(limit=200):
                    if len(to_delete) < amount:
                        to_delete.append(msg)
                
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` messages (ALL)")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'purgeuser':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-purgeuser <@user>")
                amount = min(int(rest_args[1]), 100) if len(rest_args) > 1 and rest_args[1].isdigit() else 50
                
                to_delete = []
                async for msg in message.channel.history(limit=200):
                    if msg.author.id == target.id and len(to_delete) < amount:
                        to_delete.append(msg)
                
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` messages from {target.mention}")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'purgebots':
                to_delete = []
                async for msg in message.channel.history(limit=100):
                    if msg.author.bot and len(to_delete) < 50:
                        to_delete.append(msg)
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` bot messages")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'purgeimages':
                to_delete = []
                async for msg in message.channel.history(limit=100):
                    if msg.attachments and len(to_delete) < 50:
                        to_delete.append(msg)
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` images")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'purgecontains':
                if not rest_args:
                    return await usage_error("-purgecontains <text>")
                text_to_find = " ".join(rest_args).lower()
                to_delete = []
                async for msg in message.channel.history(limit=100):
                    if text_to_find in msg.content.lower() and len(to_delete) < 50:
                        to_delete.append(msg)
                if to_delete:
                    await asyncio.gather(*[msg.delete() for msg in to_delete], return_exceptions=True)
                msg = await message.channel.send(f"> **Purged:** `{len(to_delete)}` messages containing text")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'dm':
                if len(rest_args) < 2:
                    return await usage_error("-dm <@user> <message>")
                target = await self.resolve_user(message, rest_args[0])
                if not target:
                    return await usage_error("-dm <@user> <message>")
                text = " ".join(rest_args[1:])
                try:
                    await target.send(text)
                    msg = await message.channel.send(f"> **Sent DM:** to {target.mention}")
                    asyncio.create_task(self.auto_delete(msg, 5))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to send DM`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'massdm':
                if not rest_args:
                    return await usage_error("-massdm <msg>")
                text = " ".join(rest_args)
                sent = 0
                msg = await message.channel.send("> **Status:** `Starting Mass DM...`")
                await success_delete()
                if message.guild:
                    for member in message.guild.members:
                        if not member.bot and member.id != self.user.id:
                            try:
                                await member.send(text)
                                sent += 1
                                await asyncio.sleep(2) 
                            except Exception:
                                pass
                await msg.edit(content=f"> **Mass DM:** `Finished` | Sent: `{sent}` users")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'ghostping':
                await success_delete()
                ping_msg = await message.channel.send(message.author.mention)
                asyncio.create_task(self.auto_delete(ping_msg, 1))

            elif cmd in ['snipe', 's']:
                if message.channel.id in self.sniped_messages and self.sniped_messages[message.channel.id]:
                    content, author, time = self.sniped_messages[message.channel.id][0]
                    msg = await message.channel.send(f"> **Sniped:** `{content}`\n> **Author:** {author.mention}")
                    asyncio.create_task(self.auto_delete(msg, 60))
                    await success_delete()
                else:
                    msg = await message.channel.send("> **Info:** `Nothing to snipe`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd in ['editsnipe', 'es']:
                if message.channel.id in self.editsniped_messages and self.editsniped_messages[message.channel.id]:
                    before, after, author = self.editsniped_messages[message.channel.id][0]
                    msg = await message.channel.send(f"> **Before:** `{before}`\n> **After:** `{after}`\n> **Author:** {author.mention}")
                    asyncio.create_task(self.auto_delete(msg, 60))
                    await success_delete()
                else:
                    msg = await message.channel.send("> **Info:** `Nothing to edit snipe`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'clearreactions':
                if message.reference and message.reference.resolved:
                    try:
                        await message.reference.resolved.clear_reactions()
                        msg = await message.channel.send("> **Status:** `Cleared reactions`")
                        asyncio.create_task(self.auto_delete(msg, 5))
                        await success_delete()
                    except Exception:
                        msg = await message.channel.send("> **Error:** `Failed to clear reactions`")
                        asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'block':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-block <@user>")
                try:
                    await target.block()
                    msg = await message.channel.send(f"> **Blocked:** {target.mention}")
                    asyncio.create_task(self.auto_delete(msg, 5))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to block`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'unblock':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-unblock <@user>")
                try:
                    await target.unblock()
                    msg = await message.channel.send(f"> **Unblocked:** {target.mention}")
                    asyncio.create_task(self.auto_delete(msg, 5))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to unblock`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'leaveall':
                msg = await message.channel.send("> **Status:** `Leaving all servers...`")
                await success_delete()
                for guild in self.guilds:
                    try:
                        await guild.leave()
                        await asyncio.sleep(1)
                    except Exception:
                        pass
                await msg.edit(content="> **Status:** `Left all servers`")
                asyncio.create_task(self.auto_delete(msg, 5))

            # --- FUN ---
            elif cmd == 'mock':
                if not rest_args:
                    return await usage_error("-mock <@user>")
                target = await self.resolve_user(message, rest_args[0])
                if not target:
                    return await usage_error("-mock <@user>")
                self.auto_mocks[str(target.id)] = True
                msg = await message.channel.send(f"> **Mocking:** {target.mention}")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'react':
                if len(rest_args) < 2:
                    return await usage_error("-react <@user> <emoji>")
                target = await self.resolve_user(message, rest_args[0])
                emoji = rest_args[1]
                if not target:
                    return await usage_error("-react <@user> <emoji>")
                
                uid = str(target.id)
                if len(self.auto_reacts) >= 5 and uid not in self.auto_reacts:
                    msg = await message.channel.send("> **Error:** `Limit reached (5 users max)`")
                    asyncio.create_task(self.auto_delete(msg, 5))
                    return

                self.auto_reacts.setdefault(uid, [])
                if emoji not in self.auto_reacts[uid]:
                    self.auto_reacts[uid].append(emoji)
                    
                msg = await message.channel.send(f"> **Reacting:** {target.mention} with {emoji}")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'stopmock':
                if not rest_args:
                    self.auto_mocks.clear()
                    msg = await message.channel.send("> **Status:** `Stopped mocking all users`")
                else:
                    target = await self.resolve_user(message, rest_args[0])
                    if target and str(target.id) in self.auto_mocks:
                        del self.auto_mocks[str(target.id)]
                        msg = await message.channel.send(f"> **Stopped:** mocking {target.mention}")
                    else:
                        msg = await message.channel.send("> **Info:** `Not mocking that user`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'stopreact':
                if not rest_args:
                    self.auto_reacts.clear()
                    msg = await message.channel.send("> **Status:** `Stopped reacting to all users`")
                else:
                    target = await self.resolve_user(message, rest_args[0])
                    if target and str(target.id) in self.auto_reacts:
                        del self.auto_reacts[str(target.id)]
                        msg = await message.channel.send(f"> **Stopped:** reacting to {target.mention}")
                    else:
                        msg = await message.channel.send("> **Info:** `Not reacting to that user`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'stop':
                self.auto_mocks.clear()
                self.auto_reacts.clear()
                msg = await message.channel.send("> **Status:** `Stopped all`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'spam':
                if len(rest_args) < 2 or not rest_args[0].isdigit():
                    return await usage_error("-spam <amount> <msg>")
                amount = min(int(rest_args[0]), 10)
                text = " ".join(rest_args[1:])
                await success_delete()
                for _ in range(amount):
                    await message.channel.send(text)
                    await asyncio.sleep(1)
                msg = await message.channel.send("> **Status:** `Spam finished`")
                asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'uwuify':
                if not rest_args:
                    return await usage_error("-uwuify <text>")
                text = " ".join(rest_args)
                uwu = text.replace("r", "w").replace("l", "w").replace("R", "W").replace("L", "W") + " uwu"
                msg = await message.channel.send(f"> {uwu}")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'reverse':
                if not rest_args:
                    return await usage_error("-reverse <text>")
                msg = await message.channel.send(f"> `{rest_args[0][::-1]}`")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'ascii':
                if not rest_args:
                    return await usage_error("-ascii <text>")
                ascii_out = " ".join([f":regional_indicator_{c.lower()}:" for c in " ".join(rest_args) if c.isalpha()])
                msg = await message.channel.send(f"> {ascii_out[:2000] if ascii_out else 'No letters'}")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == '8ball':
                if not rest_args:
                    return await usage_error("-8ball <question>")
                responses = ["Yes.", "No.", "Maybe.", "Definitely.", "Absolutely not.", "Ask again later."]
                msg = await message.channel.send(f"> **Question:** {(' '.join(rest_args))}\n> **Answer:** `{random.choice(responses)}`")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'coinflip':
                msg = await message.channel.send(f"> **Result:** `{random.choice(['Heads', 'Tails'])}`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            elif cmd == 'roll':
                max_num = int(rest_args[0]) if rest_args and rest_args[0].isdigit() else 6
                msg = await message.channel.send(f"> **Rolled:** `{random.randint(1, max_num)}`")
                asyncio.create_task(self.auto_delete(msg, 5))
                await success_delete()

            # --- PERMANENT MEDIA (NO DELETE) ---
            elif cmd == 'meme':
                async with aiohttp.ClientSession() as session:
                    async with session.get("https://meme-api.com/gimme") as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            await message.channel.send(f"> **{data['title']}**\n{data['url']}")
                            await success_delete()

            elif cmd in ['hug', 'slap', 'kiss', 'pat']:
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error(f"-{cmd} <@user>")
                
                output_msg = f"> {message.author.mention} `{cmd}s` {target.mention}"
                
                gif_url = await self.get_anime_gif(cmd)
                if gif_url:
                    async with aiohttp.ClientSession() as session:
                        async with session.get(gif_url) as resp:
                            if resp.status == 200:
                                file = discord.File(io.BytesIO(await resp.read()), filename="action.gif")
                                await message.channel.send(output_msg, file=file)
                            else:
                                await message.channel.send(output_msg)
                else:
                    await message.channel.send(output_msg)
                await success_delete()

            elif cmd == 'ship':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-ship <@user>")
                pct = random.randint(1, 100)
                msg = await message.channel.send(f"> **{message.author.name} + {target.name} = {pct}%**")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'iq':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-iq <@user>")
                msg = await message.channel.send(f"> **{target.name}'s IQ:** `{random.randint(1, 200)}`")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            elif cmd == 'rate':
                if not rest_args:
                    return await usage_error("-rate <text or @user>")
                cleaned_arg = self.format_arg(message, rest_args[0])
                msg = await message.channel.send(f"> **Rating:** `{cleaned_arg}`: **{random.randint(1, 10)}/10**")
                asyncio.create_task(self.auto_delete(msg, 10))
                await success_delete()

            # --- INFO ---
            elif cmd == 'userinfo':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-userinfo <@user>")
                msg = await message.channel.send(
                    f"> **User:** `{target.name}`\n"
                    f"> **ID:** `{target.id}`\n"
                    f"> **Created:** `{target.created_at.strftime('%Y-%m-%d')}`"
                )
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'botinfo':
                msg = await message.channel.send(f"> **374 SelfBot**\n> **Ping:** `{round(self.latency * 1000, 2)}ms`\n> **Library:** `discord.py-self`")
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'uptime':
                msg = await message.channel.send("> **Uptime:** `Running since deployment`")
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'status':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-status <@user>")
                msg = await message.channel.send(f"> **{target.name}'s status:** `{target.status}`")
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'about':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-about <@user>")
                if hasattr(target, 'bio'):
                    msg = await message.channel.send(f"> **{target.name}'s bio:** `{target.bio if target.bio else 'None'}`")
                    asyncio.create_task(self.auto_delete(msg, 60))
                    await success_delete()

            elif cmd == 'connections':
                target = await self.resolve_user(message, rest_args[0] if rest_args else None)
                if not target:
                    return await usage_error("-connections <@user>")
                try:
                    conns = await target.connections()
                    if conns:
                        msg = await message.channel.send(f"> **{target.name} has** `{len(conns)}` **connections**")
                    else:
                        msg = await message.channel.send(f"> **{target.name} has no connections**")
                    asyncio.create_task(self.auto_delete(msg, 60))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to fetch connections`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            elif cmd == 'guilds':
                guilds = [g.name for g in self.guilds]
                msg = await message.channel.send(f"> **Servers:** `{len(guilds)}`\n> `{', '.join(guilds)[:1000]}`")
                asyncio.create_task(self.auto_delete(msg, 60))
                await success_delete()

            elif cmd == 'blocked':
                try:
                    blocked = await self.fetch_blocked_users()
                    msg = await message.channel.send(f"> **Blocked:** `{len(blocked)} users`")
                    asyncio.create_task(self.auto_delete(msg, 60))
                    await success_delete()
                except Exception:
                    msg = await message.channel.send("> **Error:** `Failed to fetch blocked users`")
                    asyncio.create_task(self.auto_delete(msg, 5))

            # --- RPC ---
            elif cmd == 'rpc':
                if not rest_args:
                    return await usage_error("-rpc <playing/watching/listening/streaming/image> <text/url>")
                rtype = rest_args[0].lower()
                text = rest_args[1] if len(rest_args) > 1 else ""
                
                if rtype in ['playing', 'watching', 'listening']:
                    if not text:
                        return await usage_error(f"-rpc {rtype} <text>")
                    act = discord.Activity(type=getattr(discord.ActivityType, rtype), name=text)
                    self.current_rpc = act
                    await self.change_presence(activity=act)
                    msg = await message.channel.send(f"> **RPC:** `{rtype}` | `{text}`")
                    asyncio.create_task(self.auto_delete(msg, 300)) # 5 mins
                    await success_delete()
                
                elif rtype == 'streaming':
                    if len(rest_args) < 3:
                        return await usage_error("-rpc streaming <text> <url>")
                    url = rest_args[2]
                    act = discord.Streaming(name=text, url=url)
                    self.current_rpc = act
                    await self.change_presence(activity=act)
                    msg = await message.channel.send(f"> **RPC:** `streaming` | `{text}`")
                    asyncio.create_task(self.auto_delete(msg, 300))
                    await success_delete()

                elif rtype == 'image':
                    if not rest_args[1:]:
                        return await usage_error("-rpc image <url>")
                    img_url = rest_args[1]
                    
                    if self.current_rpc:
                        self.current_rpc.assets = {'large_image': img_url}
                        await self.change_presence(activity=self.current_rpc)
                        msg = await message.channel.send("> **RPC:** `Image added to current RPC`")
                    else:
                        act = discord.Activity(type=discord.ActivityType.playing, name="374 SelfBot", assets={'large_image': img_url})
                        self.current_rpc = act
                        await self.change_presence(activity=act)
                        msg = await message.channel.send("> **RPC:** `New RPC created with image`")
                    asyncio.create_task(self.auto_delete(msg, 300))
                    await success_delete()

            elif cmd == 'clearrpc':
                self.current_rpc = None
                await self.change_presence(activity=None)
                msg = await message.channel.send("> **RPC:** `Cleared`")
                asyncio.create_task(self.auto_delete(msg, 300))
                await success_delete()

        except Exception as e:
            msg = await message.channel.send(f"> **Error:** `{str(e)}`")
            asyncio.create_task(self.auto_delete(msg, 5))

def run_all_clients():
    clients = [SafeSelfBot(token_index=i) for i in range(len(TOKENS))]
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def start_all():
        tasks = [c.start(t) for c, t in zip(clients, TOKENS)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                print(f"[Client {i + 1}] Crashed: {r}")

    try:
        loop.run_until_complete(start_all())
    except KeyboardInterrupt:
        print("Shutting down all clients...")
    finally:
        for c in clients:
            if not c.is_closed():
                loop.run_until_complete(c.close())
        loop.close()

if __name__ == "__main__":
    run_all_clients()