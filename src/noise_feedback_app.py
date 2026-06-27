"""
噪音自动反馈系统 v3.0
检测楼上噪音 -> 自动播放提醒音频 -> 录音存证
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import sounddevice as sd
import numpy as np
from scipy.io import wavfile as _wavfile
import threading
import queue
import time
import json
import os
import sys
import wave
import struct
from datetime import datetime
from collections import deque

# ============================================================
# Audio Engine
# ============================================================
class AudioEngine:
    def __init__(self):
        self.sample_rate = 44100
        self.block_size = 2048
        
        # dB parameters
        self.db_offset = 90.0       # calibration offset
        self.db_threshold = 60.0    # trigger threshold in dB
        self.burst_count = 3        # how many times to play when triggered
        self.burst_duration = 10.0  # within how many seconds to finish the burst
        self.recording_duration = 3  # seconds to record after trigger (0=no record, play immediately)
        
        # Devices
        self.input_device = None
        self.output_device = None
        
        # Audio
        self.stream = None
        self.running = False
        self.audio_file = None
        self.audio_data = None
        self.audio_fs = None
        
        # Real-time levels
        self.current_db = 0.0
        self.rms_level = 0.0
        self.low_level = 0.0
        self.mid_level = 0.0
        self.high_level = 0.0
        
        # Trigger state
        self._burst_active = False     # burst playback in progress
        self._recording = False       # currently recording post-trigger
        self._recording_buffer = None  # pre-allocated recording buffer
        self._recording_buf_pos = 0    # write position in buffer
        self._recording_until = 0.0   # when to stop recording
        self._recording_trigger_db = 0.0  # dB level that triggered this recording
        self.total_triggers = 0
        self.trigger_records = []  # list of (time, db_level, filename)
        
        # Recording buffer (post-trigger frame collection)
        
        # Save path
        self.records_dir = ""
        
        # Message queue
        self.msg_queue = queue.Queue()
        self._play_lock = threading.Lock()
    
    def load_audio_file(self, filepath):
        try:
            self.audio_fs, self.audio_data = _wavfile.read(filepath)
            if self.audio_data.ndim > 1:
                self.audio_data = self.audio_data[:, 0]
            mx = np.max(np.abs(self.audio_data.astype(np.float64)))
            if mx > 0:
                self.audio_data = self.audio_data.astype(np.float32) / mx * 0.8
            else:
                self.audio_data = self.audio_data.astype(np.float32)
            self.audio_file = filepath
            return True, f"已加载: {os.path.basename(filepath)} ({len(self.audio_data)/self.audio_fs:.1f}s)"
        except Exception as e:
            return False, f"音频加载失败: {e}"
    
    def set_records_dir(self, path):
        self.records_dir = path
        os.makedirs(path, exist_ok=True)
    
    def _rms_to_db(self, rms):
        if rms < 1e-10:
            return 0.0
        raw_db = 20.0 * np.log10(rms)
        return raw_db + self.db_offset
    
    def _save_recording(self, samples, trigger_db, trigger_time):
        """Save audio samples to a WAV file with timestamp filename"""
        if not self.records_dir:
            self.records_dir = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])) if not getattr(sys, 'frozen', False) else os.path.dirname(sys.executable), "records")
            os.makedirs(self.records_dir, exist_ok=True)
        
        ts = trigger_time.strftime("%Y%m%d_%H%M%S")
        seq = 1
        while True:
            fname = f"{ts}_{seq:03d}.wav"
            fpath = os.path.join(self.records_dir, fname)
            if not os.path.exists(fpath):
                break
            seq += 1
        
        try:
            samples_int = (np.array(samples, dtype=np.float32) * 32767).astype(np.int16)
            with wave.open(fpath, 'w') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(self.sample_rate)
                wf.writeframes(samples_int.tobytes())
            dur = len(samples) / self.sample_rate
            self.trigger_records.append((trigger_time, trigger_db, fname, dur))
            self.msg_queue.put(("log", f"录音已保存: {fname} ({dur:.1f}s, {trigger_db:.1f}dB)"))
            return fname
        except Exception as e:
            self.msg_queue.put(("log", f"录音保存失败: {e}"))
            return None
    
    def _start_burst(self):
        """Start the burst playback sequence"""
        if self.burst_count <= 1:
            # Single play: fire and done
            self._burst_active = False
            self.play_feedback()
            return
        self._burst_active = True
        self._burst_remaining = self.burst_count - 1
        self._burst_interval = self.burst_duration / self.burst_count
        self._burst_next_time = time.time() + self._burst_interval
        self.play_feedback()
    
    def play_feedback(self):
        if self.audio_data is None:
            return
        if not self._play_lock.acquire(blocking=False):
            self.msg_queue.put(("log", "播放被跳过(上一段未结束)"))
            return
        try:
            sd.play(self.audio_data, self.audio_fs, device=self.output_device, blocking=False)
        except Exception as e:
            self.msg_queue.put(("log", f"播放错误: {e}"))
        finally:
            self._play_lock.release()
    
    def audio_callback(self, indata, frames, time_info, status):
        try:
            self._audio_callback_impl(indata, frames, time_info, status)
        except Exception as e:
            self.msg_queue.put(("log", f"音频回调异常: {e}"))
    
    def _audio_callback_impl(self, indata, frames, time_info, status):
        if status:
            self.msg_queue.put(("log", f"音频状态: {status}"))
        
        data = indata[:, 0] if indata.ndim > 1 else indata.flatten()
        
        # RMS
        rms = float(np.sqrt(np.mean((data - np.mean(data)).astype(np.float64) ** 2)))
        self.rms_level = rms
        self.current_db = self._rms_to_db(rms)
        
        # FFT for frequency bands
        window = np.hanning(len(data))
        fft_data = np.abs(np.fft.rfft(data * window))
        freqs = np.fft.rfftfreq(len(data), 1.0 / self.sample_rate)
        
        low_mask = freqs < 300
        mid_mask = (freqs >= 300) & (freqs < 3000)
        high_mask = freqs >= 3000
        
        total = float(np.sum(fft_data)) + 1e-10
        self.low_level = float(np.sum(fft_data[low_mask]) / total)
        self.mid_level = float(np.sum(fft_data[mid_mask]) / total)
        self.high_level = float(np.sum(fft_data[high_mask]) / total)
        
        # Trigger detection + recording + burst playback
        now = time.time()
        
        # Collect audio frames while recording
        if self._recording:
            n = len(data)
            end = self._recording_buf_pos + n
            if end <= len(self._recording_buffer):
                self._recording_buffer[self._recording_buf_pos:end] = data
                self._recording_buf_pos = end
            # else: buffer overflow (shouldn\'t happen with correct allocation), truncate
            
            if now >= self._recording_until:
                # Recording done: save + start burst
                all_frames = self._recording_buffer[:self._recording_buf_pos].copy()
                self._recording = False
                self._recording_buffer = None
                fname = self._save_recording(all_frames, self._recording_trigger_db, self._recording_trigger_time)
                self._start_burst()
                self.msg_queue.put(("log", f"触发 #{self.total_triggers} | {self._recording_trigger_db:.1f}dB"))
                self.msg_queue.put(("trigger", self.total_triggers))
                return  # skip rest of callback this cycle
        
        # Check for new trigger
        if self.current_db >= self.db_threshold and not self._burst_active and not self._recording:
            trigger_db = self.current_db
            trigger_time = datetime.now()
            self.total_triggers += 1
            
            if self.recording_duration > 0:
                # Start recording: pre-allocate buffer
                buf_size = int(self.sample_rate * self.recording_duration * 1.1)  # 10% margin
                self._recording_buffer = np.zeros(buf_size, dtype=np.float32)
                self._recording_buf_pos = 0
                self._recording = True
                self._recording_until = now + self.recording_duration
                self._recording_trigger_db = trigger_db
                self._recording_trigger_time = trigger_time
                self.msg_queue.put(("log", f"触发 #{self.total_triggers} | {trigger_db:.1f}dB | 开始录音 {self.recording_duration}秒..."))
                self.msg_queue.put(("trigger", self.total_triggers))
            else:
                # No recording, burst immediately
                self.msg_queue.put(("log", f"触发 #{self.total_triggers} | {trigger_db:.1f}dB | 反击 {self.burst_count}次/{self.burst_duration:.0f}秒"))
                self.msg_queue.put(("trigger", self.total_triggers))
                self.trigger_records.append((trigger_time, trigger_db, "(未录音)", 0))
                self._start_burst()
        
        # Continue burst playback
        if self._burst_active and now >= self._burst_next_time:
            if self._burst_remaining > 0:
                self._burst_remaining -= 1
                self.play_feedback()
                self._burst_next_time = now + self._burst_interval
                self.msg_queue.put(("log", f"  反击播放 ({self.burst_count - self._burst_remaining}/{self.burst_count})"))
            else:
                self._burst_active = False
                self.msg_queue.put(("log", "反击播放完成"))
    
    def start(self, input_device, output_device):
        self.input_device = input_device
        self.output_device = output_device
        self.running = True
        self.total_triggers = 0
        self.trigger_records.clear()
        self._burst_active = False
        self._recording = False
        self._recording_buffer = None
        self._recording_buf_pos = 0
        
        try:
            self.stream = sd.InputStream(
                device=input_device,
                channels=1,
                samplerate=self.sample_rate,
                blocksize=self.block_size,
                callback=self.audio_callback,
                dtype=np.float32
            )
            self.stream.start()
            dev_name = sd.query_devices(input_device)['name']
            self.msg_queue.put(("log", f"监控已启动 | 输入: {dev_name} | 阈值: {self.db_threshold:.0f}dB"))
            return True, "OK"
        except Exception as e:
            return False, str(e)
    
    def stop(self):
        self.running = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except (OSError, RuntimeError):
                pass
            self.stream = None
        self.msg_queue.put(("log", "监控已停止"))
        self.msg_queue.put(("stopped", None))
    
    def update_params(self, db_threshold, db_offset, burst_count=3, burst_duration=10.0, recording_duration=3):
        self.db_threshold = db_threshold
        self.db_offset = db_offset
        self.burst_count = burst_count
        self.burst_duration = burst_duration
        self.recording_duration = recording_duration


# ============================================================
# Main GUI
# ============================================================
def generate_default_alert(filepath):
    sr = 16000
    dur = 0.6
    f1, f2 = 880, 660
    amp = 0.6
    n = int(sr * dur)
    h = n // 2
    samples = []
    for i in range(n):
        t = i / sr
        f = f1 if i < h else f2
        env = np.exp(-t * 3.5)
        s = int(np.clip(amp * env * np.sin(2*np.pi*f*t) * 32767, -32767, 32767))
        samples.append(s)
    with wave.open(filepath, 'w') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack('<' + 'h'*len(samples), *samples))


class NoiseFeedbackApp:
    def __init__(self, root):
        self.root = root
        self.root.title("噪音自动反馈系统 v3.0")
        self.root.geometry("860x780")
        self.root.minsize(780, 680)
        self.root.configure(bg="#e8e8e8")
        
        self.engine = AudioEngine()
        self._app_dir = os.path.dirname(os.path.abspath(sys.argv[0])) if not getattr(sys, 'frozen', False) else os.path.dirname(sys.executable)
        self.config_file = os.path.join(self._app_dir, "config.json")
        self.records_dir = os.path.join(self._app_dir, "records")
        self.engine.set_records_dir(self.records_dir)
        
        self._setup_styles()
        self._build_ui()
        self._load_config()
        self._refresh_devices()
        self._load_history()
        
        self.root.after(100, self._poll_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
    
    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        self.c = {
            "bg": "#e8e8e8", "fg": "#333333", "accent": "#2563eb",
            "danger": "#dc2626", "success": "#16a34a", "warning": "#ea580c",
            "surface": "#d4d4d4", "surface2": "#c0c0c0"
        }
        style.configure(".", background=self.c["bg"], foreground=self.c["fg"], fieldbackground=self.c["surface"])
        style.configure("TFrame", background=self.c["bg"])
        style.configure("TLabelframe", background=self.c["bg"], foreground=self.c["accent"], bordercolor=self.c["surface2"])
        style.configure("TLabelframe.Label", background=self.c["bg"], foreground=self.c["accent"], font=("Segoe UI", 11, "bold"))
        style.configure("TLabel", background=self.c["bg"], foreground=self.c["fg"], font=("Segoe UI", 11))
        style.configure("TButton", background=self.c["surface"], foreground=self.c["fg"], font=("Segoe UI", 11), borderwidth=0)
        style.map("TButton", background=[("active", self.c["surface2"])])
        style.configure("TCombobox", fieldbackground=self.c["surface"], background=self.c["surface"], foreground=self.c["fg"], arrowcolor=self.c["fg"])
        style.map("TCombobox", fieldbackground=[("readonly", self.c["surface"])])
        style.configure("TScale", background=self.c["bg"], troughcolor=self.c["surface"])
        style.configure("TEntry", fieldbackground=self.c["surface"], foreground=self.c["fg"])
        style.configure("Accent.TButton", background=self.c["accent"], foreground="white", font=("Segoe UI", 12, "bold"))
        style.map("Accent.TButton", background=[("active", "#3b82f6")])
        style.configure("Danger.TButton", background=self.c["danger"], foreground="white", font=("Segoe UI", 12, "bold"))
        style.map("Danger.TButton", background=[("active", "#ef4444")])
        style.configure("Small.TButton", font=("Segoe UI", 10), padding=4)
        style.configure("Low.Horizontal.TProgressbar", troughcolor=self.c["surface"], background="#2563eb")
        style.configure("Mid.Horizontal.TProgressbar", troughcolor=self.c["surface"], background="#16a34a")
        style.configure("High.Horizontal.TProgressbar", troughcolor=self.c["surface"], background="#ea580c")
        style.configure("RMS.Horizontal.TProgressbar", troughcolor=self.c["surface"], background=self.c["accent"])
    
    def _build_ui(self):
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill=tk.BOTH, expand=True)
        
        # === Row 0: Device Settings + Audio File ===
        top = ttk.Frame(main)
        top.pack(fill=tk.X, pady=(0, 8))
        
        dev = ttk.Labelframe(top, text=" 设备设置 ", padding=8)
        dev.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        
        ttk.Label(dev, text="输入(麦克风):").grid(row=0, column=0, sticky=tk.W, pady=2)
        self.input_var = tk.StringVar()
        self.input_combo = ttk.Combobox(dev, textvariable=self.input_var, state="readonly", width=28)
        self.input_combo.grid(row=0, column=1, sticky=tk.EW, padx=(5, 2), pady=2)
        
        ttk.Label(dev, text="输出(音箱):").grid(row=1, column=0, sticky=tk.W, pady=2)
        self.output_var = tk.StringVar()
        self.output_combo = ttk.Combobox(dev, textvariable=self.output_var, state="readonly", width=28)
        self.output_combo.grid(row=1, column=1, sticky=tk.EW, padx=(5, 2), pady=2)
        ttk.Button(dev, text="刷新", command=self._refresh_devices, style="Small.TButton").grid(row=0, column=2, rowspan=2, padx=4)
        dev.columnconfigure(1, weight=1)
        
        aud = ttk.Labelframe(top, text=" 提醒音频 ", padding=8)
        aud.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(4, 0))
        self.audio_path_var = tk.StringVar(value="未选择文件")
        ttk.Label(aud, textvariable=self.audio_path_var, foreground="#888888").pack(anchor=tk.W, pady=(0, 4))
        btns = ttk.Frame(aud)
        btns.pack(fill=tk.X)
        ttk.Button(btns, text="浏览...", command=self._browse_audio).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(btns, text="试听", command=self._test_play).pack(side=tk.LEFT)
        ttk.Button(btns, text="生成提示音", command=self._gen_alert, style="Small.TButton").pack(side=tk.RIGHT)
        
        # === Row 1: Calibration + Threshold ===
        prm = ttk.Labelframe(main, text=" 反击参数 ", padding=8)
        prm.pack(fill=tk.X, pady=(0, 8))
        
        # Threshold dB entry
        ttk.Label(prm, text="触发阈值:").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        self.threshold_var = tk.DoubleVar(value=self.engine.db_threshold)
        vcmd = (self.root.register(self._validate_number), '%P')
        self.threshold_entry = ttk.Entry(prm, textvariable=self.threshold_var, width=6, font=("Segoe UI", 11),
                                          validate='key', validatecommand=vcmd)
        self.threshold_entry.grid(row=0, column=1, sticky=tk.W, padx=5)
        ttk.Label(prm, text="dB", font=("Segoe UI", 11, "bold")).grid(row=0, column=2, sticky=tk.W)
        
        # Calibration entry
        ttk.Label(prm, text="校准偏移:").grid(row=0, column=3, sticky=tk.W, padx=(25, 5))
        self.calib_var = tk.DoubleVar(value=self.engine.db_offset)
        self.calib_entry = ttk.Entry(prm, textvariable=self.calib_var, width=6, font=("Segoe UI", 11),
                                      validate='key', validatecommand=vcmd)
        self.calib_entry.grid(row=0, column=4, sticky=tk.W, padx=5)
        ttk.Label(prm, text="(数值越大显示dB越高)", foreground="#888888").grid(row=0, column=5, columnspan=2, sticky=tk.W, padx=(5, 0))
        
        # Burst playback params
        ttk.Label(prm, text="反击次数:").grid(row=1, column=0, sticky=tk.W, padx=(0, 5), pady=(6, 0))
        self.burst_count_var = tk.IntVar(value=3)
        ttk.Spinbox(prm, from_=1, to=20, textvariable=self.burst_count_var, width=5).grid(row=1, column=1, sticky=tk.W, padx=5, pady=(6, 0))
        ttk.Label(prm, text="次").grid(row=1, column=2, sticky=tk.W, pady=(6, 0))
        
        ttk.Label(prm, text="播放时长:").grid(row=1, column=3, sticky=tk.W, padx=(20, 5), pady=(6, 0))
        self.burst_duration_var = tk.IntVar(value=10)
        ttk.Spinbox(prm, from_=1, to=120, textvariable=self.burst_duration_var, width=5).grid(row=1, column=4, sticky=tk.W, padx=5, pady=(6, 0))
        ttk.Label(prm, text="秒内播完").grid(row=1, column=5, sticky=tk.W, pady=(6, 0))
        
        ttk.Label(prm, text="录音时长:").grid(row=1, column=6, sticky=tk.W, padx=(20, 5), pady=(6, 0))
        self.recording_duration_var = tk.IntVar(value=3)
        ttk.Spinbox(prm, from_=0, to=30, textvariable=self.recording_duration_var, width=5).grid(row=1, column=7, sticky=tk.W, padx=5, pady=(6, 0))
        ttk.Label(prm, text="秒(0=不录音)").grid(row=1, column=8, sticky=tk.W, pady=(6, 0))
        
        # Recording info
        ttk.Label(prm, text=f"录音保存: {self.records_dir}", foreground="#888888").grid(row=2, column=0, columnspan=6, sticky=tk.W, pady=(4, 0))
        
        # === Row 2: Buttons ===
        ctrl = ttk.Frame(main)
        ctrl.pack(fill=tk.X, pady=(0, 8))
        self.start_btn = ttk.Button(ctrl, text="▶ 开始运行", command=self._start, style="Accent.TButton")
        self.start_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.stop_btn = ttk.Button(ctrl, text="■ 停止运行", command=self._stop, style="Danger.TButton", state=tk.DISABLED)
        self.stop_btn.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))
        
        # === Row 3: Real-time Status ===
        st = ttk.Labelframe(main, text=" 实时状态 ", padding=8)
        st.pack(fill=tk.X, pady=(0, 8))
        
        # Current dB - big display
        row0 = ttk.Frame(st)
        row0.pack(fill=tk.X)
        ttk.Label(row0, text="当前音量:", font=("Segoe UI", 11)).pack(side=tk.LEFT)
        self.current_db_var = tk.StringVar(value="0.0 dB")
        self.current_db_label = ttk.Label(row0, textvariable=self.current_db_var, font=("Segoe UI", 24, "bold"), foreground="#2563eb")
        self.current_db_label.pack(side=tk.LEFT, padx=10)
        
        # dB bar
        self.db_bar = ttk.Progressbar(row0, style="RMS.Horizontal.TProgressbar", length=250, mode="determinate", maximum=100)
        self.db_bar.pack(side=tk.LEFT, padx=10)
        
        # Status text
        self.status_var = tk.StringVar(value="空闲")
        self.status_label = ttk.Label(row0, textvariable=self.status_var, font=("Segoe UI", 12, "bold"), foreground=self.c["success"])
        self.status_label.pack(side=tk.RIGHT)
        
        # Trigger count
        row1 = ttk.Frame(st)
        row1.pack(fill=tk.X, pady=(6, 6))
        ttk.Label(row1, text="触发次数:", font=("Segoe UI", 11)).pack(side=tk.LEFT)
        self.trigger_var = tk.StringVar(value="0")
        ttk.Label(row1, textvariable=self.trigger_var, font=("Segoe UI", 18, "bold"), foreground=self.c["warning"]).pack(side=tk.LEFT, padx=8)
        
        # Threshold indicator
        self.trigger_line_label = ttk.Label(row1, text=f"触发线: {self.engine.db_threshold:.0f} dB", foreground="#dc2626", font=("Segoe UI", 11))
        self.trigger_line_label.pack(side=tk.RIGHT)
        
        # Frequency bars
        fb = ttk.Frame(st)
        fb.pack(fill=tk.X)
        for col, (name, sname) in enumerate([("低频", "Low.Horizontal.TProgressbar"),
                                               ("中频", "Mid.Horizontal.TProgressbar"),
                                               ("高频", "High.Horizontal.TProgressbar")]):
            c0 = col * 3
            ttk.Label(fb, text=name, width=5).grid(row=0, column=c0, sticky=tk.W)
            bar = ttk.Progressbar(fb, style=sname, length=150, mode="determinate", maximum=100)
            bar.grid(row=0, column=c0+1, padx=4)
            label = ttk.Label(fb, text="0%", width=5)
            label.grid(row=0, column=c0+2)
            if col == 0: self.low_bar, self.low_label = bar, label
            elif col == 1: self.mid_bar, self.mid_label = bar, label
            else: self.high_bar, self.high_label = bar, label
        
        # === Row 4: Trigger History ===
        hist = ttk.Labelframe(main, text=" 触发记录 ", padding=4)
        hist.pack(fill=tk.X, pady=(0, 8))
        
        # Treeview for history
        cols = ("时间", "dB", "录音文件", "时长")
        self.hist_tree = ttk.Treeview(hist, columns=cols, show="headings", height=4)
        self.hist_tree.heading("时间", text="时间")
        self.hist_tree.heading("dB", text="音量(dB)")
        self.hist_tree.heading("录音文件", text="录音文件")
        self.hist_tree.heading("时长", text="时长")
        self.hist_tree.column("时间", width=160)
        self.hist_tree.column("dB", width=80)
        self.hist_tree.column("录音文件", width=340)
        self.hist_tree.column("时长", width=60)
        
        scrollbar = ttk.Scrollbar(hist, orient=tk.VERTICAL, command=self.hist_tree.yview)
        self.hist_tree.configure(yscrollcommand=scrollbar.set)
        self.hist_tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # === Row 5: Log ===
        lg = ttk.Labelframe(main, text=" 日志 ", padding=4)
        lg.pack(fill=tk.BOTH, expand=True)
        self.log_text = scrolledtext.ScrolledText(
            lg, height=8, bg="#dcdcdc", fg="#333333",
            font=("Consolas", 10), insertbackground="#333333",
            relief=tk.FLAT, borderwidth=0
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)
        self.log_text.configure(state=tk.DISABLED)
        self._log("程序已启动")
        self._log(f"录音目录: {self.records_dir}")
    
    def _log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{ts}] {msg}\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)
    
    def _refresh_devices(self):
        try:
            devices = list(sd.query_devices())
            self.input_ids, self.output_ids = [], []
            in_names, out_names = [], []
            
            default_in = sd.query_devices(kind='input')
            default_out = sd.query_devices(kind='output')
            def_in_idx = devices.index(default_in) if default_in in devices else -1
            def_out_idx = devices.index(default_out) if default_out in devices else -1
            
            for i, dev in enumerate(devices):
                name = dev['name']
                if dev['max_input_channels'] > 0:
                    in_names.append(name)
                    self.input_ids.append(i)
                if dev['max_output_channels'] > 0:
                    out_names.append(name)
                    self.output_ids.append(i)
            
            self.input_combo['values'] = in_names
            self.output_combo['values'] = out_names
            
            if def_in_idx >= 0:
                for j, did in enumerate(self.input_ids):
                    if did == def_in_idx: self.input_combo.current(j); break
            elif in_names: self.input_combo.current(0)
            
            if def_out_idx >= 0:
                for j, did in enumerate(self.output_ids):
                    if did == def_out_idx: self.output_combo.current(j); break
            elif out_names: self.output_combo.current(0)
            
            self._log(f"设备: {len(in_names)}个输入, {len(out_names)}个输出")
        except Exception as e:
            self._log(f"设备错误: {e}")
    
    def _browse_audio(self):
        fp = filedialog.askopenfilename(
            title="选择提醒音频",
            filetypes=[("音频文件", "*.wav *.mp3 *.flac *.ogg"), ("WAV 文件", "*.wav"), ("所有文件", "*.*")]
        )
        if fp:
            ok, msg = self.engine.load_audio_file(fp)
            self.audio_path_var.set(os.path.basename(fp))
            self._log(msg)
            if not ok: messagebox.showerror("错误", msg)
    
    def _gen_alert(self):
        fp = os.path.join(self._app_dir, "alert.wav")
        generate_default_alert(fp)
        ok, msg = self.engine.load_audio_file(fp)
        self.audio_path_var.set("alert.wav")
        self._log("已生成默认提示音")
    
    def _test_play(self):
        if self.engine.audio_data is None:
            messagebox.showwarning("警告", "未加载音频文件。")
            return
        oi = self.output_combo.current()
        if oi < 0 or oi >= len(self.output_ids):
            messagebox.showwarning("警告", "未选择输出设备。")
            return
        self._log("正在试听...")
        try:
            sd.play(self.engine.audio_data, self.engine.audio_fs, device=self.output_ids[oi])
        except Exception as e:
            self._log(f"播放错误: {e}")
    
    def _validate_number(self, val):
        if val == "" or val == ".": return True
        try: float(val); return True
        except: return False
    
    def _start(self):
        ii = self.input_combo.current()
        oi = self.output_combo.current()
        
        if ii < 0: messagebox.showwarning("警告", "请选择输入设备（麦克风）。"); return
        if oi < 0: messagebox.showwarning("警告", "请选择输出设备（音箱）。"); return
        if self.engine.audio_data is None: messagebox.showwarning("警告", "请先加载提醒音频文件（或点击「生成提示音」）。"); return
        
        self.engine.update_params(self.threshold_var.get(), self.calib_var.get(), self.burst_count_var.get(), self.burst_duration_var.get(), self.recording_duration_var.get())
        
        ok, msg = self.engine.start(self.input_ids[ii], self.output_ids[oi])
        if not ok:
            messagebox.showerror("错误", f"启动失败: {msg}")
            self._log(f"启动失败: {msg}")
            return
        
        self._log(f"参数: 阈值={self.engine.db_threshold:.0f}dB 校准={self.engine.db_offset:.0f} 反击={self.engine.burst_count}次/{self.engine.burst_duration:.0f}秒 录音={self.engine.recording_duration}秒")
        if hasattr(self, "trigger_line_label"):
            self.trigger_line_label.configure(text=f"触发线: {self.engine.db_threshold:.0f} dB")
        self.start_btn.configure(state=tk.DISABLED)
        self.stop_btn.configure(state=tk.NORMAL)
        self.input_combo.configure(state=tk.DISABLED)
        self.output_combo.configure(state=tk.DISABLED)
        self.status_var.set("运行中")
        self.status_label.configure(foreground=self.c["danger"])
        # Clear history
        for item in self.hist_tree.get_children():
            self.hist_tree.delete(item)
    
    def _stop(self):
        self.engine.stop()
        self.start_btn.configure(state=tk.NORMAL)
        self.stop_btn.configure(state=tk.DISABLED)
        self.input_combo.configure(state="readonly")
        self.output_combo.configure(state="readonly")
        self.status_var.set("空闲")
        self.status_label.configure(foreground=self.c["success"])
        self.current_db_var.set("0.0 dB")
        self.db_bar['value'] = 0
        self._save_history()
    
    def _poll_queue(self):
        try:
            while True:
                msg_type, payload = self.engine.msg_queue.get_nowait()
                if msg_type == "log":
                    self._log(payload)
                elif msg_type == "trigger":
                    self.trigger_var.set(str(payload))
                    # Add to history tree
                    if self.engine.trigger_records:
                        t, db_val, fname, dur = self.engine.trigger_records[-1]
                        dur_str = f"{dur:.1f}s" if dur > 0 else "-"
                        self.hist_tree.insert("", 0, values=(t.strftime("%H:%M:%S"), f"{db_val:.1f}", fname, dur_str))
        except queue.Empty:
            pass
        
        if self.engine.running:
            db_val = self.engine.current_db
            self.current_db_var.set(f"{db_val:.1f} dB")
            # Bar: map 0-100 dB to 0-100
            self.db_bar['value'] = min(100, max(0, db_val))
            # Color based on threshold
            if db_val >= self.engine.db_threshold:
                self.current_db_label.configure(foreground="#dc2626")
            else:
                self.current_db_label.configure(foreground="#2563eb")
            
            self.low_bar['value'] = min(100, self.engine.low_level * 100)
            self.mid_bar['value'] = min(100, self.engine.mid_level * 100)
            self.high_bar['value'] = min(100, self.engine.high_level * 100)
            self.low_label.configure(text=f"{self.engine.low_level*100:.0f}%")
            self.mid_label.configure(text=f"{self.engine.mid_level*100:.0f}%")
            self.high_label.configure(text=f"{self.engine.high_level*100:.0f}%")
        
        self.root.after(100, self._poll_queue)
    
    def _load_history(self):
        """Load trigger history from JSON file"""
        hist_path = os.path.join(self._app_dir, "trigger_history.json")
        if os.path.exists(hist_path):
            try:
                with open(hist_path, 'r', encoding='utf-8') as f:
                    records = json.load(f)
                for rec in records:
                    t = datetime.fromisoformat(rec['time'])
                    dur_str = f"{rec.get('duration', 0):.1f}s" if rec.get('duration', 0) > 0 else "-"
                    self.hist_tree.insert("", tk.END, values=(t.strftime("%m-%d %H:%M:%S"), f"{rec['db']:.1f}", rec['file'], dur_str))
                self._log(f"加载历史记录: {len(records)} 条")
            except Exception as e:
                self._log(f"历史记录加载失败: {e}")
    
    def _save_history(self):
        """Save trigger history to JSON file"""
        hist_path = os.path.join(self._app_dir, "trigger_history.json")
        records = []
        for t, db_val, fname, dur in self.engine.trigger_records:
            records.append({'time': t.isoformat(), 'db': db_val, 'file': fname, 'duration': dur})
        try:
            with open(hist_path, 'w', encoding='utf-8') as f:
                json.dump(records, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self._log(f"历史记录保存失败: {e}")
    
    def _load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    cfg = json.load(f)
                if cfg.get('audio_file') and os.path.exists(cfg['audio_file']):
                    ok, msg = self.engine.load_audio_file(cfg['audio_file'])
                    if ok: self.audio_path_var.set(os.path.basename(cfg['audio_file']))
                self.threshold_var.set(cfg.get('db_threshold', 60))
                self.burst_count_var.set(cfg.get('burst_count', 3))
                self.burst_duration_var.set(cfg.get('burst_duration', 10))
                self.recording_duration_var.set(cfg.get('recording_duration', 3))
                self.calib_var.set(cfg.get('db_offset', 90))
                # threshold and calibration loaded from entry values above
            except Exception as e:
                self._log(f"配置加载错误: {e}")
        else:
            alert_path = os.path.join(self._app_dir, "alert.wav")
            if os.path.exists(alert_path):
                ok, msg = self.engine.load_audio_file(alert_path)
                if ok: self.audio_path_var.set("alert.wav")
    
    def _save_config(self):
        cfg = {
            'audio_file': self.engine.audio_file or '',
            'db_threshold': self.threshold_var.get(),
            'db_offset': self.calib_var.get(),
            'burst_count': self.burst_count_var.get(),
            'burst_duration': self.burst_duration_var.get(),
            'recording_duration': self.recording_duration_var.get()
        }
        try:
            with open(self.config_file, 'w') as f:
                json.dump(cfg, f, indent=2)
        except Exception as e:
            self._log(f"配置保存错误: {e}")
    
    def _on_close(self):
        self._save_config()
        self._save_history()
        if self.engine.running:
            self.engine.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    app = NoiseFeedbackApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()