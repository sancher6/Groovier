# Groovier

A Discord music bot with queue management, saved playlists, smart autoplay, and a live web page showing what's playing.

## Features

- Play songs from YouTube by URL or search
- Play Spotify tracks, albums and playlists, and save Spotify playlists that stay in sync
- A queue you can page through, reorder, shuffle and trim
- Saved playlists
- **Smart autoplay**: when the queue runs out, Groovier keeps playing similar songs
- **Idle disconnect**: leaves the voice channel after 10 minutes with nothing playing
- **Web interface**: a live view of the current song, the queue and saved playlists that refreshes every 5 seconds

## Commands

The command prefix is `-`. Run `-help` in Discord to see all commands by category, or `-help <command>` (like `-help play`) for how to use one, with examples.

Each command's help text lives in its `@bot.command(...)` decorator in [`discord_music_bot.py`](src/groovier/scripts/discord_music_bot.py): `brief` for the `-help` list, `usage` and `help` for its own page, and `extras` for its category and examples. [`help_command.py`](src/groovier/scripts/help_command.py) sets the categories and the order commands are listed in.

### Playback

| Command | Short | Description |
|---|---|---|
| `-join` | | Join your voice channel |
| `-leave` | | Leave the voice channel and clear the queue |
| `-play <song or URL>` | `-p` | Play a song, or add it to the queue if something is already playing. Takes a search, a YouTube URL, or a Spotify track, album or playlist link |
| `-pause` | | Pause the current song |
| `-resume` | | Resume the paused song |
| `-next` | `-n` | Skip the current song |
| `-nowplaying` | `-current` | Show the current song |
| `-autoplay` | `-ap` | Turn autoplay on or off |

### Queue

| Command | Short | Description |
|---|---|---|
| `-queue` | `-q` | Show the queue. React with ⬅️ ➡️ to change pages |
| `-remove <position>` | `-r` | Remove the song at that position |
| `-move <from> <to>` | `-mv` | Move a song to a new position, e.g. `-mv 15 1` |
| `-shuffle` | `-s` | Shuffle the upcoming songs |
| `-clear` | | Clear the queue |

Positions are the numbers shown in `-queue`, starting at 1.

### Playlists

| Command | Description |
|---|---|
| `-playlist_save <name>` | Save the current song and queue as a playlist |
| `-playlist_save <name> <spotify link>` | Save a link to a Spotify playlist or album. Leave out the name to use Spotify's |
| `-playlist_load <name>` | Add a saved playlist to the queue |
| `-playlist_list` | List saved playlists |
| `-playlist_delete <name>` | Delete a saved playlist |

Playlist names ignore capital letters.

### Spotify

Spotify doesn't let bots stream its music, so Groovier reads the track list from Spotify and plays each song from YouTube. It searches for "artist - song" when a song is about to play, and picks the result closest in length to the Spotify track, avoiding live versions, covers and remixes. Each match is remembered, so a song is only searched for once.

The easiest way to keep a playlist is to build it in Spotify and save its link with `-playlist_save roadtrip <spotify link>`. Each `-playlist_load roadtrip` reads the playlist from Spotify again, so songs you add or remove in Spotify show up automatically.

- The playlist must be **public**. Spotify's own playlists (Discover Weekly, Daily Mixes, editorial playlists) can't be read by bots.
- At most 500 songs are queued from one link (`MAX_SPOTIFY_TRACKS` in [`src/groovier/constants.py`](src/groovier/constants.py)).
- If a song plays the wrong version, the YouTube search matched a different upload.

### Autoplay

When autoplay is on and the queue runs out, Groovier queues a song similar to the last one played, using YouTube's auto-generated "Mix" for that song. Autoplay songs show up as requested by "🤖 Autoplay".

- It won't repeat any of the last 50 songs played.
- It stops when no one is left in the voice channel, so the idle disconnect still applies.
- Songs you queue yourself always take priority.
- Autoplay is off when the bot starts. Run `-autoplay` to turn it on.

You can change how many related songs it looks through and how many recent songs it avoids with `AUTOPLAY_CANDIDATES` and `AUTOPLAY_HISTORY_SIZE` in [`src/groovier/constants.py`](src/groovier/constants.py).

## Setup

### Prerequisites

