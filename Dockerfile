# VYNT Acces : image Docker pour un serveur du réseau local. Ce port ne doit jamais être publié sur Internet
# (redirection de port, tunnel ou proxy inverse) : l'outil n'a ni compte ni mot de passe.
#
# Base : l'image officielle de Playwright (Microsoft). Chromium et toutes ses bibliothèques système y sont déjà,
# à la bonne version. La version de Playwright installée par pip doit être exactement la même : un seul réglage,
# PLAYWRIGHT, pour les deux. Pour mettre Playwright à jour, changer ce numéro (une étiquette qui existe sur
# mcr.microsoft.com/playwright/python), puis reconstruire.
ARG PLAYWRIGHT=1.65.3
FROM mcr.microsoft.com/playwright/python:v${PLAYWRIGHT}-noble
ARG PLAYWRIGHT

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VYNT_DONNEES=/donnees \
    VYNT_ADRESSES_PRIVEES=refuser \
    VYNT_FUSEAU=Europe/Paris

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt "playwright==${PLAYWRIGHT}"

COPY . .

# Utilisateur sans droits d'administration (pwuser, prévu par l'image) ; les analyses vont dans le volume /donnees
RUN mkdir -p /donnees && chown pwuser:pwuser /donnees
USER pwuser
VOLUME /donnees

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/sante', timeout=4)" || exit 1

CMD ["python", "web/serveur.py", "--hote", "0.0.0.0", "--port", "8000"]
