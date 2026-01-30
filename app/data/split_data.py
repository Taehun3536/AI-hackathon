import json
import random
from collections import defaultdict

RANDOM_SEED = 42
TRAIN_RATIO = 0.8

random.seed(RANDOM_SEED)


def main():
    with open("all.jsonl", "r", encoding="utf-8") as f:
        lines = [json.loads(l) for l in f if l.strip()]

    by_label = defaultdict(list)
    for row in lines:
        by_label[row["label"]].append(row)

    train, valid = [], []

    for label, items in by_label.items():
        random.shuffle(items)
        cut = int(len(items) * TRAIN_RATIO)
        train.extend(items[:cut])
        valid.extend(items[cut:])

    random.shuffle(train)
    random.shuffle(valid)

    with open("train.jsonl", "w", encoding="utf-8") as f:
        for r in train:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open("valid.jsonl", "w", encoding="utf-8") as f:
        for r in valid:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"train: {len(train)} / valid: {len(valid)}")


if __name__ == "__main__":
    main()