- **Python 3.11+** and [**uv**](https://docs.astral.sh/uv/)
- **FFmpeg**, available on your `PATH`
- **A Discord bot token** from the [Discord Developer Portal](https://discord.com/developers/applications)

### Create the Discord bot

1. In the Developer Portal, create an application and add a bot.
2. Under **Bot → Privileged Gateway Intents**, turn on **Message Content Intent**.
3. Invite the bot with these permissions: **Send Messages**, **Embed Links**, **Add Reactions**, **Read Message History**, **Connect**, **Speak**, and **Manage Messages**.

   Manage Messages lets the bot remove a user's ⬅️ ➡️ reaction after it changes the queue page, so the arrow can be clicked again. Without it, users have to remove their reaction and add it again to change pages.

### Configure

Create `src/groovier/scripts/.env` containing your token:

```env
DISCORD_TOKEN=your-bot-token
SPOTIFY_CLIENT_ID=your-spotify-client-id
SPOTIFY_CLIENT_SECRET=your-spotify-client-secret
```

The Spotify settings are optional; without them, Spotify links get an error and everything else works. To get them, log in to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard), create an app (any redirect URI, e.g. `http://127.0.0.1:8888/callback`, and select **Web API**), and copy the app's client ID and client secret from its settings.

### Run locally

```bash
uv sync
uv run local   # Discord bot
uv run web     # web interface, in a second terminal
```

The web interface runs at `http://localhost:5000`.

## Running with Docker

The image runs either the bot or the web app depending on its command (`local` or `web`), so you run two containers from the same image.

The bot writes the queue and playlists to files, and the web app reads them. **Both containers must mount the same volume for those files**, otherwise the web page never shows what the bot is playing. Set the file locations with the `QUEUE_FILE` and `PLAYLISTS_FILE` environment variables:

```yaml
services:
  groovier-bot:
    image: ghcr.io/richbustamante/groovier:latest
    command: local
    restart: unless-stopped
    env_file:
      - .env            # contains DISCORD_TOKEN
    volumes:
      - groovier_data:/data
    environment:
      - QUEUE_FILE=/data/current_queue.json
      - PLAYLISTS_FILE=/data/playlists.json

  groovier-web:
    image: ghcr.io/richbustamante/groovier:latest
    command: web
    restart: unless-stopped
    ports:
      - 5000:5000
    volumes:
      - groovier_data:/data
    environment:
      - QUEUE_FILE=/data/current_queue.json
      - PLAYLISTS_FILE=/data/playlists.json

volumes:
  groovier_data:
```

Mount the volume at `/data` (or any folder other than `/app`). `/app` holds the code, and a volume mounted there would keep running the old code after you pull a new image.

To build and publish the image yourself:

```bash
docker build -t ghcr.io/<your-user>/groovier:latest .
docker push ghcr.io/<your-user>/groovier:latest
```

## Sharing the web interface with Cloudflare Tunnel

Cloudflare Tunnel lets your server members open the web page without exposing a port on your network.

1. Install `cloudflared` ([downloads](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)). On Windows, run `winget install --id Cloudflare.cloudflared`.
2. For a quick temporary URL, run:

   ```bash
   cloudflared tunnel --url http://localhost:5000
   ```

3. For a permanent hostname, create a tunnel in the Cloudflare Zero Trust dashboard and point it at the web app. Use `http://localhost:5000` for a local run, or the host and port of the `groovier-web` container for Docker.

Share the URL with your server so members can see what's playing.

## Project structure

```
Groovier/
├── src/groovier/
│   ├── constants.py              # File paths, autoplay, yt-dlp and FFmpeg settings
│   ├── models/
│   │   ├── music_player.py       # Queue, playback, autoplay and idle disconnect
│   │   ├── song.py               # Song model
│   │   └── spotify.py            # Reads Spotify track lists
│   └── scripts/
│       ├── discord_music_bot.py  # Discord bot and commands (`uv run local`)
│       ├── web_app.py            # Flask web app (`uv run web`)
│       └── templates/index.html  # Web interface
├── Dockerfile
├── docker-compose.yml
└── pyproject.toml
```

`playlists.json`, `current_queue.json` and `spotify_matches.json` are created automatically, in the project root by default or wherever `PLAYLISTS_FILE`, `QUEUE_FILE` and `SPOTIFY_MATCHES_FILE` point. `spotify_matches.json` goes next to `playlists.json` unless you set its own location.
