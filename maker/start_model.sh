#!/bin/bash
# Install Ollama on the GitHub machine, start it and fetch the open text model.
#   bash maker/start_model.sh        start
#   bash maker/start_model.sh stop   stop it, so the next steps have the whole machine
if [ "$1" = stop ]; then
  sudo systemctl stop ollama 2>/dev/null; sudo pkill -x ollama; exit 0
fi
set -e
if [ ! -e /maker-swap ]; then  # only a safety net: the models fit in memory
  sudo fallocate -l 6G /maker-swap && sudo chmod 600 /maker-swap && sudo mkswap /maker-swap >/dev/null && sudo swapon /maker-swap
fi
# A model larger than the memory starved the machine until GitHub lost contact with it (1 run in 3).
# So the models are chosen to fit, and may never take all memory, processor or disk.
sudo mkdir -p /etc/systemd/system/ollama.service.d
sudo tee /etc/systemd/system/ollama.service.d/limits.conf >/dev/null <<'L'
[Service]
Environment=OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1
# do not keep old prompts in memory: that grew until the machine was full
Environment=LLAMA_ARG_CACHE_RAM=0 LLAMA_ARG_CTX_CHECKPOINTS=1
MemoryMax=13G
CPUWeight=20
IOWeight=20
OOMScoreAdjust=500
L
for i in 1 2 3; do
  curl -fsSL --retry 5 --retry-all-errors https://ollama.com/install.sh -o /tmp/ollama.sh && sh /tmp/ollama.sh >/tmp/ollama.log 2>&1 && break
  sleep 10
done
command -v ollama >/dev/null || { echo "::error::The text model could not be installed"; exit 1; }
sudo systemctl daemon-reload && sudo systemctl restart ollama
for i in $(seq 60); do curl -fs http://127.0.0.1:11434/api/version && break; sleep 1; done
if [ "${MAKER_MODEL:?}" = writer ]; then  # gemma4 26b in a build of 11.3 GB
  URL=https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF/resolve/main/gemma-4-26B-A4B-it-UD-IQ3_S.gguf
  curl -fsSL --retry 5 --retry-all-errors -o /tmp/writer.gguf "$URL" || { echo "::error::The text model could not be downloaded. Try again."; exit 1; }
  printf 'FROM /tmp/writer.gguf\nTEMPLATE {{ .Prompt }}\nRENDERER gemma4\nPARSER gemma4\nPARAMETER top_k 64\nPARAMETER top_p 0.95\n' > /tmp/Modelfile
  ollama create writer -f /tmp/Modelfile >/tmp/pull.log 2>&1 || { tail -5 /tmp/pull.log; exit 1; }
  rm /tmp/writer.gguf
else
  for i in 1 2 3; do ollama pull "$MAKER_MODEL" >/tmp/pull.log 2>&1 && break; sleep 10; done
fi
ollama list
systemctl show ollama -p MemoryMax
