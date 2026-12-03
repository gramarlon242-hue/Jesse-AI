"""Train text responses for the exact Qwen3.5-4B backbone and export an MLP LoRA for llama.cpp."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def export_adapter(weights, target):
    import gguf
    import numpy as np

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        file = Path(temp) / "adapter.gguf"
        writer = gguf.GGUFWriter(file, "qwen35")
        writer.add_type(gguf.GGUFType.ADAPTER)
        writer.add_string("adapter.type", "lora")
        writer.add_float32("adapter.lora.alpha", 8.0)
        pairs = {}
        for name, tensor in weights.items():
            match = re.search(r"\.layers\.(\d+)\.mlp\.down_proj\.lora_([AB])\.weight$", name)
            if not match or tensor.ndim != 2 or not np.isfinite(tensor).all():
                raise ValueError("Onverwachte adaptergewichten: " + name)
            layer, side = match.groups()
            if tensor.shape[0 if side == "A" else 1] != 8:
                raise ValueError("De getrainde adapter heeft een onverwachte rang.")
            pairs.setdefault(layer, set()).add(side)
            writer.add_tensor(f"blk.{layer}.ffn_down.weight.lora_{side.lower()}",
                              tensor)
        if not pairs or any(sides != {"A", "B"} for sides in pairs.values()):
            raise ValueError("De getrainde adapter is onvolledig.")
        try:
            writer.write_header_to_file()
            writer.write_kv_data_to_file()
            writer.write_tensors_to_file()
        finally:
            writer.close()
        file.replace(target)


BASE = "Qwen/Qwen3.5-4B"
REVISION = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"


def train(examples, target, backend):
    if backend == "cuda":
        from unsloth import FastVisionModel
        model, processor = FastVisionModel.from_pretrained(
            BASE, revision=REVISION, use_exact_model_name=True,
            load_in_4bit=True, max_seq_length=1536, trust_remote_code=False)
    elif backend == "cpu":
        import torch
        from transformers import AutoModelForImageTextToText, AutoTokenizer
        torch.set_num_threads(max(1, min(6, (os.cpu_count() or 2) // 2)))
        model = AutoModelForImageTextToText.from_pretrained(
            BASE, revision=REVISION, dtype=torch.bfloat16, trust_remote_code=False)
        processor = AutoTokenizer.from_pretrained(BASE, revision=REVISION, trust_remote_code=False)
    else:
        raise ValueError("Onbekende trainingsengine.")
    modules = [name for name, _ in model.named_modules()
               if re.search(r"\.layers\.\d+\.mlp\.down_proj$", name)
               and not {"visual", "mtp"}.intersection(name.split("."))]
    if not modules:
        raise ValueError("De verwachte taallagen ontbreken.")
    if backend == "cuda":
        model = FastVisionModel.get_peft_model(model, target_modules=modules, r=8, lora_alpha=8,
                                               lora_dropout=0, bias="none", random_state=3407)
        FastVisionModel.for_training(model)
    else:
        from peft import get_peft_model, LoraConfig
        torch.manual_seed(3407)
        model = get_peft_model(model, LoraConfig(target_modules=modules, r=8, lora_alpha=8, bias="none"))
        model.train()
    import torch

    tokenizer = getattr(processor, "tokenizer", processor)
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=0.0001)
    for index, row in enumerate(examples, 1):
        print(f"JESSE_PROGRESS Voorbeeld {index} van {len(examples)} trainen op {backend.upper()}.", flush=True)
        prompt = tokenizer.apply_chat_template([{"role": "user", "content": row["vraag"]}],
                    tokenize=False, add_generation_prompt=True, enable_thinking=False)
        inputs = tokenizer.encode(prompt, add_special_tokens=False)
        reply = tokenizer.encode(row["antwoord"], add_special_tokens=False) + [tokenizer.eos_token_id]
        if len(inputs) + len(reply) > 1536:
            raise ValueError("Kort dit trainingsvoorbeeld in tot 1536 tokens.")
        ids = torch.tensor([inputs + reply], device=model.device)
        labels = ids.clone()
        labels[:, :len(inputs)] = -100
        loss = model(input_ids=ids, labels=labels, use_cache=False).loss
        if not torch.isfinite(loss):
            raise ValueError("De trainingsberekening is mislukt.")
        loss.backward()
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
    from peft import get_peft_model_state_dict
    weights = {name: tensor.detach().cpu().half().contiguous().numpy()
               for name, tensor in get_peft_model_state_dict(model).items()}
    print("JESSE_PROGRESS Getrainde antwoorden opslaan.", flush=True)
    export_adapter(weights, target)


def prepare_and_train(uv, examples, target):
    env_dir = target.parent / "python-env"
    python = env_dir / "Scripts" / "python.exe"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if not python.is_file():
        subprocess.run([uv, "venv", "--python", "3.12", str(env_dir)], check=True, creationflags=flags)
    print("JESSE_PROGRESS Trainingssoftware voorbereiden.", flush=True)
    pip = [uv, "pip", "install", "--python", str(python), "--torch-backend", "auto"]
    subprocess.run([*pip, "torch==2.14.1"], check=True, creationflags=flags)
    probe = subprocess.check_output([str(python), "-c",
        "import torch; print('cuda' if torch.version.cuda and torch.cuda.is_available() else 'cpu')"],
        text=True, creationflags=flags).strip()
    if probe not in ("cpu", "cuda"):
        raise ValueError("De trainingsengine kon niet worden bepaald.")
    requirements = Path(__file__).with_name("training-windows.txt" if probe == "cuda" else "training-cpu.txt")
    subprocess.run([*pip, "--requirements", str(requirements)], check=True, creationflags=flags)
    print(f"JESSE_PROGRESS Het 4B-basismodel laden voor {probe.upper()}.", flush=True)
    subprocess.run([str(python), __file__, probe, str(examples), str(target)], check=True, creationflags=flags)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--prepare":
        prepare_and_train(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        train(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), Path(sys.argv[3]), sys.argv[1])
