# Serveur LASTKEEP (présence + invitations + relais). Aucune dépendance.
#   docker build -t lastkeep-relay -f deploy/Dockerfile .
#   docker run -d --restart unless-stopped -p 7777:7777 lastkeep-relay
FROM python:3.12-slim
WORKDIR /app
COPY relayserver.py .
EXPOSE 7777
CMD ["python", "relayserver.py", "--port", "7777"]
