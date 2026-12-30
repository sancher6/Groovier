"""Read track lists from Spotify links. Spotify doesn't allow streaming its audio,
so the bot plays each track by finding it on YouTube (see MusicPlayer.refresh_stream_url).
"""
import os
import re
import asyncio

import spotipy
from spotipy.oauth2 import SpotifyClientCredentials, SpotifyOauthError

# https://open.spotify.com/playlist/<id>, .../intl-de/album/<id>, spotify:track:<id>
_SPOTIFY_LINK = re.compile(
    r'^(?:https?://open\.spotify\.com/(?:intl-[\w-]+/)?(?P<kind>track|album|playlist)/(?P<id>[A-Za-z0-9]+)'
    r'|spotify:(?P<kind2>track|album|playlist):(?P<id2>[A-Za-z0-9]+))'
)


class SpotifyError(Exception):
    """A Spotify problem with a message that can be shown to users as is."""


def parse_spotify_link(text):
    """Return (kind, id) for a Spotify track, album or playlist link, or None if text isn't one."""
    match = _SPOTIFY_LINK.match((text or '').strip().strip('<>'))
    if not match:
        return None
    return match.group('kind') or match.group('kind2'), match.group('id') or match.group('id2')


def is_spotify_link(text):
    return parse_spotify_link(text) is not None


def _track_info(track):
    """Turn a Spotify track object into the details needed to find it on YouTube."""
    if not track or track.get('type', 'track') != 'track' or not track.get('id'):
        return None  # episodes, local files and removed tracks can't be matched
    artists = ', '.join(artist['name'] for artist in track.get('artists', []) if artist.get('name'))
    images = (track.get('album') or {}).get('images') or []
    return {
        'spotify_id': track['id'],
        'title': f"{artists} - {track['name']}" if artists else track['name'],
        'duration': round((track.get('duration_ms') or 0) / 1000),
        'thumbnail': images[0]['url'] if images else '',
    }


class SpotifyClient:
    def __init__(self):
        self._client = None

    @property
    def configured(self):
        return bool(os.getenv('SPOTIFY_CLIENT_ID') and os.getenv('SPOTIFY_CLIENT_SECRET'))

    def _api(self):
        if not self.configured:
            raise SpotifyError(
                "Spotify isn't set up on this bot: add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to its .env."
            )
        if self._client is None:
            # Passed in directly: spotipy itself only looks for SPOTIPY_CLIENT_ID / SPOTIPY_CLIENT_SECRET
            self._client = spotipy.Spotify(
                auth_manager=SpotifyClientCredentials(
                    client_id=os.getenv('SPOTIFY_CLIENT_ID'),
                    client_secret=os.getenv('SPOTIFY_CLIENT_SECRET'),
                    cache_handler=spotipy.MemoryCacheHandler(),
                ),
                requests_timeout=15,
                retries=3,
            )
        return self._client

    def _paged(self, page):
        """Yield every item of a paged Spotify result."""
        api = self._api()
        while page:
            yield from page.get('items') or []
            page = api.next(page) if page.get('next') else None

    def _fetch(self, link):
        parsed = parse_spotify_link(link)
        if not parsed:
            raise SpotifyError("That isn't a Spotify track, album or playlist link.")
        kind, spotify_id = parsed
        api = self._api()

        if kind == 'track':
            track = api.track(spotify_id)
            return track['name'], [info for info in [_track_info(track)] if info]

        if kind == 'album':
            album = api.album(spotify_id)
            images = album.get('images') or []
            tracks = []
            for track in self._paged(api.album_tracks(spotify_id, limit=50)):
                # Album track objects don't include the album, so add it for the cover art
                track['album'] = {'images': images}
                tracks.append(_track_info(track))
            return album['name'], [info for info in tracks if info]

        name = api.playlist(spotify_id, fields='name').get('name', 'Spotify playlist')
        tracks = []
        for entry in self._paged(api.playlist_items(spotify_id, limit=100, additional_types=('track',))):
            # Newer API responses call the track 'item', older ones 'track'
            tracks.append(_track_info(entry.get('item') or entry.get('track')))
        return name, [info for info in tracks if info]

    async def fetch_tracks(self, link):
        """Return (name, tracks) for a Spotify link. Each track is a dict with
        spotify_id, title ("Artist - Song"), duration (seconds) and thumbnail."""
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, self._fetch, link)
        except spotipy.SpotifyException as e:
            if e.http_status == 404:
                raise SpotifyError(
                    "Spotify couldn't find that. Private playlists and Spotify's own playlists "
                    "(Discover Weekly, Daily Mixes, editorial playlists) can't be read by bots."
                ) from e
            print(f"Spotify error: {e}")
            raise SpotifyError("Spotify returned an error. Try again in a moment.") from e
        except SpotifyOauthError as e:
            print(f"Spotify login error: {e}")
            raise SpotifyError("Spotify rejected the bot's SPOTIFY_CLIENT_ID or SPOTIFY_CLIENT_SECRET.") from e
        except SpotifyError:
            raise
        except Exception as e:
            print(f"Spotify error: {e}")
            raise SpotifyError("Couldn't reach Spotify. Try again in a moment.") from e
