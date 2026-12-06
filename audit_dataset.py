import os
import json
from collections import Counter, defaultdict
from PIL import Image
import matplotlib.pyplot as plt

# المسار الفعلي للداتا سيت على جهازك
DATASET_DIR = r"D:\My career\مسابقة إدارة المخلفات الجامعية\AI-Based-Smart\datasets"
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

def audit_dataset(root_dir):
    if not os.path.exists(root_dir):
        print(f"[ERROR] المسار غير موجود: {root_dir}")
        return

    class_counts = Counter()
    relative_folder_counts = Counter()
    ext_counts = Counter()
    mode_counts = Counter()
    resolutions = Counter()
    corrupted_files = []
    total_valid = 0

    print("🔍 جاري فحص الداتا سيت... (قد يستغرق دقيقة حسب حجم الصور)\n")

    for current_root, dirs, files in os.walk(root_dir):
        image_files = [f for f in files if os.path.splitext(f)[1].lower() in VALID_EXTS]
        if not image_files:
            continue

        class_name = os.path.basename(current_root)
        rel_path = os.path.relpath(current_root, root_dir)

        for fname in image_files:
            fpath = os.path.join(current_root, fname)
            ext = os.path.splitext(fname)[1].lower()
            try:
                with Image.open(fpath) as img:
                    img.verify()  # التأكد إن الصورة مش تالفة
                with Image.open(fpath) as img:
                    w, h = img.size
                    mode = img.mode

                class_counts[class_name] += 1
                relative_folder_counts[rel_path] += 1
                ext_counts[ext] += 1
                mode_counts[mode] += 1
                resolutions[f"{w}x{h}"] += 1
                total_valid += 1
            except Exception as e:
                corrupted_files.append((fpath, str(e)))

    print("=" * 65)
    print(f"✅ إجمالي الصور السليمة: {total_valid:,}")
    print(f"❌ إجمالي الصور التالفة: {len(corrupted_files)}")
    print(f"📂 عدد الفئات المكتشفة (Folder Names): {len(class_counts)}")
    print("=" * 65)

    print("\n📊 توزيع الصور حسب اسم الفئة (Class):")
    print(f"{'Class Name':<28} | {'Count':<10} | {'Percentage':<10}")
    print("-" * 55)
    for cls, count in class_counts.most_common():
        pct = (count / total_valid * 100) if total_valid else 0
        print(f"{cls:<28} | {count:<10,} | {pct:>6.2f}%")

    print("\n📁 الهيكل التفصيلي للمجلدات الفرعية:")
    for rel, count in sorted(relative_folder_counts.items()):
        print(f"  - {rel}: {count:,} صورة")

    print("\n🖼️ أكثر 5 أبعاد صور (Resolutions) تكراراً:")
    for res, count in resolutions.most_common(5):
        print(f"  - {res}: {count:,} صورة")

    print("\n🎨 أنماط الألوان (Color Modes):", dict(mode_counts))
    print("📄 الامتدادات (Extensions):", dict(ext_counts))

    # حفظ التقرير كـ JSON
    report = {
        "total_valid_images": total_valid,
        "corrupted_count": len(corrupted_files),
        "corrupted_files": corrupted_files[:50],
        "class_distribution": dict(class_counts.most_common()),
        "folder_structure": dict(relative_folder_counts),
        "top_resolutions": dict(resolutions.most_common(10)),
        "color_modes": dict(mode_counts),
    }
    report_path = os.path.join(OUTPUT_DIR, "audit_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4, ensure_ascii=False)

    # رسم Chart لتوزيع الفئات
    if class_counts:
        labels = [k for k, _ in class_counts.most_common()][::-1]
        values = [v for _, v in class_counts.most_common()][::-1]

        plt.figure(figsize=(10, max(5, len(labels) * 0.45)))
        bars = plt.barh(labels, values, color="#C83E37")
        plt.xlabel("Number of Images")
        plt.title("WasteVision 3D - Dataset Class Distribution")
        plt.grid(axis="x", linestyle="--", alpha=0.5)

        for bar in bars:
            w = bar.get_width()
            plt.text(w + (total_valid * 0.005), bar.get_y() + bar.get_height()/2,
                     f"{int(w):,}", va="center", fontsize=9)

        plt.tight_layout()
        chart_path = os.path.join(OUTPUT_DIR, "class_distribution.png")
        plt.savefig(chart_path, dpi=150)
        print(f"\n📈 تم حفظ الرسم البياني في: {chart_path}")
        print(f"📝 تم حفظ التقرير التفصيلي في: {report_path}")

if __name__ == "__main__":
    audit_dataset(DATASET_DIR)