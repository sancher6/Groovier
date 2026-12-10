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
            data.get('video_id'),  # older saved playlists don't have this
        )
