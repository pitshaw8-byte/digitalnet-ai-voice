FROM python:3.13-alpine
WORKDIR /app
RUN pip install --no-cache-dir edge-tts==7.4.3 aiohttp==3.14.5
COPY --chmod=0444 server.py voice_api.py index.html api.html openapi.json ./
USER 65534
CMD ["python","-B","server.py"]
