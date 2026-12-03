# VYNT Acces. Sans authentification : à réserver à un réseau de confiance, ne pas exposer sur Internet.
# PLAYWRIGHT fixe à la fois l'image de base et le paquet pip, qui doivent avoir la même version.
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

# Utilisateur non privilégié fourni par l'image ; données dans le volume /donnees
RUN mkdir -p /donnees && chown pwuser:pwuser /donnees
USER pwuser
VOLUME /donnees

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/sante', timeout=4)" || exit 1

CMD ["python", "web/serveur.py", "--hote", "0.0.0.0", "--port", "8000"]
