"""
setup.py — Run this ONCE before anything else.
Creates the data/ folder, initializes the encrypted SQLite DB,
and verifies everything is working.

Usage:
    python setup.py
    python setup.py --password mypassword
"""

import os
import sys
import argparse
from pathlib import Path

def main(password: str = "attention_mapper_default"):
    print("\n╔══════════════════════════════════════╗")
    print("║   Attention Mapper — First-Time Setup ║")
    print("╚══════════════════════════════════════╝\n")

    # 1. Create folders
    for folder in ["data", "dashboard"]:
        Path(folder).mkdir(parents=True, exist_ok=True)
        print(f"  ✓ Created folder: {folder}/")

    # 2. Init cipher + DB
    import database as db
    db.init_cipher(password)
    db.init_db()
    print(f"  ✓ Database created: data/attention.db")
    print(f"  ✓ Encryption key derived (PBKDF2 + AES-256)")
    print(f"  ✓ Salt file created: data/.salt")

    # 3. Verify tables exist
    import sqlite3
    conn = sqlite3.connect("data/attention.db")
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    conn.close()
    table_names = [t[0] for t in tables]
    print(f"  ✓ Tables: {', '.join(table_names)}")

    # 4. Test encrypt/decrypt round-trip
    test_val = "TestApp - Window Title"
    encrypted = db.encrypt(test_val)
    decrypted = db.decrypt(encrypted)
    assert decrypted == test_val, "Encryption round-trip failed!"
    print(f"  ✓ Encryption test passed")

    # 5. Write .gitignore to protect key files
    gitignore = Path(".gitignore")
    ignore_lines = ["data/.salt", "data/.keyfile", "data/attention.db", "__pycache__/", "*.pyc"]
    if not gitignore.exists():
        gitignore.write_text("\n".join(ignore_lines) + "\n")
        print(f"  ✓ .gitignore created (protects encryption keys)")

    print(f"\n  Password used: {'(default)' if password == 'attention_mapper_default' else '(custom)'}")
    print(f"\n  ⚠  Keep the same password for all future runs!")
    print(f"\n{'─'*44}")
    print(f"  Setup complete! Now run:")
    print(f"\n    python main.py --duration 30")
    print(f"\n  Or test the dashboard instantly:")
    print(f"\n    python generate_sample.py")
    print(f"    # then open dashboard/index.html")
    print(f"{'─'*44}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--password", type=str, default="attention_mapper_default",
                        help="Encryption password (use the same one every run)")
    args = parser.parse_args()
    main(args.password)