import re

# Thumbnails look like https://i.ytimg.com/vi/<id>/... or /vi_webp/<id>/...
_THUMBNAIL_VIDEO_ID = re.compile(r'ytimg\.com/vi(?:_webp)?/([\w-]{11})/')


def video_id_from_thumbnail(thumbnail):
    match = _THUMBNAIL_VIDEO_ID.search(thumbnail or '')
    return match.group(1) if match else None


class Song:
    def __init__(self, url, title, duration, thumbnail, requester, video_id=None, spotify_id=None):
        self.url = url
        self.title = title
        self.duration = duration
        self.thumbnail = thumbnail
        self.requester = requester
        # YouTube video ID, used by autoplay to find related tracks
        self.video_id = video_id
        # Set for songs from Spotify, which are found on YouTube when they're about to play
        self.spotify_id = spotify_id

    def to_dict(self):
        return {
            'url': self.url,
            'title': self.title,
            'duration': self.duration,
            'thumbnail': self.thumbnail,
            'requester': self.requester,
            'video_id': self.video_id,
            'spotify_id': self.spotify_id,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            data.get('url'),
            data['title'],
            data.get('duration', 0),
            data.get('thumbnail', ''),
            data.get('requester', ''),
            # Older saved playlists don't store the video ID, so recover it from the thumbnail
            data.get('video_id') or video_id_from_thumbnail(data.get('thumbnail')),
            data.get('spotify_id'),
        )

    def copy(self):
        return Song.from_dict(self.to_dict())

    @property
    def watch_url(self):
        """The song's YouTube page, a lasting way to get a new stream URL (self.url expires)."""
        return f"https://www.youtube.com/watch?v={self.video_id}" if self.video_id else None
