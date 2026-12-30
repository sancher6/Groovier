from flask import Flask, render_template, jsonify
from flask_cors import CORS
import json
from pathlib import Path
from groovier.constants import PLAYLISTS_FILE, QUEUE_FILE

app = Flask(__name__)
CORS(app)


def load_queue():
    """Load current queue state"""
    if Path(QUEUE_FILE).exists():
        with open(QUEUE_FILE, 'r') as f:
            return json.load(f)
    return {'current_song': None, 'queue': [], 'is_playing': False, 'is_paused': False}


def load_playlists():
    """Load saved playlists"""
    if Path(PLAYLISTS_FILE).exists():
        with open(PLAYLISTS_FILE, 'r') as f:
            return json.load(f)
    return {}


@app.route('/')
def index():
    # index_path = Path(__file__).resolve().parents[2] / 'index.html'
    # if index_path.is_file():
    #     return render_template(str(index_path))
    return render_template('index.html')


@app.route('/api/queue')
def get_queue():
    """API endpoint to get current queue"""
    return jsonify(load_queue())


@app.route('/api/playlists')
def get_playlists():
    """API endpoint to get all playlists"""
    playlists = load_playlists()
    # Convert to list format for easier frontend handling
    playlist_list = []
    for name, playlist in playlists.items():
        if isinstance(playlist, dict):
            # Linked Spotify playlist: its tracks are only read from Spotify when it's loaded
            playlist_list.append({
                'name': name,
                'songs': [],
                'count': None,
                'spotify_url': playlist.get('spotify_url'),
                'spotify_name': playlist.get('spotify_name'),
            })
        else:
            playlist_list.append({'name': name, 'songs': playlist, 'count': len(playlist)})
    return jsonify(playlist_list)

def main():
    # Create templates directory if it doesn't exist
    Path('templates').mkdir(exist_ok=True)
    
    # Run on all interfaces so Cloudflare Tunnel can access it
    app.run(host='0.0.0.0', port=5000, debug=True)


if __name__ == '__main__':
    main()
