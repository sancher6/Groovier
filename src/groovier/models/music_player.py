import json
import time
import random
import asyncio
import yt_dlp
import discord
import subprocess

from pathlib import Path
from collections import deque
from urllib.parse import urlparse, parse_qs

from groovier.constants import *
from groovier.models.song import Song
from groovier.models.spotify import SpotifyClient

ytdl = yt_dlp.YoutubeDL(YTDL_FORMAT_OPTIONS)

# Lists the entries of a YouTube Mix playlist without resolving every video
ytdl_related = yt_dlp.YoutubeDL({
    'quiet': True,
    'no_warnings': True,
    'extract_flat': 'in_playlist',
    'playlistend': AUTOPLAY_CANDIDATES,
})

# Lists YouTube search results (title, length, ID) without resolving every video
ytdl_flat_search = yt_dlp.YoutubeDL({
    'quiet': True,
    'no_warnings': True,
    'extract_flat': 'in_playlist',
})


def pick_youtube_match(song_title, duration, candidates):
    """Pick the YouTube result most likely to be the same recording as the song.

    Prefers results with a length close to the song's, then higher search rank, and
    avoids live versions, covers, remixes and the like unless the song title has those words.
    """
    wanted = song_title.lower()
    best_id, best_score = None, None
    for rank, entry in enumerate(candidates):
        video_id = (entry or {}).get('id')
        if not video_id:
            continue
        title = (entry.get('title') or '').lower()
        length = entry.get('duration')
        score = rank * 2
        if duration and length:
            score += min(abs(length - duration), 120)
        elif duration:
            score += 30  # length unknown
        score += sum(60 for word in YOUTUBE_MATCH_AVOID if word in title and word not in wanted)
        if best_score is None or score < best_score:
            best_id, best_score = video_id, score
    return best_id


def stream_url_expiring(url, duration):
    """True if a YouTube stream URL has expired, or will before the song could finish playing.

    yt-dlp gives temporary googlevideo.com URLs (about 6 hours) with the expiry time in
    the 'expire' query parameter, so songs from saved playlists or a long queue go stale.
    """
    if not url:
        return True
    expire = parse_qs(urlparse(url).query).get('expire')
    if not expire:
        return False
    try:
        expires_at = int(expire[0])
    except ValueError:
        return True
    return expires_at - time.time() < (duration or 0) + STREAM_URL_EXPIRY_MARGIN


