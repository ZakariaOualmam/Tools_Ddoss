import customtkinter as ctk
import threading
from datetime import datetime, timedelta
import platform

# تنبيه صوتي
if platform.system() == "Windows":
    import winsound
else:
    winsound = None

def play_alert():
    if winsound:
        winsound.Beep(1000, 300)
    else:
        print("[ALERT SOUND]")

# ====== واجهة المستخدم ======
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

root = ctk.CTk()
root.title("L80Pro 2.4GHz Session Monitor")
root.geometry("400x250")
root.resizable(False, False)

title = ctk.CTkLabel(root, text="🔊 Attack Shark L80Pro (2.4GHz)", font=("Arial", 18))
title.pack(pady=16)

status_label = ctk.CTkLabel(root, text="Status: Idle")
status_label.pack(pady=10)

time_label = ctk.CTkLabel(root, text="Session time: 0:00:00", font=("Arial", 24))
time_label.pack(pady=12)

# ====== Session timer ======
session_running = False
start_time = None
estimated_total_hours = 8  # افتراضياً البطارية 8 ساعات

def start_session():
    global session_running, start_time
    if session_running:
        return
    session_running = True
    start_time = datetime.now()
    status_label.configure(text="Status: Session running")
    threading.Thread(target=session_tick, daemon=True).start()

def stop_session():
    global session_running
    session_running = False
    status_label.configure(text="Status: Idle")

def session_tick():
    while session_running:
        elapsed = datetime.now() - start_time
        hours_used = elapsed.total_seconds() / 3600
        remaining = max(0.0, estimated_total_hours - hours_used)
        time_label.configure(text=f"Session time: {str(elapsed).split('.')[0]}\nEstimated battery left: {remaining:.1f} h")
        if remaining <= 1.0:  # أقل من ساعة
            play_alert()
        root.update()
        threading.Event().wait(1)  # تحديث كل ثانية

# ====== أزرار ======
btn_frame = ctk.CTkFrame(root)
btn_frame.pack(pady=12)

start_btn = ctk.CTkButton(btn_frame, text="Start Session", command=start_session)
start_btn.grid(row=0, column=0, padx=10)

stop_btn = ctk.CTkButton(btn_frame, text="Stop Session", command=stop_session, fg_color="red")
stop_btn.grid(row=0, column=1, padx=10)

root.mainloop()
