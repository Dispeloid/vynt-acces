"""Lance VYNT Acces en local : python web/serveur.py, puis ouvrir http://127.0.0.1:8000

Par défaut, le serveur n'écoute que sur cette machine (127.0.0.1) : personne d'autre sur le réseau
ne peut lancer d'analyse, et les adresses du réseau local restent permises (tester un site en développement).
Dès qu'il écoute sur le réseau (--hote 0.0.0.0, image Docker), ces adresses sont refusées, sauf
VYNT_ADRESSES_PRIVEES=autoriser (voir scripts/reseau.py).
"""
import argparse
import ipaddress
import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Serveur web de VYNT Acces")
    ap.add_argument("--hote", default="127.0.0.1", help="Adresse d'écoute (défaut : cette machine seulement)")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    try:
        locale = a.hote == "localhost" or ipaddress.ip_address(a.hote).is_loopback
    except ValueError:
        locale = False
    os.environ.setdefault("VYNT_ADRESSES_PRIVEES", "autoriser" if locale else "refuser")
    if os.environ["VYNT_ADRESSES_PRIVEES"] == "refuser":
        print("Adresses du réseau local refusées (installation partagée).")
    if a.hote in ("0.0.0.0", "::"):
        print(f"VYNT Acces : à l'écoute sur le réseau, port {a.port} (dans Docker : le port publié par compose.yaml)")
    else:
        print(f"VYNT Acces : ouvrir http://{a.hote}:{a.port}")
    uvicorn.run("app:app", host=a.hote, port=a.port, app_dir=str(Path(__file__).resolve().parent))
