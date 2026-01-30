from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

LABELS = ["내과", "이비인후과", "피부과", "정형외과", "신경과"]


class DeptRecommender:
    def __init__(self):
        base_dir = Path(__file__).resolve().parents[2]
        model_dir = base_dir / "artifacts" / "dept_model"

        if not model_dir.exists():
            raise FileNotFoundError(
                f"학습된 모델을 찾을 수 없습니다: {model_dir}\n"
                f"먼저 train_dept.py로 파인튜닝을 실행하세요."
            )

        self.tokenizer = AutoTokenizer.from_pretrained(str(model_dir))

        # config는 from_pretrained로 로드
        self.model = AutoModelForSequenceClassification.from_pretrained(str(model_dir))

        # 저장한 pytorch_model.bin을 강제로 로드 (버전/윈도우 이슈 회피)
        bin_path = model_dir / "pytorch_model.bin"
        if bin_path.exists():
            state_dict = torch.load(str(bin_path), map_location="cpu")
            self.model.load_state_dict(state_dict)

        self.model.eval()

    def recommend(self, text: str, top_k: int = 2):
        if not text or not text.strip():
            return ["내과"]

        inputs = self.tokenizer(
            text,
            return_tensors="pt",
            truncation=True,
            padding=True,
            max_length=64,
        )

        with torch.no_grad():
            outputs = self.model(**inputs)
            logits = outputs.logits[0]

        probs = torch.softmax(logits, dim=-1)

        k = min(top_k, len(LABELS))
        top = torch.topk(probs, k=k)

        return [LABELS[i] for i in top.indices.tolist()]
