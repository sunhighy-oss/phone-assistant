import json
import os
from pathlib import Path


def load(path):
    path = Path(path).expanduser().resolve()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        config = {
            'port': 8765, 'llm_url': 'http://127.0.0.1:8081',
            'vision_url': 'http://127.0.0.1:8082', 'model': 'local-assistant',
            'vision_model': 'local-vision', 'backend': 'termux',
            'music_dir': str(Path.home() / 'storage/shared/Music'),
            'whisper_bin': str(Path.home() / 'whisper.cpp/build/bin/whisper-cli'),
            'whisper_model': str(Path.home() / 'whisper.cpp/models/ggml-small.bin'),
            'llama_bin': str(Path.home() / 'llama.cpp/build/bin/llama-server'),
            'llama_model': str(Path.home() / 'llama.cpp/qwen2.5-1.5b.gguf'),
            'context': 2048, 'threads': 4, 'ocr_languages': 'chi_sim+eng',
            'record_seconds': 6, 'session_timeout': 600,
            'speak': True
        }
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
        os.chmod(str(path), 0o600)
    config = json.loads(path.read_text())
    config['config_file'] = str(path)
    config['data_dir'] = str(path.parent / 'data')
    Path(config['data_dir']).mkdir(exist_ok=True)
    return config
