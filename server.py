 
"""
Server:
Initializes storage, binds the TCP socket, and spawns 
multithreaded worker threads for incoming client connections. 
Also uses Fernet encryption key and authenticates clients.
"""
import os
import socket
import threading
import json
from cryptography.fernet import Fernet
from getpass import getpass

from config import HOST, PORT
from storage import init, CONNECTIONS, lock
from handler import handle

# define secret key
KEY_FILE = "secret.key"

def load_or_create_key():
    # Generates a Fernet key. A new key is created if one doesn't exist.

    if not os.path.exists(KEY_FILE):
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as f:
            f.write(key)
        return key
    with open(KEY_FILE, "rb") as f:
        return f.read()

# Create an instance of the Fernet class with the key
fernet = Fernet(load_or_create_key())

def encrypt_password(plain_password):
    return fernet.encrypt(plain_password.encode())

def decrypt_password(encrypted_password):
    return fernet.decrypt(encrypted_password).decode()


# The three authorized accouts (for demo purposes, with differnt access restrictions)
USERS_FILE = "users.json" # name of the file where user accounts and enc passwords are saved so they are not hardcoded

def load_or_create_users():
    """Loads encrypted user accounts from disk, or prompts to set them up on first run."""
    if not os.path.exists(USERS_FILE):
        print("No users.json found. Create passwords for the 3 roles:")
        users = {}
        for username, role in [("admin", "admin"), ("user", "user"), ("guest", "guest")]: #loops through the accounts and their matching permissions
            pw = getpass(f"Set password for '{username}' ({role}): ").strip()
            # Encrypt password and store as string in the json
            users[username] = {
                "password": encrypt_password(pw).decode(),
                "role": role
            }
        with open(USERS_FILE, "w") as f:
            json.dump(users, f, indent=4) # format with 4-space indentation
        print("[SETUP] Saved encrypted accounts to users.json\n")
        return users

    with open(USERS_FILE, "r") as f:
        return json.load(f)

USERS = load_or_create_users()

def client_session(sock, addr):
    """Authenticates the client first, assigns their role, then hands off to handler."""
    try:
        # Receive login message: "LOGIN:<username>:<encrypted_password>"
        auth_msg = sock.recv(1024).decode().strip()
        if not auth_msg.startswith("LOGIN:"):
            sock.sendall(b"LOGIN_FAIL: Authentication required.")
            sock.close()
            return

        _, username, enc_pw = auth_msg.split(":", 2) 
        # sends the string in the specified format.
        # Splits the string at the colons (:)

        print(f"[AUTH] Received encrypted password for '{username}': {enc_pw}")
        #show ecrypted password for demo purposes

        user_record = USERS.get(username)
        # searches USERS for a key matching the username

        # Decrypt both stored and incoming passwords to verify that they match
        if not user_record or decrypt_password(user_record["password"]) != decrypt_password(enc_pw.encode()):
            sock.sendall(b"LOGIN_FAIL: Invalid username or password.")
            print(f"[AUTH FAILED] Failed login attempt from {addr[0]}:{addr[1]}")
            sock.close()
            return

        role = user_record["role"]

        # Register authenticated client (thread safe)
        with lock:
            CONNECTIONS[addr] = {"user": username, "role": role}

        sock.sendall(f"LOGIN_OK:{role}".encode())
        print(f"[AUTH SUCCESS] {username} ({role}) connected from {addr[0]}:{addr[1]}")

        # send the verified session to handler.py
        handle(sock, addr)

    except Exception as e:
        print(f"[AUTH ERROR] Error authenticating {addr[0]}:{addr[1]}: {e}")
        sock.close()

def main():
    # Setup directories and metadata
    init()
    # Create TCP socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    
    # SO_REUSEADDR allows port reuse after restarting the server
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    s.bind((HOST, PORT))
    s.listen(10)
    print(f"[SERVER STARTED] Listening on {HOST}:{PORT}")
    
    try:
        while True:
            # Accept incoming client connections
            sock, addr = s.accept()
            print(f"[CONNECTION] Accepted connection from {addr[0]}:{addr[1]}")
            
                
            # a new thread to authenticate first, then handle this client at the same time
            threading.Thread(target=client_session, args=(sock, addr), daemon=True).start()
            
    except KeyboardInterrupt:
        print("\n[SHUTDOWN] Server shutting down gracefully...")
    finally:
        s.close()

if __name__ == "__main__":
    main()