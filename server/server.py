import socket
import threading
import os
import base64
import json
import subprocess
import sys
import queue 
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import x25519

# --- KONFIGURACE ---
HEADER = 256
SERVER_ADDR = "0.0.0.0"  
PORT_CONTROL = 51821            
FORMAT = 'utf-8'
DISCONNECT_MESSAGE = "!DISCONNECT"

# --- WIREGUARD NASTAVENÍ ---
SERVER_ENDPOINT = "server_public_ip_here" 
WG_PORT = 51820
KEY_PATH = "/etc/wireguard/server.key"

# --- IP POOL MANAGEMENT ---
ip_pool = queue.Queue()
for i in range(2, 255):
    ip_pool.put(f"10.0.0.{i}")

def sync_and_get_pubkey():
    """Vezme klíč ze souboru, nahraje ho do wg0 a vrátí public key pro klienty."""
    try:
        if not os.path.exists(KEY_PATH):
            print(f"[ERROR] Soubor s klíčem {KEY_PATH} neexistuje!")
            sys.exit(1)
            
        with open(KEY_PATH, "r") as f:
            priv_key = f.read().strip()

        # Vynucení klíče v rozhraní wg0
        subprocess.run(["sudo", "wg", "set", "wg0", "private-key", KEY_PATH, "listen-port", str(WG_PORT)], check=True)

        # Výpočet veřejného klíče
        priv_bytes = base64.b64decode(priv_key)
        private_key_obj = x25519.X25519PrivateKey.from_private_bytes(priv_bytes)
        public_key_obj = private_key_obj.public_key()
        pub_bytes = public_key_obj.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw
        )
        return base64.b64encode(pub_bytes).decode('utf-8')
    except Exception as e:
        print(f"[ERROR] Chyba při synchronizaci klíčů: {e}")
        sys.exit(1)

SERVER_PUBLIC_KEY = sync_and_get_pubkey() 

def generate_client_keys():
    """Generuje pár klíčů ."""
    private_key = x25519.X25519PrivateKey.generate()
    public_key = private_key.public_key()
    
    priv_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption()
    )
    pub_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw
    )
    return base64.b64encode(priv_bytes).decode(FORMAT), base64.b64encode(pub_bytes).decode(FORMAT)

def register_wg_peer(public_key, virtual_ip):
    """Zaregistruje nového klienta do WireGuardu."""
    try:
        subprocess.run([
            "sudo", "wg", "set", "wg0", 
            "peer", public_key, 
            "allowed-ips", f"{virtual_ip}/32"
        ], check=True)
        return True
    except Exception as e:
        print(f"[ERROR] Registrace peera selhala: {e}")
        return False

def unregister_wg_peer(public_key):
    """Odstraní klienta z WireGuardu při odpojení."""
    try:
        subprocess.run(["sudo", "wg", "set", "wg0", "peer", public_key, "remove"], check=True)
        print(f"[WG] Peer {public_key[:10]}... byl odstraněn.")
    except Exception as e:
        print(f"[ERROR] Odstranění peera selhalo: {e}")

def send_msg(conn, msg):
    """Pomocná funkce pro posílání zpráv s hlavičkou o délce."""
    message = msg.encode(FORMAT)
    msg_length = len(message)
    send_length = str(msg_length).encode(FORMAT).ljust(HEADER)
    conn.send(send_length)
    conn.send(message)

def handle_client(conn, addr):
    print(f"[NEW CONNECTION] {addr} připojen.")
    
    # 1. Získání IP z poolu
    try:
        client_ip = ip_pool.get_nowait()
    except queue.Empty:
        print(f"[REJECT] Pool adres je plný. Odmítám {addr}")
        conn.close()
        return

    client_priv, client_pub = generate_client_keys()

    if register_wg_peer(client_pub, client_ip):
        # 2. Sestavení a odeslání konfigurace
        config_payload = {
            "status": "OK",
            "client_ip": client_ip,
            "client_private_key": client_priv,
            "server_public_key": SERVER_PUBLIC_KEY,
            "endpoint": f"{SERVER_ENDPOINT}:{WG_PORT}",
            "dns": "8.8.8.8, 1.1.1.1"
        }
        send_msg(conn, json.dumps(config_payload))
        print(f"[SUCCESS] Konfigurace odeslána pro {client_ip}")

        # 3. Čekání na zprávy od klienta (včetně odpojení)
        connected = True
        while connected:
            try:
                msg_len_raw = conn.recv(HEADER).decode(FORMAT).strip()
                if not msg_len_raw: break
                
                msg = conn.recv(int(msg_len_raw)).decode(FORMAT)
                
                if msg == DISCONNECT_MESSAGE:
                    print(f"[DISCONNECT] Klient {addr} žádá o korektní odpojení.")
                    
                    # --- HANDSHAKE: Odeslání potvrzení (ACK) ---
                    ack_data = json.dumps({"status": "ACK"})
                    send_msg(conn, ack_data)
                    connected = False
            except:
                connected = False

        # 4. Úklid po odpojení
        unregister_wg_peer(client_pub)
        ip_pool.put(client_ip) 
        print(f"[CLEANUP] IP {client_ip} vrácena do poolu. Spojení s {addr} uzavřeno.")
    
    conn.close()

def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((SERVER_ADDR, PORT_CONTROL))
    server.listen()
    print(f"[LISTENING] MatVPN Control Plane běží na portu {PORT_CONTROL}")
    while True:
        conn, addr = server.accept()
        threading.Thread(target=handle_client, args=(conn, addr)).start()

if __name__ == "__main__":
    start_server()