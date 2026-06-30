import tkinter as tk
from tkinter import ttk, messagebox
import yt_dlp
import vlc
import threading
import queue
import time

class YouTubeRadioApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Lightweight YT Radio")
        self.root.geometry("700x500")

        # --- VLC SETUP ---
        # Initialize VLC once. We will reuse this player.
        self.instance = vlc.Instance()
        self.player = self.instance.media_player_new()
        
        # MAGIC: Tell VLC to trigger 'on_track_end' when a song finishes. 
        # This replaces the need for time.sleep() loops!
        events = self.player.event_manager()
        events.event_attach(vlc.EventType.MediaPlayerEndReached, self.on_track_end)

        # --- STATE VARIABLES ---
        self.search_results = []
        self.current_playlist = []
        self.current_index = 0
        self.is_playing = False
        
        # Thread-safe queue to pass audio URLs from background threads to VLC
        self.url_queue = queue.Queue()
        self.root.after(100, self.process_url_queue) # Check queue every 100ms

        # --- UI SETUP ---
        self.build_ui()

    def build_ui(self):
        # 1. Search Frame
        search_frame = tk.Frame(self.root, pady=10)
        search_frame.pack(fill=tk.X, padx=10)
        
        self.search_entry = tk.Entry(search_frame, width=40)
        self.search_entry.pack(side=tk.LEFT, padx=5)
        self.search_entry.bind("<Return>", lambda e: self.start_search())
        
        self.search_btn = tk.Button(search_frame, text="Search Top 10", command=self.start_search)
        self.search_btn.pack(side=tk.LEFT)
        
        self.status_label = tk.Label(search_frame, text="Ready", fg="gray")
        self.status_label.pack(side=tk.RIGHT, padx=10)

        # 2. Results List (Treeview for multiple columns)
        columns = ("Title", "Channel", "Length")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=12)
        self.tree.heading("Title", text="Video Title")
        self.tree.heading("Channel", text="Channel")
        self.tree.heading("Length", text="Length")
        
        self.tree.column("Title", width=350)
        self.tree.column("Channel", width=150)
        self.tree.column("Length", width=100, anchor=tk.CENTER)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # Double-clicking a result starts the Mix
        self.tree.bind("<Double-1>", self.on_select_video)

        # 3. Playback Controls
        control_frame = tk.Frame(self.root, pady=10)
        control_frame.pack(fill=tk.X, padx=10)
        
        self.now_playing_label = tk.Label(control_frame, text="Nothing Playing", font=("Arial", 10, "italic"), fg="blue")
        self.now_playing_label.pack()
        
        btn_frame = tk.Frame(control_frame)
        btn_frame.pack(pady=5)
        
        self.prev_btn = tk.Button(btn_frame, text="⏮ Prev", command=self.play_prev, state=tk.DISABLED)
        self.prev_btn.pack(side=tk.LEFT, padx=5)
        
        self.play_pause_btn = tk.Button(btn_frame, text="▶ Play / Pause", command=self.toggle_play_pause, state=tk.DISABLED)
        self.play_pause_btn.pack(side=tk.LEFT, padx=5)
        
        self.next_btn = tk.Button(btn_frame, text="Next ⏭", command=self.play_next, state=tk.DISABLED)
        self.next_btn.pack(side=tk.LEFT, padx=5)

    # --- SEARCH LOGIC (Background Thread) ---
    def start_search(self):
        query = self.search_entry.get()
        if not query: return
        
        self.status_label.config(text="Searching...", fg="orange")
        self.tree.delete(*self.tree.get_children()) # Clear old results
        
        # Run search in a thread so UI doesn't freeze
        threading.Thread(target=self.do_search, args=(query,), daemon=True).start()

    def do_search(self, query):
        try:
            ydl_opts = {
                'quiet': True,
                'extract_flat': True, # Crucial for fast searching
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch10:{query}", download=False)
                self.search_results = info.get('entries', [])
            
            # Send results back to main UI thread
            self.root.after(0, self.update_search_ui)
        except Exception as e:
            print(f"Search Error: {e}")
            self.root.after(0, lambda: self.status_label.config(text="Search failed", fg="red"))

    def update_search_ui(self):
        self.status_label.config(text="Results loaded! Double-click to start Mix.", fg="green")
        for entry in self.search_results:
            title = entry.get('title', 'Unknown')
            channel = entry.get('uploader', 'Unknown')
            duration = self.format_duration(entry.get('duration'))
            
            # Insert into Treeview (we store the ID in a hidden way using tags or iid)
            self.tree.insert("", tk.END, iid=entry['id'], values=(title, channel, duration))

    # --- MIX GENERATION (Background Thread) ---
    def on_select_video(self, event):
        selected_item = self.tree.selection()
        if not selected_item: return
        
        video_id = selected_item[0]
        self.status_label.config(text="Generating Mix Playlist...", fg="orange")
        
        threading.Thread(target=self.do_fetch_mix, args=(video_id,), daemon=True).start()

    def do_fetch_mix(self, video_id):
        try:
            mix_url = f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}&start_radio=1"
            ydl_opts = {'quiet': True, 'extract_flat': True}
            
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(mix_url, download=False)
                self.current_playlist = info.get('entries', [])
                
            self.current_index = 0
            self.root.after(0, self.start_playback)
        except Exception as e:
            print(f"Mix Error: {e}")
            self.root.after(0, lambda: self.status_label.config(text="Failed to generate Mix", fg="red"))

    # --- PLAYBACK LOGIC ---
    def start_playback(self):
        if not self.current_playlist: return
        self.status_label.config(text="Resolving audio stream...", fg="orange")
        self.enable_controls(True)
        
        # Resolve the URL in a thread, then pass it to VLC safely
        threading.Thread(target=self.resolve_and_queue, args=(self.current_index,), daemon=True).start()

    def resolve_and_queue(self, index):
        try:
            video_id = self.current_playlist[index]['id']
            title = self.current_playlist[index].get('title', 'Unknown')
            
            ydl_opts = {'quiet': True, 'format': 'bestaudio/best'}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_id, download=False)
                audio_url = info.get('url')
                
                if not audio_url and 'requested_formats' in info:
                    for f in info['requested_formats']:
                        if f.get('acodec') != 'none':
                            audio_url = f['url']
                            break
            
            if audio_url:
                # Put URL in queue. The main thread will pick it up and play it.
                self.url_queue.put((audio_url, title))
            else:
                print("No audio URL found.")
        except Exception as e:
            print(f"Resolve Error: {e}")

    def process_url_queue(self):
        """Checks the thread-safe queue and tells VLC to play."""
        try:
            audio_url, title = self.url_queue.get_nowait()
            media = self.instance.media_new(audio_url)
            self.player.set_media(media)
            self.player.play()
            self.is_playing = True
            self.now_playing_label.config(text=f"▶ {title}")
            self.status_label.config(text="Playing", fg="green")
            self.play_pause_btn.config(text="⏸ Pause")
        except queue.Empty:
            pass
        
        # Loop this check every 100ms
        self.root.after(100, self.process_url_queue)

    # --- CONTROLS ---
    def on_track_end(self, event):
        """Triggered automatically by VLC when a song finishes."""
        # We use root.after to safely jump back to the main Tkinter thread
        self.root.after(0, self.play_next)

    def play_next(self):
        if self.current_index < len(self.current_playlist) - 1:
            self.current_index += 1
            self.start_playback()
        else:
            self.now_playing_label.config(text="Mix Finished!")

    def play_prev(self):
        if self.current_index > 0:
            self.current_index -= 1
            self.start_playback()

    def toggle_play_pause(self):
        if self.is_playing:
            self.player.set_pause(1)
            self.is_playing = False
            self.play_pause_btn.config(text="▶ Play")
            self.now_playing_label.config(text=self.now_playing_label.cget("text").replace("▶", "⏸"))
        else:
            self.player.set_pause(0)
            self.is_playing = True
            self.play_pause_btn.config(text="⏸ Pause")
            self.now_playing_label.config(text=self.now_playing_label.cget("text").replace("⏸", "▶"))

    def enable_controls(self, state):
        st = tk.NORMAL if state else tk.DISABLED
        self.prev_btn.config(state=st)
        self.play_pause_btn.config(state=st)
        self.next_btn.config(state=st)

    # --- HELPERS ---
    def format_duration(self, seconds):
        if not seconds: return "Unknown"
        m, s = divmod(int(seconds), 60)
        return f"{m:02d}:{s:02d}"

if __name__ == "__main__":
    root = tk.Tk()
    app = YouTubeRadioApp(root)
    root.mainloop()