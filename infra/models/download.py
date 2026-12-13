"""Online provisioning only. Do not mount or process enterprise data."""
import argparse
from huggingface_hub import snapshot_download

MODELS = {
    "llm": "cyankiwi/Qwen3.5-4B-AWQ-4bit",
    "llm-vl8b": "cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit",
    "embedding": "Qwen/Qwen3-Embedding-0.6B",
    "reranker": "Qwen/Qwen3-Reranker-0.6B",
}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=MODELS)
    parser.add_argument("--revision", default="main")
    args = parser.parse_args()
    path = snapshot_download(
        repo_id=MODELS[args.service], revision=args.revision,
        allow_patterns=["*.json", "*.safetensors", "*.jinja", "*.txt",
                        "*.model", "LICENSE*", "README.md"],
    )
    print("Cached snapshot:", path)
    print("Record this revision before the final reproducible deployment.")

if __name__ == "__main__":
    main()