class MusicPlayer:
    def __init__(self, bot):
        self.bot = bot
        self.queue = deque()
        self.current_song = None
        self.voice_client = None
        self.playlists = self.load_playlists()
        self.spotify = SpotifyClient()
        # Spotify track ID -> YouTube video ID
        self.youtube_matches = self.load_youtube_matches()
        self.is_playing = False
        self.is_paused = False
        self.idle_task = None
        self.idle_since = None
        self.autoplay = False
        # Recently played video IDs, so autoplay doesn't loop the same songs
        self.history = deque(maxlen=AUTOPLAY_HISTORY_SIZE)

    async def idle_disconnect(self):
        """Disconnect from voice after 10 minutes of inactivity."""
        idle_seconds = 0

        while True:
            await asyncio.sleep(30)

            if not self.voice_client or not self.voice_client.is_connected():
                idle_seconds = 0
                continue

            if self.is_playing or self.is_paused or len(self.queue) > 0:
                idle_seconds = 0
                continue

            idle_seconds += 30

            if idle_seconds >= 600:
                print("Bot has been idle for 10 minutes. Disconnecting.")
                try:
                    await self.voice_client.disconnect()
                except Exception as e:
                    print(f"Error during idle disconnect: {e}")

                self.voice_client = None
                self.queue.clear()
                self.current_song = None
                self.is_playing = False
                self.is_paused = False
                self.save_queue_state()
                idle_seconds = 0

    def load_playlists(self):
        """Load saved playlists from file.

        A playlist is either a list of Songs (saved from the queue) or a dict like
        {'spotify_url': ..., 'spotify_name': ...} for a linked Spotify playlist,
        whose tracks are read from Spotify each time it's loaded.
        """
        if Path(PLAYLISTS_FILE).exists():
            with open(PLAYLISTS_FILE, 'r') as f:
                data = json.load(f)
                # Convert song dicts back to Song objects
                for playlist_name, playlist in data.items():
                    if isinstance(playlist, list):
                        data[playlist_name] = [Song.from_dict(s) for s in playlist]
                return data
        return {}

    def save_playlists(self):
        """Save playlists to file"""
        data = {
            name: [s.to_dict() for s in playlist] if isinstance(playlist, list) else playlist
            for name, playlist in self.playlists.items()
        }
        with open(PLAYLISTS_FILE, 'w') as f:
            json.dump(data, f, indent=2)

    def load_youtube_matches(self):
        try:
            with open(SPOTIFY_MATCHES_FILE, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            print(f"Couldn't read {SPOTIFY_MATCHES_FILE}, starting with no saved matches: {e}")
            return {}

    def save_youtube_matches(self):
        try:
            with open(SPOTIFY_MATCHES_FILE, 'w') as f:
                json.dump(self.youtube_matches, f)
        except OSError as e:
            print(f"Couldn't save {SPOTIFY_MATCHES_FILE}: {e}")

    def songs_from_spotify(self, tracks, requester):
        """Turn tracks from SpotifyClient.fetch_tracks into Songs, using saved YouTube matches."""
        return [
            Song(None, track['title'], track['duration'], track['thumbnail'], requester,
                 self.youtube_matches.get(track['spotify_id']), track['spotify_id'])
            for track in tracks
        ]

    def save_queue_state(self):
        """Save current queue state for web interface"""
        queue_data = {
            'current_song': self.current_song.to_dict() if self.current_song else None,
            'queue': [s.to_dict() for s in self.queue],
            'is_playing': self.is_playing,
            'is_paused': self.is_paused,
            'autoplay': self.autoplay,
        }
        with open(QUEUE_FILE, 'w') as f:
            json.dump(queue_data, f, indent=2)

    async def search_song(self, query):
        """Search for a song and return Song object"""
        loop = asyncio.get_event_loop()
        try:
            data = await loop.run_in_executor(None, lambda: ytdl.extract_info(query, download=False))
            
            if 'entries' in data:
                # Take first result from search
                data = data['entries'][0]
            
            song_url = data['url']
            title = data['title']
            duration = data.get('duration', 0)
            thumbnail = data.get('thumbnail', '')
            video_id = data.get('id')

            return song_url, title, duration, thumbnail, video_id
        except Exception as e:
            print(f"Error searching song: {e}")
            return None

    async def find_youtube_match(self, song):
        """Search YouTube for the song by its title (\"Artist - Song\" for Spotify tracks). Returns a video ID or None."""
        query = f"ytsearch{YOUTUBE_MATCH_CANDIDATES}:{song.title}"
        loop = asyncio.get_event_loop()
        try:
            data = await loop.run_in_executor(None, lambda: ytdl_flat_search.extract_info(query, download=False))
        except Exception as e:
            print(f"Error searching YouTube for '{song.title}': {e}")
            return None
        return pick_youtube_match(song.title, song.duration, (data or {}).get('entries') or [])

    async def refresh_stream_url(self, song):
        """Make sure song has a stream URL that won't expire while it plays, finding the
        song on YouTube first if needed (Spotify tracks). Returns False if it can't be found."""
        if not stream_url_expiring(song.url, song.duration):
            return True

        matched_now = False
        if not song.video_id:
            song.video_id = await self.find_youtube_match(song)
            if not song.video_id:
                return False
            matched_now = True

        result = await self.search_song(song.watch_url)
        if not result and song.spotify_id and not matched_now:
            # The saved match may have been taken down: search again
            song.video_id = await self.find_youtube_match(song)
            matched_now = True
            result = await self.search_song(song.watch_url) if song.video_id else None
        if not result:
            return False

        song.url, _, duration, thumbnail, _ = result
        song.duration = song.duration or duration
        song.thumbnail = song.thumbnail or thumbnail
        if matched_now and song.spotify_id:
            self.youtube_matches[song.spotify_id] = song.video_id
            self.save_youtube_matches()
        return True

    def has_listeners(self):
        """True if anyone other than bots is in the bot's voice channel."""
        if not self.voice_client or not self.voice_client.channel:
            return False
        return any(not member.bot for member in self.voice_client.channel.members)

    async def find_related_song(self, last_video_id):
        """Find a track related to last_video_id using YouTube's auto-generated Mix playlist."""
        mix_url = f"https://www.youtube.com/watch?v={last_video_id}&list=RD{last_video_id}"
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(None, lambda: ytdl_related.extract_info(mix_url, download=False))

        for entry in (data or {}).get('entries') or []:
            video_id = entry.get('id') if entry else None
            if video_id and video_id != last_video_id and video_id not in self.history:
                result = await self.search_song(f"https://www.youtube.com/watch?v={video_id}")
                if result:
                    return result
        return None

    async def autoplay_next(self, last_video_id):
        """Queue and play a track similar to last_video_id when the queue has run out."""
        if not last_video_id:
            return
        if not self.voice_client or not self.voice_client.is_connected():
            return
        # Don't keep the channel busy when nobody is listening; let the idle timeout disconnect instead
        if not self.has_listeners():
            return

        try:
            result = await self.find_related_song(last_video_id)
        except Exception as e:
            print(f"Autoplay failed to find a related song: {e}")
            return

        if not result:
            print("Autoplay found no related songs.")
            return

        # Things may have changed while searching: autoplay turned off, bot left,
        # or someone queued/started a song themselves. In those cases, do nothing.
        if (
            not self.autoplay
            or not self.voice_client
            or not self.voice_client.is_connected()
            or self.voice_client.is_playing()
            or len(self.queue) > 0
        ):
            return

        song_url, title, duration, thumbnail, video_id = result
        self.queue.append(Song(song_url, title, duration, thumbnail, "🤖 Autoplay", video_id))
        await self.play_next()

    async def play_next(self):
        """Play the next song in queue"""
        if not self.voice_client or not self.voice_client.is_connected():
            # Bot left the channel; nothing to play to
            self.current_song = None
            self.is_playing = False
            self.is_paused = False
            self.save_queue_state()
            return

        if len(self.queue) > 0:
            self.current_song = self.queue.popleft()
            self.is_playing = True
            self.is_paused = False
            self.save_queue_state()

            if not await self.refresh_stream_url(self.current_song):
                print(f"Could not get a stream for '{self.current_song.title}', skipping it.")
                await self.play_next()
                return

            if self.current_song.video_id:
                self.history.append(self.current_song.video_id)

            try:
                source = discord.FFmpegPCMAudio(self.current_song.url, **FFMPEG_OPTIONS)
                self.voice_client.play(
                    source,
                    after=lambda e: asyncio.run_coroutine_threadsafe(
                        self.play_next(), self.bot.loop
                    )
                )
                self.save_queue_state()
            except Exception as e:
                print(f"Error playing song: {e}")
                await self.play_next()
        else:
            last_song = self.current_song
            self.current_song = None
            self.is_playing = False
            self.is_paused = False
            self.save_queue_state()

            if self.autoplay and last_song:
                await self.autoplay_next(last_song.video_id)

    async def add_to_queue(self, song):
        """Add a song to the queue"""
        self.queue.append(song)
        self.save_queue_state()
        
        if not self.is_playing and self.voice_client:
            await self.play_next()

    def remove_from_queue(self, index):
        """Remove a song from the queue by its index."""
        if index < 0 or index >= len(self.queue):
            return None

        queue_list = list(self.queue)
        removed_song = queue_list.pop(index)

        self.queue = deque(queue_list)
        self.save_queue_state()

        return removed_song

    def shuffle_queue(self):
        """Shuffle the upcoming songs in the queue (the current song keeps playing). Returns the number of songs shuffled."""
        queue_list = list(self.queue)
        random.shuffle(queue_list)

        self.queue = deque(queue_list)
        self.save_queue_state()

        return len(queue_list)

    def move_in_queue(self, from_index, to_index):
        """Move a song from one queue index to another (0-indexed). Returns the song, or None if an index is invalid."""
        if not (0 <= from_index < len(self.queue)) or not (0 <= to_index < len(self.queue)):
            return None

        queue_list = list(self.queue)
        song = queue_list.pop(from_index)
        queue_list.insert(to_index, song)

        self.queue = deque(queue_list)
        self.save_queue_state()

        return song