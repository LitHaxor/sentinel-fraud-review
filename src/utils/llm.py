import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

QUESTION = "Is this transaction fraud? Answer yes or no."


def pick_device():
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def build_prompt(text):
    return f"{text}\n{QUESTION}\nAnswer:"


def load(base_model, adapter_dir=None, device=None):
    device = device or pick_device()
    tokenizer = AutoTokenizer.from_pretrained(base_model)
    # Left padding keeps the last prompt token at position -1 for every row.
    tokenizer.padding_side = "left"
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dtype = torch.float32 if device == "cpu" else torch.bfloat16
    model = AutoModelForCausalLM.from_pretrained(base_model, dtype=dtype).to(device)
    if adapter_dir:
        model = PeftModel.from_pretrained(model, adapter_dir)
    model.eval()
    return tokenizer, model


def answer_ids(tokenizer):
    no_id = tokenizer.encode(" no", add_special_tokens=False)[0]
    yes_id = tokenizer.encode(" yes", add_special_tokens=False)[0]
    return no_id, yes_id


def answer_logits(tokenizer, model, texts):
    """Logits for the next word being " no" or " yes", one row per text."""
    no_id, yes_id = answer_ids(tokenizer)
    prompts = [build_prompt(text) for text in texts]
    batch = tokenizer(prompts, return_tensors="pt", padding=True).to(model.device)
    logits = model(**batch, logits_to_keep=1).logits[:, -1, :]
    return logits[:, [no_id, yes_id]].float()


@torch.no_grad()
def fraud_probability(tokenizer, model, texts, batch_size=32):
    probabilities = []
    for start in range(0, len(texts), batch_size):
        logits = answer_logits(tokenizer, model, texts[start : start + batch_size])
        probabilities.extend(torch.softmax(logits, dim=1)[:, 1].tolist())
    return probabilities


@torch.no_grad()
def chat(tokenizer, model, messages, max_new_tokens=250):
    """Free text from the base model. The fraud adapter is switched off for chat."""
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    batch = tokenizer(prompt, return_tensors="pt").to(model.device)
    settings = {"max_new_tokens": max_new_tokens, "do_sample": False}

    if isinstance(model, PeftModel):
        with model.disable_adapter():
            output = model.generate(**batch, **settings)
    else:
        output = model.generate(**batch, **settings)

    new_tokens = output[0, batch["input_ids"].shape[1] :]
    return tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
