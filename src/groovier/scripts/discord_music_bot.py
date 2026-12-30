import asyncio
import discord
import os
import traceback

from discord.ext import commands
from discord.ext.commands.errors import (
    MissingPermissions,
    CommandNotFound,
    ExpectedClosingQuoteError,
    UserInputError,
)

from dotenv import load_dotenv

from groovier.models.music_player import MusicPlayer
from groovier.models.song import Song
from groovier.models.spotify import SpotifyError, is_spotify_link
from groovier.scripts.help_command import GroovierHelp
from groovier.constants import *

# Bot setup
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
bot = commands.Bot(command_prefix='-', intents=intents, help_command=GroovierHelp())

# Categories for -help (see help_command.py)
CATEGORY_PLAYBACK = "🎵 Playback"
CATEGORY_QUEUE = "📜 Queue"
CATEGORY_PLAYLISTS = "💾 Playlists"
CATEGORY_VOICE = "🔊 Voice"


# Global player instance
player = MusicPlayer(bot)


#####################################################################################################################################
# Events
#####################################################################################################################################

@bot.event
async def on_ready():
    print(f'{bot.user} has connected to Discord!')
    await bot.change_presence(activity=discord.Game(name="with your mind! Use -help"))
    player.save_queue_state()
    if player.idle_task is None:
        player.idle_task = asyncio.create_task(
            player.idle_disconnect()
        )    

@bot.event
async def on_error(event, *args, **kwargs):
    # discord.py calls this from inside an except block; the actual exception
    # is in sys.exc_info(), not in args (args are the event's arguments).
    print(f"Unhandled exception in event '{event}':")
    traceback.print_exc()

@bot.event
async def on_command_error(ctx, error):
    if ctx.cog is not None:
        # Errors coming from cogs
        print(f"Received cog exception: {error}")
        raise error.original

    if isinstance(error, MissingPermissions):
        # Handle missing permissions
        await ctx.channel.send("Permission denied.")
    elif isinstance(error, CommandNotFound):
        await ctx.channel.send("I don't know that command. Type `-help` to see them all.")
    elif isinstance(error, ExpectedClosingQuoteError):
        await ctx.channel.send("A quote mark (\") isn't closed. Close it, or leave the quotes out.")
    elif isinstance(error, UserInputError):
        # Bad or missing arguments, e.g. `-mv abc 2` or `-r` with a non-number
        name = ctx.command.qualified_name
        usage = f"-{name} {ctx.command.signature}".strip()
        await ctx.channel.send(f"That's not quite right. Usage: `{usage}`. Type `-help {name}` for examples.")
    else:
        await ctx.channel.send("Something went wrong...")
        # Not every error wraps an original exception, so fall back to the error itself
        raise getattr(error, "original", error)

#####################################################################################################################################
# Core Commands
#####################################################################################################################################

@bot.command(
    name='leave',
    brief='Leave the voice channel and clear the queue',
    help=(
        'Disconnects the bot from voice and clears the queue. Saved playlists are kept.'
    ),
    extras={'category': CATEGORY_VOICE, 'examples': ['-leave']},
)
async def leave(ctx):
    if player.voice_client:
        await player.voice_client.disconnect()
        player.voice_client = None
        player.queue.clear()
        player.current_song = None
        player.is_playing = False
        player.is_paused = False
        player.save_queue_state()
        await ctx.send("Disconnected from voice channel!")
    else:
        await ctx.send("I'm not in a voice channel!")

@bot.command(
    name='join',
    brief='Join your voice channel',
    help=(
        "Brings the bot into the voice channel you're in, or moves it there if it's in another one.\n"
        'You rarely need this: `-play` and `-playlist_load` join automatically.'
    ),
    extras={'category': CATEGORY_VOICE, 'examples': ['-join']},
)
async def join(ctx):
    if not ctx.author.voice:
        await ctx.send("You need to be in a voice channel to use this command!")
        return
    
    channel = ctx.author.voice.channel
    if player.voice_client and player.voice_client.is_connected():
        await player.voice_client.move_to(channel)
    else:
        player.voice_client = await channel.connect()
    
    await ctx.send(f"Joined {channel.name}!")        

#####################################################################################################################################
# Basic Commands
#####################################################################################################################################


