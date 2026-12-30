import os
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
# Configuration
# In Docker the bot and web app run in separate containers, so these must point
# at a volume both containers mount (see docker-compose.yml). Locally they
# default to the project root.
PLAYLISTS_FILE = Path(os.getenv('PLAYLISTS_FILE', ROOT_DIR / 'playlists.json'))
QUEUE_FILE = Path(os.getenv('QUEUE_FILE', ROOT_DIR / 'current_queue.json'))
# Which YouTube video each Spotify track matched, so it's only searched for once
SPOTIFY_MATCHES_FILE = Path(os.getenv('SPOTIFY_MATCHES_FILE', PLAYLISTS_FILE.parent / 'spotify_matches.json'))

# Spotify
MAX_SPOTIFY_TRACKS = 500       # most tracks queued from one Spotify link
YOUTUBE_MATCH_CANDIDATES = 5   # YouTube results compared when finding a Spotify track
# Words in a YouTube title that usually mean a different version of the song,
# unless the Spotify title has them too
YOUTUBE_MATCH_AVOID = ('live', 'cover', 'karaoke', 'instrumental', 'remix', 'nightcore',
                       'sped up', 'slowed', '8d', 'reverb', '1 hour', 'lyrics video', 'reaction')

# Autoplay
AUTOPLAY_CANDIDATES = 25    # how many related tracks to look through
AUTOPLAY_HISTORY_SIZE = 50  # recently played songs autoplay won't repeat

# Get a new stream URL if the stored one expires within the song's length plus this many seconds
STREAM_URL_EXPIRY_MARGIN = 300

# YT-DLP options
YTDL_FORMAT_OPTIONS = {
    'format': 'bestaudio/best',
    'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
    'restrictfilenames': True,
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': False,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0',
    'extract_flat': False,
}
FFMPEG_OPTIONS = {
    'before_options': '-loglevel debug -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn'
}