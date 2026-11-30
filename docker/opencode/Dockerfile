FROM ollama/ollama:latest

ENV OLLAMA_HOST=0.0.0.0
ENV OLLAMA_KEEP_ALIVE=24h

EXPOSE 11434

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD ollama list || exit 1

COPY start.sh /start.sh
RUN chmod +x /start.sh

ENTRYPOINT ["/start.sh"]