async def queue_spotify(ctx, link):
    """Queue every track of a Spotify track, album or playlist link. Returns False if that failed."""
    await ctx.send("🔍 Reading Spotify link...")
    try:
        name, tracks = await player.spotify.fetch_tracks(link)
    except SpotifyError as e:
        await ctx.send(f"❌ {e}")
        return False

    if not tracks:
        await ctx.send(f"❌ **{name}** has no tracks that can be played.")
        return False

    skipped = max(0, len(tracks) - MAX_SPOTIFY_TRACKS)
    songs = player.songs_from_spotify(tracks[:MAX_SPOTIFY_TRACKS], str(ctx.author))
    player.queue.extend(songs)
    player.save_queue_state()

    if len(songs) == 1:
        await ctx.send(f"✅ Added to queue: **{songs[0].title}** (Position: {len(player.queue)})")
    else:
        note = f" (only the first {MAX_SPOTIFY_TRACKS}; {skipped} more were left out)" if skipped else ""
        await ctx.send(f"✅ Added {len(songs)} songs from **{name}**{note}")

    if not player.is_playing:
        await player.play_next()
    return True


@bot.command(
    name='play',
    aliases=['p'],
    brief='Play a song, or add it to the queue',
    usage='<song name or link>',
    help=(
        "Plays a song right away, or adds it to the end of the queue if something is already playing. Joins your voice channel if the bot isn't in one.\n\n"
        'You can give it:\n'
        '• **A search**: the first YouTube result is played\n'
        '• **A YouTube link**\n'
        '• **A Spotify track, album or playlist link**: every song is added (up to 500). Songs are played from YouTube, and the playlist must be public.'
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-play never gonna give you up', '-p https://www.youtube.com/watch?v=dQw4w9WgXcQ', '-play https://open.spotify.com/playlist/...']},
)
async def play(ctx, *, query):
    if not ctx.author.voice:
        await ctx.send("You need to be in a voice channel!")
        return
    
    if not player.voice_client:
        await join(ctx)

    if is_spotify_link(query):
        await queue_spotify(ctx, query)
        return
    
    await ctx.send(f"🔍 Searching for: {query}")
    
    result = await player.search_song(query)
    if not result:
        await ctx.send("❌ Could not find that song!")
        return
    
    song_url, title, duration, thumbnail, video_id = result
    song = Song(song_url, title, duration, thumbnail, str(ctx.author), video_id)
    
    await player.add_to_queue(song)
    
    if player.is_playing:
        await ctx.send(f"✅ Added to queue: **{title}** (Position: {len(player.queue)})")
    else:
        await ctx.send(f"▶️ Now playing: **{title}**")


@bot.command(
    name='pause',
    brief='Pause the current song',
    help=(
        'Pauses the song. Use `-resume` to carry on from the same spot.'
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-pause']},
)
async def pause(ctx):
    if player.voice_client and player.voice_client.is_playing():
        player.voice_client.pause()
        player.is_paused = True
        player.save_queue_state()
        await ctx.send("⏸️ Paused")
    else:
        await ctx.send("Nothing is playing right now!")


@bot.command(
    name='resume',
    brief='Resume a paused song',
    help=(
        'Carries on playing a song paused with `-pause`.'
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-resume']},
)
async def resume(ctx):
    if player.voice_client and player.voice_client.is_paused():
        player.voice_client.resume()
        player.is_paused = False
        player.save_queue_state()
        await ctx.send("▶️ Resumed")
    else:
        await ctx.send("Nothing is paused!")

@bot.command(
    name='remove',
    aliases=['r'],
    brief='Remove a song from the queue',
    usage='<position>',
    help=(
        'Takes one song out of the queue. Use the position number shown by `-queue`, starting at 1.\n'
        "To skip the song that's playing now, use `-next` instead."
    ),
    extras={'category': CATEGORY_QUEUE, 'examples': ['-remove 3', '-r 1']},
)
async def remove(ctx, index: int = None):
    """Remove a song from the queue by index."""
    if index is None:
        await ctx.send("Usage: `-r <index>`")
        return

    removed_song = player.remove_from_queue(index-1)

    if removed_song is None:
        await ctx.send(
            f"Invalid queue index. Queue contains {len(player.queue)} songs."
        )
        return

    await ctx.send(f"Removed **{removed_song.title}** from the queue.")


@bot.command(
    name='autoplay',
    aliases=['ap'],
    brief='Keep playing similar songs when the queue runs out',
    help=(
        "Turns autoplay on or off. While it's on and the queue runs out, the bot keeps playing songs similar to the last one, using YouTube's Mix for it.\n\n"
        "• It won't repeat any of the last 50 songs\n"
        '• It stops when no one is left in the voice channel\n'
        '• Songs you queue always play first\n'
        'Autoplay is off whenever the bot restarts.'
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-autoplay', '-ap']},
)
async def autoplay(ctx):
    player.autoplay = not player.autoplay
    player.save_queue_state()

    if player.autoplay:
        await ctx.send("🤖 Autoplay **enabled**: I'll queue similar songs when the queue runs out.")
        # If the bot is already sitting idle in a channel, start right away from the last song
        if player.voice_client and not player.is_playing and len(player.queue) == 0 and player.history:
            await player.autoplay_next(player.history[-1])
    else:
        await ctx.send("⏹️ Autoplay **disabled**.")


@bot.command(
    name='shuffle',
    aliases=['s'],
    brief='Shuffle the queue',
    help=(
        "Puts the songs in the queue in a random order. The song playing now isn't affected."
    ),
    extras={'category': CATEGORY_QUEUE, 'examples': ['-shuffle', '-s']},
)
async def shuffle(ctx):
    if len(player.queue) < 2:
        await ctx.send("Need at least 2 songs in the queue to shuffle!")
        return

    count = player.shuffle_queue()
    await ctx.send(f"🔀 Shuffled {count} songs in the queue!")


@bot.command(
    name='move',
    aliases=['mv'],
    brief='Move a song to another spot in the queue',
    usage='<from> <to>',
    help=(
        'Moves the song at one position to another, using the position numbers shown by `-queue` (starting at 1).\n'
        '`-move 5 1` makes song 5 play next.'
    ),
    extras={'category': CATEGORY_QUEUE, 'examples': ['-move 5 1', '-mv 2 4']},
)
async def move(ctx, from_index: int = None, to_index: int = None):
    """Move a song in the queue from one position to another (1-indexed, as shown in -q)."""
    if from_index is None or to_index is None:
        await ctx.send("Usage: `-mv <from> <to>`")
        return

    moved_song = player.move_in_queue(from_index - 1, to_index - 1)

    if moved_song is None:
        await ctx.send(
            f"Invalid queue index. Queue contains {len(player.queue)} songs."
        )
        return

    await ctx.send(f"Moved **{moved_song.title}** to position {to_index}.")


@bot.command(
    name='next',
    aliases=['n'],
    brief='Skip to the next song',
    help=(
        "Stops the song that's playing and plays the next one in the queue."
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-next', '-n']},
)
async def skip(ctx):
    if player.voice_client and player.voice_client.is_playing():
        player.voice_client.stop()
        await ctx.send("⏭️ Skipped")
    else:
        await ctx.send("Nothing is playing right now!")


QUEUE_PAGE_SIZE = 10
QUEUE_PAGE_TIMEOUT = 120  # seconds the arrows stay active after the last use
PREV_EMOJI = "⬅️"
NEXT_EMOJI = "➡️"


def queue_page_count():
    return max(1, -(-len(player.queue) // QUEUE_PAGE_SIZE))  # ceiling division


def build_queue_embed(page):
    """Build the queue embed for a 0-indexed page."""
    embed = discord.Embed(title="🎵 Music Queue", color=discord.Color.blue())

    if player.current_song:
        status = "⏸️ Paused" if player.is_paused else "▶️ Playing"
        embed.add_field(
            name=f"{status} Now",
            value=f"**{player.current_song.title}**\nRequested by: {player.current_song.requester}",
            inline=False
        )

    songs = list(player.queue)
    if songs:
        start = page * QUEUE_PAGE_SIZE
        queue_text = "\n".join(
            f"{i + 1}. **{song.title}** - {song.requester}"
            for i, song in enumerate(songs[start:start + QUEUE_PAGE_SIZE], start=start)
        )
        embed.add_field(name="Up Next", value=queue_text, inline=False)
    elif not player.current_song:
        embed.description = "The queue is empty!"

    embed.set_footer(text=f"Page {page + 1}/{queue_page_count()} • {len(songs)} songs in queue")
    return embed


@bot.command(
    name='queue',
    aliases=['q'],
    brief="Show what's playing and what's next",
    help=(
        'Shows the song playing now and the songs coming up, 10 per page, with their position numbers. Click ⬅️ and ➡️ under the message to change pages.\n'
        'Use the position numbers with `-remove` and `-move`.'
    ),
    extras={'category': CATEGORY_QUEUE, 'examples': ['-queue', '-q']},
)
async def show_queue(ctx):
    if not player.current_song and len(player.queue) == 0:
        await ctx.send("The queue is empty!")
        return

    page = 0
    message = await ctx.send(embed=build_queue_embed(page))

    if queue_page_count() <= 1:
        return

    await message.add_reaction(PREV_EMOJI)
    await message.add_reaction(NEXT_EMOJI)

    def check(reaction, user):
        return (
            reaction.message.id == message.id
            and str(reaction.emoji) in (PREV_EMOJI, NEXT_EMOJI)
            and not user.bot
        )

    while True:
        try:
            reaction, user = await bot.wait_for("reaction_add", timeout=QUEUE_PAGE_TIMEOUT, check=check)
        except asyncio.TimeoutError:
            try:
                await message.clear_reactions()
            except (discord.Forbidden, discord.HTTPException):
                pass
            break

        # The queue may have changed since the message was sent, so recompute the page count
        pages = queue_page_count()
        if str(reaction.emoji) == NEXT_EMOJI:
            page = (page + 1) % pages
        else:
            page = (page - 1) % pages

        await message.edit(embed=build_queue_embed(page))

        # Remove the user's reaction so they can click the same arrow again
        # (needs the Manage Messages permission; otherwise they can un-react and react again)
        try:
            await message.remove_reaction(reaction.emoji, user)
        except (discord.Forbidden, discord.HTTPException):
            pass


@bot.command(
    name='clear',
    brief='Remove every song from the queue',
    help=(
        'Empties the queue. The song playing now keeps playing; use `-next` to stop it too.'
    ),
    extras={'category': CATEGORY_QUEUE, 'examples': ['-clear']},
)
async def clear_queue(ctx):
    player.queue.clear()
    player.save_queue_state()
    await ctx.send("🗑️ Queue cleared!")


#####################################################################################################################################
# Playlist Commands 
#####################################################################################################################################

def find_playlist_name(name):
    """Return the saved playlist name matching name (ignoring case and extra spaces), or None."""
    name = name.strip()
    if name in player.playlists:
        return name
    return next((saved for saved in player.playlists if saved.lower() == name.lower()), None)


async def save_spotify_playlist(ctx, name, link):
    """Save a link to a Spotify playlist or album, whose tracks are read from Spotify on each load."""
    try:
        spotify_name, tracks = await player.spotify.fetch_tracks(link)
    except SpotifyError as e:
        await ctx.send(f"❌ {e}")
        return

    name = find_playlist_name(name or spotify_name) or (name or spotify_name).strip()
    player.playlists[name] = {'spotify_url': link.strip('<>'), 'spotify_name': spotify_name}
    player.save_playlists()
    await ctx.send(
        f"💾 Saved **{name}**, linked to Spotify's **{spotify_name}** ({len(tracks)} songs right now). "
        "Changes made in Spotify will show up each time it's loaded."
    )


@bot.command(
    name='playlist_save',
    brief='Save the queue, or a Spotify playlist, by name',
    usage='<name> [spotify link]',
    help=(
        'Two ways to save a playlist:\n\n'
        "**Save what's playing:** `-playlist_save <name>` saves the current song and the whole queue.\n\n"
        "**Link a Spotify playlist:** `-playlist_save <name> <spotify link>` saves the link. The songs are read from Spotify each time you load it, so changes made in Spotify show up automatically. Leave out the name to use the playlist's Spotify name. The playlist must be public.\n\n"
        "Saving with a name that's already used replaces that playlist."
    ),
    extras={'category': CATEGORY_PLAYLISTS, 'examples': ['-playlist_save chill', '-playlist_save road trip https://open.spotify.com/playlist/...', '-playlist_save https://open.spotify.com/album/...']},
)
async def save_playlist(ctx, *, name):
    # "-playlist_save <name> <spotify link>" or just "-playlist_save <spotify link>"
    parts = name.rsplit(maxsplit=1)
    if is_spotify_link(parts[-1]):
        await save_spotify_playlist(ctx, parts[0] if len(parts) == 2 else None, parts[-1])
        return

    if not player.current_song and len(player.queue) == 0:
        await ctx.send("Nothing to save! The queue is empty.")
        return

    songs = []
    if player.current_song:
        songs.append(player.current_song)
    songs.extend(list(player.queue))

    # Overwrite an existing playlist with the same name in any letter case
    name = find_playlist_name(name) or name.strip()
    # Copies, so later changes to queued songs don't alter the saved playlist
    player.playlists[name] = [song.copy() for song in songs]
    player.save_playlists()

    await ctx.send(f"💾 Saved playlist **{name}** with {len(songs)} songs!")


@bot.command(
    name='playlist_load',
    brief='Add a saved playlist to the queue',
    usage='<name>',
    help=(
        "Adds every song of a saved playlist to the end of the queue, and starts playing if nothing is. Joins your voice channel if the bot isn't in one.\n"
        'Names ignore capital letters. Use `-playlist_list` to see the saved names.'
    ),
    extras={'category': CATEGORY_PLAYLISTS, 'examples': ['-playlist_load chill', '-playlist_load road trip']},
)
async def load_playlist(ctx, *, name):
    saved_name = find_playlist_name(name)
    if saved_name is None:
        await ctx.send(f"❌ Playlist **{name}** not found!")
        return

    if not ctx.author.voice:
        await ctx.send("You need to be in a voice channel!")
        return

    if not player.voice_client or not player.voice_client.is_connected():
        await join(ctx)

    playlist = player.playlists[saved_name]
    if isinstance(playlist, dict):
        await queue_spotify(ctx, playlist['spotify_url'])
        return

    # Copies, so playing (which may update a song's stream URL) doesn't touch the saved playlist
    songs = [song.copy() for song in playlist]
    player.queue.extend(songs)
    player.save_queue_state()

    await ctx.send(f"✅ Loaded playlist **{saved_name}** ({len(songs)} songs)")

    if not player.is_playing:
        await player.play_next()


@bot.command(
    name='playlist_list',
    brief='List saved playlists',
    help=(
        "Shows every saved playlist with its number of songs, or the Spotify playlist it's linked to."
    ),
    extras={'category': CATEGORY_PLAYLISTS, 'examples': ['-playlist_list']},
)
async def list_playlists(ctx):
    if not player.playlists:
        await ctx.send("No playlists saved yet!")
        return
    
    embed = discord.Embed(title="📚 Saved Playlists", color=discord.Color.green())
    
    for name, playlist in player.playlists.items():
        if isinstance(playlist, dict):
            value = f"🟢 Spotify: [{playlist['spotify_name']}]({playlist['spotify_url']})"
        else:
            value = f"{len(playlist)} songs"
        embed.add_field(name=name, value=value, inline=True)
    
    await ctx.send(embed=embed)


@bot.command(
    name='playlist_delete',
    brief='Delete a saved playlist',
    usage='<name>',
    help=(
        'Deletes a saved playlist from the bot. A linked Spotify playlist is only removed from the bot, not from Spotify.'
    ),
    extras={'category': CATEGORY_PLAYLISTS, 'examples': ['-playlist_delete chill']},
)
async def delete_playlist(ctx, *, name):
    saved_name = find_playlist_name(name)
    if saved_name is None:
        await ctx.send(f"❌ Playlist **{name}** not found!")
        return

    del player.playlists[saved_name]
    player.save_playlists()
    await ctx.send(f"🗑️ Deleted playlist **{saved_name}**")


@bot.command(
    name='nowplaying',
    aliases=['current'],
    brief="Show the song that's playing",
    help=(
        "Shows the current song's title, who asked for it, its cover and whether it's paused."
    ),
    extras={'category': CATEGORY_PLAYBACK, 'examples': ['-nowplaying', '-current']},
)
async def now_playing(ctx):
    if not player.current_song:
        await ctx.send("Nothing is playing right now!")
        return
    
    embed = discord.Embed(title="Now Playing", color=discord.Color.purple())
    embed.add_field(name="Title", value=player.current_song.title, inline=False)
    embed.add_field(name="Requested by", value=player.current_song.requester, inline=True)
    
    if player.current_song.thumbnail:
        embed.set_thumbnail(url=player.current_song.thumbnail)
    
    status = "⏸️ Paused" if player.is_paused else "▶️ Playing"
    embed.set_footer(text=status)
    
    await ctx.send(embed=embed)

def main(): 
    if DISCORD_TOKEN is None:
        raise ValueError("DISCORD_BOT_TOKEN variable has not been set!")    
    bot.run(DISCORD_TOKEN)


if __name__ == '__main__':
    main()
