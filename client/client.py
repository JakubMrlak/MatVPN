import socket
import sys
import json
import os
import subprocess
import customtkinter as ctk
from tkinter import messagebox

# --- KONFIGURACE ---
HEADER = 256
SERVER_ADDR = "SERVER_PUBLIC_IP_HERE" 
PORT_CONTROL = 51821           
FORMAT = 'utf-8'
DISCONNECT_MESSAGE = "!DISCONNECT"

SAVE_PATH = r"C:\Program Files\MatVPN"
CONFIG_FILE = os.path.join(SAVE_PATH, "MatVPN.conf")
WG_EXE = r"C:\Program Files\WireGuard\wireguard.exe"

# Nastavení vzhledu CustomTkinter
ctk.set_appearance_mode("System")  # "System", "Dark", "Light"
ctk.set_default_color_theme("blue") # "blue", "green", "dark-blue"

control_socket = None

def setup_directory():
    if not os.path.exists(SAVE_PATH):
        try:
            os.makedirs(SAVE_PATH, exist_ok=True)
        except PermissionError:
            messagebox.showerror("Chyba", "Spusťte jako ADMINISTRÁTOR!")
            sys.exit()

def receive_config(sock):
    try:
        raw_msg_len = sock.recv(HEADER).decode(FORMAT).strip()
        if not raw_msg_len: return None
        msg_len = int(raw_msg_len)
        full_msg = sock.recv(msg_len).decode(FORMAT)
        return json.loads(full_msg)
    except:
        return None

def connect_client():
    global control_socket
    setup_directory()
    control_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        status_label.configure(text="Připojování...", text_color="orange")
        control_socket.connect((SERVER_ADDR, PORT_CONTROL))
        config = receive_config(control_socket)
        
        if config and config.get("status") == "OK":
            # DNS a MTU pro Full Tunnel stabilitu
            wg_conf = f"""[Interface]
PrivateKey = {config['client_private_key']}
Address = {config['client_ip']}/24
DNS = {config.get('dns', '8.8.8.8')}
MTU = 1380

[Peer]
PublicKey = {config['server_public_key']}
Endpoint = {config['endpoint']}
AllowedIPs = 0.0.0.0/0
"""
            with open(CONFIG_FILE, "w") as f:
                f.write(wg_conf)
                
            subprocess.run([WG_EXE, "/installtunnelservice", CONFIG_FILE], shell=True)
            
            connect_button.configure(state="disabled")
            disconnect_button.configure(state="normal")
            status_label.configure(text="Status: PŘIPOJENO", text_color="#2fa572")

    except Exception as e:
        messagebox.showerror("Chyba", f"Spojení selhalo: {e}")
        status_label.configure(text="Status: CHYBA", text_color="red")

def disconnect_client():
    global control_socket
    try:
        if control_socket:
            try:
                # 1. Pošleme zprávu
                msg = DISCONNECT_MESSAGE.encode(FORMAT)
                msg_len = str(len(msg)).encode(FORMAT).ljust(HEADER)
                control_socket.send(msg_len)
                control_socket.send(msg)
                
                # 2. Přečteme ACK a hned poté SHUTDOWN
                control_socket.settimeout(2.0)
                raw_ack_len = control_socket.recv(HEADER).decode(FORMAT).strip()
                if raw_ack_len:
                    control_socket.recv(int(raw_ack_len))
                
                # Řekneme systému, že už nebudeme posílat data
                control_socket.shutdown(socket.SHUT_RDWR)
            except (socket.error, ConnectionResetError):
                # Pokud se to už mezitím zavřelo, ignorujeme to
                pass
            finally:
                control_socket.close()
                control_socket = None

    finally:
        # Vždy odinstalovat tunel
        subprocess.run([WG_EXE, "/uninstalltunnelservice", "MatVPN"], shell=True)
        
        # UI update
        connect_button.configure(state="normal")
        disconnect_button.configure(state="disabled")
        status_label.configure(text="Status: ODPOJENO", text_color="#d35b5b")

def on_closing():
    """Zavření okna křížkem vynutí odpojení."""
    # Pokud je klient připojen, zavoláme disconnect_client před koncem
    if control_socket:
        disconnect_client()
    app.destroy()

# --- GUI ---
app = ctk.CTk()
app.title("MatVPN Control Panel")
app.geometry("400x300")
app.protocol("WM_DELETE_WINDOW", on_closing)

# Nadpis
title_label = ctk.CTkLabel(app, text="MatVPN Client", font=("Roboto", 24, "bold"))
title_label.pack(pady=20)

# Status
status_label = ctk.CTkLabel(app, text="Status: ODPOJENO", text_color="#d35b5b", font=("Roboto", 14, "bold"))
status_label.pack(pady=10)

# Tlačítka
connect_button = ctk.CTkButton(app, text="PŘIPOJIT", command=connect_client, 
                               fg_color="#2fa572", hover_color="#218358", width=200, height=40)
connect_button.pack(pady=10)

disconnect_button = ctk.CTkButton(app, text="ODPOJIT", command=disconnect_client, 
                                  state="disabled", fg_color="#d35b5b", hover_color="#8e3e3e", width=200, height=40)
disconnect_button.pack(pady=10)

if __name__ == "__main__":
    app.mainloop()