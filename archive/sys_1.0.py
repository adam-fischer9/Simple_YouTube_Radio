import yt_dlp
import vlc
import time
import sys

# --- STEP 1: FIND THE SEED VIDEO ---
def get_seed_video_id(search_query):
    print(f"Searching YouTube for '{search_query}'...")
    ydl_opts = {
        'quiet': True,
        'noplaylist': True,
        'extract_flat': True # Makes searching much faster
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        # "ytsearch1:" tells yt-dlp to find the top 1 result for our query
        info = ydl.extract_info(f"ytsearch1:{search_query}", download=False)
        return info['entries'][0]['id']

# --- STEP 2: BUILD THE MIX URL ---
def build_mix_url(video_id):
    # The magic "RD" formula we discovered!
    print(f"Seed Video ID: {video_id}")
    return f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}&start_radio=1"

# --- STEP 3: EXTRACT THE PLAYLIST ---
def get_playlist_entries(mix_url):
    print("Fetching your algorithmic Mix playlist (this takes a few seconds)...")
    ydl_opts = {
        'quiet': True,
        'extract_flat': True # Just gets the list of video IDs, doesn't download the heavy audio info yet
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(mix_url, download=False)
        return info['entries']

# --- STEP 4: THE PLAYER LOOP ---
def play_queue(entries):
    print("\n--- STARTING MIX ---")
    instance = vlc.Instance()
    player = instance.media_player_new()

    try:
        for index, entry in enumerate(entries):
            video_id = entry['id']
            title = entry.get('title', 'Unknown Title')
            
            print(f"\n[Track {index + 1}/{len(entries)}] Resolving audio stream for: {title}")
            
            # Resolve the actual audio stream URL for this specific track
            stream_opts = {'quiet': True, 'format': 'bestaudio/best'}
            with yt_dlp.YoutubeDL(stream_opts) as ydl:
                track_info = ydl.extract_info(video_id, download=False)
                audio_url = track_info.get('url')
                
                # Handle DASH formats just in case (sometimes audio and video are split)
                if not audio_url and 'requested_formats' in track_info:
                    for f in track_info['requested_formats']:
                        if f.get('acodec') != 'none':
                            audio_url = f['url']
                            break

            if not audio_url:
                print("Could not find audio stream. Skipping...")
                continue

            # Play with VLC
            print(f"▶ Now Playing: {title}")
            media = instance.media_new(audio_url)
            player.set_media(media)
            player.play()

            # Wait for the track to finish before moving to the next one
            time.sleep(2) # Give VLC a moment to buffer and start
            while True:
                state = str(player.get_state())
                if state in ["State.Ended", "State.Error", "State.Stopped"]:
                    break
                time.sleep(1) # Check the state every second
                
        print("\nMix finished!")
        
    except KeyboardInterrupt:
        print("\n\nStopping playback...")
        player.stop()
        sys.exit(0)

# --- MAIN APP ---
if __name__ == "__main__":
    print("=== Python YouTube Autoplay Radio ===")
    query = input("What kind of music should we search for? (e.g., 'synthwave', 'jazz beats'): ")
    
    try:
        # 1. Get the seed ID
        seed_id = get_seed_video_id(query)
        
        # 2. Build the RD URL
        rd_url = build_mix_url(seed_id)
        
        # 3. Get the playlist
        playlist = get_playlist_entries(rd_url)
        
        # 4. Play!
        play_queue(playlist)
        
    except Exception as e:
        print(f"An error occurred: {e}")