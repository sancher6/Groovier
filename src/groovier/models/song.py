import re

# Thumbnails look like https://i.ytimg.com/vi/<id>/... or /vi_webp/<id>/...
_THUMBNAIL_VIDEO_ID = re.compile(r'ytimg\.com/vi(?:_webp)?/([\w-]{11})/')


def video_id_from_thumbnail(thumbnail):
    match = _THUMBNAIL_VIDEO_ID.search(thumbnail or '')
    return match.group(1) if match else None


class Song:
    def __init__(self, url, title, duration, thumbnail, requester, video_id=None):
        self.url = url
        self.title = title
        self.duration = duration
        self.thumbnail = thumbnail
        self.requester = requester
        # YouTube video ID, used by autoplay to find related tracks
        self.video_id = video_id

    def to_dict(self):
        return {
            'url': self.url,
            'title': self.title,
            'duration': self.duration,
            'thumbnail': self.thumbnail,
            'requester': self.requester,
            'video_id': self.video_id,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            data['url'],
            data['title'],
            data['duration'],
            data['thumbnail'],
            data['requester'],
            # Older saved playlists don't store the video ID, so recover it from the thumbnail
            data.get('video_id') or video_id_from_thumbnail(data.get('thumbnail')),
        )

    def copy(self):
        return Song.from_dict(self.to_dict())

    @property
    def source_query(self):
        """A lasting way to find this song again (the stream URL in self.url expires)."""
        if self.video_id:
            return f"https://www.youtube.com/watch?v={self.video_id}"
        return f"ytsearch1:{self.title}"
