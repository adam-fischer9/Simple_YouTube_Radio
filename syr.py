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
        self.root.title("Simple YouTube Radio")
        self.root.geometry("800x650")

        # --- VLC SETUP ---
        self.instance = vlc.Instance()
        self.player = self.instance.media_player_new()
        self.player.audio_set_volume(70) 
        
        events = self.player.event_manager()
        events.event_attach(vlc.EventType.MediaPlayerEndReached, self.on_track_end)

        # --- STATE VARIABLES ---
        self.search_results = []
        self.current_playlist = []
        self.current_index = 0
        self.is_playing = False
        
        self.url_queue = queue.Queue()
        self.root.after(100, self.process_url_queue) 
        
        self.autoplay_mix = tk.BooleanVar(value=True)
        self.repeat_one = tk.BooleanVar(value=False)
        self.is_seeking = False

        # --- UI SETUP ---
        self.build_ui()
        
        self.root.after(1000, self.update_seek_bar)

    def build_ui(self):
        # 1. Search Area
        search_container = tk.Frame(self.root, pady=10)
        search_container.pack(fill=tk.X, padx=10)
        
        search_row = tk.Frame(search_container)
        search_row.pack(fill=tk.X)

        self.search_entry = tk.Entry(search_row, width=40)
        self.search_entry.pack(side=tk.LEFT, padx=5)
        self.search_entry.bind("<Return>", lambda e: self.start_search())
        
        self.search_btn = tk.Button(search_row, text="Search", command=self.start_search)
        self.search_btn.pack(side=tk.LEFT)
        
        self.mix_checkbtn = tk.Checkbutton(search_row, text="Auto-play Mix", variable=self.autoplay_mix)
        self.mix_checkbtn.pack(side=tk.LEFT, padx=10)
        
        self.status_label = tk.Label(search_container, text="Ready", fg="gray", anchor="w")
        self.status_label.pack(fill=tk.X, padx=5, pady=(5, 0))

        # 2. Results List (Scrollable Canvas)
        results_container = tk.Frame(self.root, relief="solid", bd=1, padx=2, pady=2)
        results_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        self.canvas = tk.Canvas(results_container, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(results_container, orient="vertical", command=self.canvas.yview)
        self.results_frame = tk.Frame(self.canvas)

        self.results_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )

        self.canvas_window = self.canvas.create_window((0, 0), window=self.results_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))
        
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-1*(e.delta/120)), "units"))
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

        # 3. Playback Controls
        control_frame = tk.Frame(self.root, pady=10)
        control_frame.pack(fill=tk.X, padx=10)
        
        self.now_playing_label = tk.Label(control_frame, text="Nothing Playing", fg="black")
        self.now_playing_label.pack()
        
        #  Channel name label (dimmed gray, just like the search cards)
        self.now_playing_channel_lbl = tk.Label(control_frame, text="", fg="gray")
        self.now_playing_channel_lbl.pack()

        # Seek Bar & Time Labels
        seek_container = tk.Frame(control_frame)
        seek_container.pack(fill=tk.X, pady=(5, 0))
        
        self.time_current_lbl = tk.Label(seek_container, text="0:00", width=8, anchor="w")
        self.time_current_lbl.pack(side=tk.LEFT)
        
        self.seek_bar = tk.Scale(seek_container, from_=0, to=100, orient=tk.HORIZONTAL, showvalue=False)
        self.seek_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.seek_bar.bind("<ButtonPress-1>", self.on_seek_press)
        self.seek_bar.bind("<ButtonRelease-1>", self.on_seek_release)
        
        self.time_total_lbl = tk.Label(seek_container, text="0:00", width=8, anchor="e")
        self.time_total_lbl.pack(side=tk.RIGHT)

        # Buttons Row
        btn_frame = tk.Frame(control_frame)
        btn_frame.pack(pady=5)
        
        self.prev_btn = tk.Button(btn_frame, text="⏮ Prev", command=self.play_prev, state=tk.DISABLED)
        self.prev_btn.pack(side=tk.LEFT, padx=5)
        
        self.play_pause_btn = tk.Button(btn_frame, text="▶ Play / Pause", command=self.toggle_play_pause, state=tk.DISABLED)
        self.play_pause_btn.pack(side=tk.LEFT, padx=5)
        
        self.next_btn = tk.Button(btn_frame, text="Next ⏭", command=self.play_next, state=tk.DISABLED)
        self.next_btn.pack(side=tk.LEFT, padx=5)
        
        self.repeat_btn = tk.Checkbutton(btn_frame, text="🗘 Repeat One", variable=self.repeat_one)
        self.repeat_btn.pack(side=tk.LEFT, padx=10)
        
        # Volume Slider
        vol_frame = tk.Frame(btn_frame)
        vol_frame.pack(side=tk.LEFT, padx=5)
        tk.Label(vol_frame, text="🔊").pack(side=tk.LEFT)
        self.volume_scale = tk.Scale(vol_frame, from_=0, to=100, orient=tk.HORIZONTAL, length=80, showvalue=False, command=self.set_volume)
        self.volume_scale.set(70)
        self.volume_scale.pack(side=tk.LEFT)

    # --- SEARCH LOGIC ---
    def start_search(self):
        query = self.search_entry.get()
        if not query: return
        
        self.status_label.config(text="Searching...", fg="orange")
        for widget in self.results_frame.winfo_children():
            widget.destroy()
        threading.Thread(target=self.do_search, args=(query,), daemon=True).start()

    def do_search(self, query):
        try:
            ydl_opts = {'quiet': True, 'extract_flat': True}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch10:{query}", download=False)
                self.search_results = info.get('entries', [])
            self.root.after(0, self.update_search_ui)
        except Exception as e:
            print(f"Search Error: {e}")
            self.root.after(0, lambda: self.status_label.config(text="Search failed", fg="red"))

    def update_search_ui(self):
        self.status_label.config(text="Results loaded! Click the Play button to start.", fg="green")
        for entry in self.search_results:
            self.create_card(entry)

    def create_card(self, entry):
        video_id = entry['id']
        title = self.truncate_text(entry.get('title', 'Unknown Title'), 80)
        channel = self.truncate_text(entry.get('uploader', 'Unknown Channel'), 40)
        duration = self.format_duration(entry.get('duration'))
        
        card = tk.Frame(self.results_frame, highlightbackground="lightgray", highlightthickness=1, padx=10, pady=5)
        card.pack(fill="x", pady=5, padx=5)
        
        top_row = tk.Frame(card)
        top_row.pack(fill="x")
        tk.Label(top_row, text=title, anchor="w").pack(side="left", expand=True, fill="x")
        tk.Label(top_row, text=duration, anchor="e").pack(side="right", padx=(10, 0))
        
        bottom_row = tk.Frame(card)
        bottom_row.pack(fill="x", pady=(5, 0))
        tk.Label(bottom_row, text=channel, anchor="w", fg="gray").pack(side="left")
        tk.Button(bottom_row, text="▶", command=lambda v=video_id: self.on_select_video(v), width=3).pack(side="right")

    # --- MIX / SINGLE VIDEO GENERATION ---
    def on_select_video(self, video_id):
        if self.autoplay_mix.get():
            self.status_label.config(text="Generating Mix Playlist...", fg="orange")
            threading.Thread(target=self.do_fetch_mix, args=(video_id,), daemon=True).start()
        else:
            self.status_label.config(text="Fetching single video...", fg="orange")
            threading.Thread(target=self.do_fetch_single, args=(video_id,), daemon=True).start()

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

    def do_fetch_single(self, video_id):
        try:
            ydl_opts = {'quiet': True}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_id, download=False)
                self.current_playlist = [info]
            self.current_index = 0
            self.root.after(0, self.start_playback)
        except Exception as e:
            print(f"Single Video Error: {e}")
            self.root.after(0, lambda: self.status_label.config(text="Failed to fetch video", fg="red"))

    # --- PLAYBACK LOGIC ---
    def start_playback(self):
        if not self.current_playlist: return
        self.status_label.config(text="Resolving audio stream...", fg="orange")
        self.enable_controls(True)
        threading.Thread(target=self.resolve_and_queue, args=(self.current_index,), daemon=True).start()

    def resolve_and_queue(self, index):
        try: 
            video_id = self.current_playlist[index]['id']
            title = self.current_playlist[index].get('title', 'Unknown')
            #  Grab the channel name from the playlist data
            channel = self.current_playlist[index].get('uploader', '')
            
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
                #  Pass the channel name into the queue
                self.url_queue.put((audio_url, title, channel))
            else:
                print("No audio URL found.")
        except Exception as e:
            print(f"Resolve Error: {e}")

    def process_url_queue(self):
        try:
            #  Unpack the channel name from the queue
            audio_url, title, channel = self.url_queue.get_nowait()
            media = self.instance.media_new(audio_url)
            self.player.set_media(media)
            self.player.play()
            self.is_playing = True
            
            self.now_playing_label.config(text=f"▶ {title}")
            #  Update the channel label
            self.now_playing_channel_lbl.config(text=channel)
            
            self.status_label.config(text="Playing", fg="green")
            self.play_pause_btn.config(text="⏸ Pause")
            
            self.seek_bar.set(0)
            self.time_current_lbl.config(text="0:00")
            total_ms = self.player.get_length()
            if total_ms > 0:
                self.seek_bar.config(to=total_ms)
                self.time_total_lbl.config(text=self.format_time_ms(total_ms))
        except queue.Empty:
            pass
        self.root.after(100, self.process_url_queue)

    # --- SEEK BAR & VOLUME ---
    def update_seek_bar(self):
        if self.is_playing and not self.is_seeking and self.player.is_playing():
            current_ms = self.player.get_time()
            total_ms = self.player.get_length()
            if total_ms > 0:
                self.seek_bar.config(to=total_ms)
                self.seek_bar.set(current_ms)
                self.time_current_lbl.config(text=self.format_time_ms(current_ms))
                self.time_total_lbl.config(text=self.format_time_ms(total_ms))
        self.root.after(1000, self.update_seek_bar)

    def on_seek_press(self, event):
        self.is_seeking = True

    def on_seek_release(self, event):
        self.is_seeking = False
        if self.player and self.player.get_length() > 0:
            self.player.set_time(int(self.seek_bar.get()))

    def set_volume(self, val):
        if self.player:
            self.player.audio_set_volume(int(val))

    # --- CONTROLS ---
    def on_track_end(self, event):
        if self.repeat_one.get():
            self.root.after(0, self.start_playback)
        else:
            self.root.after(0, self.play_next)

    def play_next(self):
        if self.current_index < len(self.current_playlist) - 1:
            self.current_index += 1
            self.start_playback()
        else:
            self.now_playing_label.config(text="Playback Finished!")
            #  Clear the channel name when the playlist finishes
            self.now_playing_channel_lbl.config(text="")
            self.status_label.config(text="Ready", fg="gray")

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
    def truncate_text(self, text, limit=75):
        if len(text) > limit:
            return text[:limit-3] + "..."
        return text

    def format_duration(self, seconds):
        if not seconds: return "Unknown"
        total_seconds = int(seconds)
        m, s = divmod(total_seconds, 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    def format_time_ms(self, ms):
        total_seconds = int(ms / 1000)
        m, s = divmod(total_seconds, 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

if __name__ == "__main__":
    root = tk.Tk()
    app = YouTubeRadioApp(root)
    root.mainloop()