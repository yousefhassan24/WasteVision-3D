import os
import json
import hashlib
import random
from PIL import Image

# المسارات
RAW_DATASETS_DIR = r"D:\My career\مسابقة إدارة المخلفات الجامعية\AI-Based-Smart\datasets"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
READY_DIR = os.path.join(BASE_DIR, "dataset_ready")

VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
RANDOM_SEED = 42
MAX_IMAGES_PER_CLASS = 4500  # سقف لتوازن الفئات (خاصة textile و glass)

# خريطة دمج المجلدات الـ 18 إلى 9 فئات نظيفة
FOLDER_TO_CLASS = {
    "plastic": "plastic",
    "metal": "metal",
    "paper": "paper",
    "cardboard": "cardboard",
    "glass": "glass",
    "textile": "textile",
    "textile trash": "textile",
    "organic": "organic",
    "food organics": "organic",
    "vegetation": "organic",
    "trash": "trash",
    "miscellaneous trash": "trash",
    "battery": "battery",
}

# ربط كل فئة من الـ 9 بفتحة السلة الـ 3D
CLASS_TO_BIN = {
    "plastic": "Plastic",
    "metal": "Metal",
    "paper": "Paper",
    "cardboard": "Paper",
    "glass": "General",
    "textile": "General",
    "organic": "General",
    "trash": "General",
    "battery": "General",
}

def get_file_md5(filepath):
    hasher = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()

def prepare():
    random.seed(RANDOM_SEED)
    seen_hashes = set()
    duplicates_removed = 0
    class_files = {cls: [] for cls in CLASS_TO_BIN.keys()}

    print("🔍 جاري تجميع الصور وحذف التكرار (MD5 Deduplication)...")

    for root, _, files in os.walk(RAW_DATASETS_DIR):
        # تجاهل مجلد archive غير المصنف
        if "archive" in root.lower().split(os.sep):
            continue

        folder_name = os.path.basename(root).strip().lower()
        if folder_name not in FOLDER_TO_CLASS:
            continue

        target_class = FOLDER_TO_CLASS[folder_name]

        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in VALID_EXTS:
                continue

            fpath = os.path.join(root, fname)
            file_hash = get_file_md5(fpath)
            if file_hash in seen_hashes:
                duplicates_removed += 1
                continue

            seen_hashes.add(file_hash)
            class_files[target_class].append(fpath)

    print(f"🧹 تم حذف {duplicates_removed:,} صورة مكررة تماماً.")
    print("\n📦 توزيع الصور الفريدة بعد التنظيف والتوازن:")

    splits = ["train", "val", "test"]
    for s in splits:
        for cls in class_files.keys():
            os.makedirs(os.path.join(READY_DIR, s, cls), exist_ok=True)

    summary = {}
    for cls, paths in sorted(class_files.items()):
        random.shuffle(paths)
        if len(paths) > MAX_IMAGES_PER_CLASS:
            paths = paths[:MAX_IMAGES_PER_CLASS]

        n = len(paths)
        n_train = int(n * 0.80)
        n_val = int(n * 0.10)

        split_map = {
            "train": paths[:n_train],
            "val": paths[n_train:n_train + n_val],
            "test": paths[n_train + n_val:],
        }

        summary[cls] = {s: len(p) for s, p in split_map.items()}
        print(f"  - {cls:<12} -> Total: {n:<5} | Train: {len(split_map['train']):<5} | Val: {len(split_map['val']):<4} | Test: {len(split_map['test']):<4}")

        for split_name, sp_paths in split_map.items():
            for idx, src_path in enumerate(sp_paths):
                dst_path = os.path.join(READY_DIR, split_name, cls, f"{cls}_{idx:05d}.jpg")
                with Image.open(src_path) as img:
                    if img.mode != "RGB":
                        img = img.convert("RGB")
                    img.save(dst_path, "JPEG", quality=92)

    # حفظ ملف الربط (Mapping) لاستخدامه في الموديل والسلة الـ 3D لاحقاً
    config = {
        "classes": sorted(list(CLASS_TO_BIN.keys())),
        "class_to_bin": CLASS_TO_BIN,
        "dataset_splits": summary,
    }
    config_path = os.path.join(BASE_DIR, "project_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

    print(f"\n✅ تم تجهيز الداتا بالكامل في: {READY_DIR}")
    print(f"⚙️ تم حفظ إعدادات الربط في: {config_path}")

if __name__ == "__main__":
    prepare()