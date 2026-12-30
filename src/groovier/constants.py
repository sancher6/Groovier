import os
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
# Configuration
# In Docker the bot and web app run in separate containers, so these must point
# at a volume both containers mount (see docker-compose.yml). Locally they
# default to the project root.
PLAYLISTS_FILE = Path(os.getenv('PLAYLISTS_FILE', ROOT_DIR / 'playlists.json'))
QUEUE_FILE = Path(os.getenv('QUEUE_FILE', ROOT_DIR / 'current_queue.json'))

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