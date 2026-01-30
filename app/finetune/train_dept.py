print("TRAIN SCRIPT START")

import json
import os
from pathlib import Path

import numpy as np
import torch
from datasets import Dataset
from sklearn.metrics import accuracy_score
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
)

# =========================
# 1. 기본 설정
# =========================
LABELS = ["내과", "이비인후과", "피부과", "정형외과", "신경과"]
label2id = {l: i for i, l in enumerate(LABELS)}
id2label = {i: l for i, l in enumerate(LABELS)}

MODEL_NAME = "klue/roberta-base"

# 프로젝트 루트 경로 고정
BASE_DIR = Path(__file__).resolve().parents[2]  # ai_hackathon
DATA_DIR = BASE_DIR / "app" / "data"
OUTPUT_DIR = BASE_DIR / "artifacts" / "dept_model"

TRAIN_PATH = DATA_DIR / "train.jsonl"
VALID_PATH = DATA_DIR / "valid.jsonl"

print("BASE_DIR:", BASE_DIR)
print("TRAIN_PATH exists:", TRAIN_PATH.exists())
print("VALID_PATH exists:", VALID_PATH.exists())


# =========================
# 2. 데이터 로딩
# =========================
def load_jsonl(path: Path) -> Dataset:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            rows.append(
                {
                    "text": obj["text"].strip(),
                    # ✅ Trainer 호환성 위해 label -> labels 로 통일
                    "labels": label2id[obj["label"]],
                }
            )
    return Dataset.from_list(rows)


train_ds = load_jsonl(TRAIN_PATH)
valid_ds = load_jsonl(VALID_PATH)

print(f"Loaded train={len(train_ds)}, valid={len(valid_ds)}")

# =========================
# 3. 토크나이저
# =========================
print("Loading tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)


def tokenize(batch):
    return tokenizer(
        batch["text"],
        truncation=True,
        padding="max_length",  # 고정 길이 패딩(그대로 유지)
        max_length=64,
    )


train_ds = train_ds.map(tokenize, batched=True)
valid_ds = valid_ds.map(tokenize, batched=True)

# ✅ labels 컬럼 포함해서 torch 텐서로
train_ds.set_format(type="torch", columns=["input_ids", "attention_mask", "labels"])
valid_ds.set_format(type="torch", columns=["input_ids", "attention_mask", "labels"])

# =========================
# 4. 모델
# =========================
print("Loading model...")
model = AutoModelForSequenceClassification.from_pretrained(
    MODEL_NAME,
    num_labels=len(LABELS),
    label2id=label2id,
    id2label=id2label,
)


# =========================
# 5. 평가 지표
# =========================
def compute_metrics(eval_pred):
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    return {"accuracy": accuracy_score(labels, preds)}


# =========================
# 6. 학습 설정
# =========================
training_args = TrainingArguments(
    output_dir=str(OUTPUT_DIR),
    eval_strategy="epoch",
    save_strategy="no",  # ✅ 중간 체크포인트 저장 끔 (윈도우 mmap 충돌 회피)
    num_train_epochs=3,
    per_device_train_batch_size=16,
    per_device_eval_batch_size=16,
    learning_rate=2e-5,
    weight_decay=0.01,
    logging_steps=10,
    load_best_model_at_end=False,  # ✅ save_strategy=no면 best_model 선택 불가라 같이 끔
    report_to="none",
)

# ✅ tokenizer 인자 대신 data_collator로 패딩/배치 구성 담당
data_collator = DataCollatorWithPadding(tokenizer=tokenizer)

# =========================
# 7. Trainer
# =========================
trainer = Trainer(
    model=model,
    args=training_args,
    train_dataset=train_ds,
    eval_dataset=valid_ds,
    data_collator=data_collator,
    compute_metrics=compute_metrics,
)

# =========================
# 8. 학습 시작
# =========================
print("START TRAINING")
trainer.train()

# =========================
# 9. 모델 저장 (safetensors 대신 .bin으로 강제 저장)
# =========================
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# config + tokenizer 저장 (HF 표준)
trainer.model.config.save_pretrained(str(OUTPUT_DIR))
tokenizer.save_pretrained(str(OUTPUT_DIR))

# ✅ Windows safetensors(mmap) 이슈 회피: pytorch_model.bin으로 저장
torch.save(
    trainer.model.state_dict(), os.path.join(str(OUTPUT_DIR), "pytorch_model.bin")
)
print("Saved as pytorch_model.bin (no safetensors)")

print("TRAINING DONE")
print("MODEL SAVED TO:", OUTPUT_DIR)
