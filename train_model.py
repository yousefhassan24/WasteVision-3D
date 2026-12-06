import os
import json
import time
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import tensorflow as tf
from tensorflow.keras import layers, models
from tensorflow.keras.applications import MobileNetV2
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input
from sklearn.utils.class_weight import compute_class_weight
from sklearn.metrics import classification_report, confusion_matrix, f1_score

# إعدادات المسارات
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
READY_DIR = os.path.join(BASE_DIR, "dataset_ready")
MODELS_DIR = os.path.join(BASE_DIR, "models")
CONFIG_PATH = os.path.join(BASE_DIR, "project_config.json")
os.makedirs(MODELS_DIR, exist_ok=True)

# قراءة أسماء الفئات بالترتيب الموحد من ملف الإعدادات
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)
CLASS_NAMES = config["classes"]
NUM_CLASSES = len(CLASS_NAMES)

IMG_SIZE = (224, 224)
BATCH_SIZE = 32
SEED = 42

print("🖥️ الأجهزة المتاحة للتدريب:", tf.config.list_physical_devices())
print(f"🏷️ الفئات ({NUM_CLASSES}): {CLASS_NAMES}\n")

# 1. تحميل الداتا سيت
train_ds = tf.keras.utils.image_dataset_from_directory(
    os.path.join(READY_DIR, "train"),
    labels="inferred",
    label_mode="categorical",
    class_names=CLASS_NAMES,
    image_size=IMG_SIZE,
    batch_size=BATCH_SIZE,
    shuffle=True,
    seed=SEED,
)

val_ds = tf.keras.utils.image_dataset_from_directory(
    os.path.join(READY_DIR, "val"),
    labels="inferred",
    label_mode="categorical",
    class_names=CLASS_NAMES,
    image_size=IMG_SIZE,
    batch_size=BATCH_SIZE,
    shuffle=False,
)

test_ds = tf.keras.utils.image_dataset_from_directory(
    os.path.join(READY_DIR, "test"),
    labels="inferred",
    label_mode="categorical",
    class_names=CLASS_NAMES,
    image_size=IMG_SIZE,
    batch_size=BATCH_SIZE,
    shuffle=False,
)

# حساب Class Weights لموازنة الفئات أثناء التدريب
y_train_indices = np.concatenate([np.argmax(y.numpy(), axis=1) for _, y in train_ds], axis=0)
weights = compute_class_weight(
    class_weight="balanced",
    classes=np.arange(NUM_CLASSES),
    y=y_train_indices
)
class_weight_dict = {i: float(w) for i, w in enumerate(weights)}
print("⚖️ أوزان الفئات (Class Weights):", {CLASS_NAMES[i]: round(w, 2) for i, w in class_weight_dict.items()})

# Data Augmentation لمحاكاة حركة اليد وزوايا الإضاءة أمام الكاميرا
data_augmentation = tf.keras.Sequential([
    layers.RandomFlip("horizontal"),
    layers.RandomRotation(0.15),
    layers.RandomZoom(0.15),
    layers.RandomContrast(0.12),
], name="augmentation")

AUTOTUNE = tf.data.AUTOTUNE
train_ds_aug = train_ds.map(lambda x, y: (data_augmentation(x, training=True), y), num_parallel_calls=AUTOTUNE).prefetch(AUTOTUNE)
val_ds_opt = val_ds.prefetch(AUTOTUNE)
test_ds_opt = test_ds.prefetch(AUTOTUNE)

# 2. بناء الموديل (MobileNetV2)
base_model = MobileNetV2(input_shape=(224, 224, 3), include_top=False, weights="imagenet")
base_model.trainable = False

inputs = layers.Input(shape=(224, 224, 3))
x = layers.Lambda(preprocess_input, name="mobilenet_preprocess")(inputs)
x = base_model(x, training=False)
x = layers.GlobalAveragePooling2D()(x)
x = layers.BatchNormalization()(x)
x = layers.Dropout(0.35)(x)
x = layers.Dense(256, activation="relu")(x)
x = layers.Dropout(0.25)(x)
outputs = layers.Dense(NUM_CLASSES, activation="softmax")(x)

model = models.Model(inputs, outputs, name="WasteVision_MobileNetV2")

best_model_path = os.path.join(MODELS_DIR, "wastevision_mobilenetv2.keras")
callbacks = [
    tf.keras.callbacks.ModelCheckpoint(best_model_path, monitor="val_accuracy", save_best_only=True, verbose=1),
    tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=4, restore_best_weights=True, verbose=1),
    tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=2, min_lr=1e-6, verbose=1),
]

# 3. المرحلة الأولى: تدريب طبقات التصنيف (8 Epochs)
print("\n🚀 بدء المرحلة الأولى (Feature Extraction)...")
model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
    loss="categorical_crossentropy",
    metrics=["accuracy"]
)
history_1 = model.fit(
    train_ds_aug,
    validation_data=val_ds_opt,
    epochs=8,
    class_weight=class_weight_dict,
    callbacks=callbacks
)

# 4. المرحلة الثانية: Fine-Tuning لآخر 35 طبقة (7 Epochs)
print("\n🔧 بدء المرحلة الثانية (Fine-Tuning)...")
base_model.trainable = True
for layer in base_model.layers[:-35]:
    layer.trainable = False

model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=1e-4),
    loss="categorical_crossentropy",
    metrics=["accuracy"]
)
history_2 = model.fit(
    train_ds_aug,
    validation_data=val_ds_opt,
    epochs=7,
    class_weight=class_weight_dict,
    callbacks=callbacks
)

# تحميل أفضل نسخة محفوظة للتقييم النهائي
best_model = tf.keras.models.load_model(best_model_path, custom_objects={"preprocess_input": preprocess_input})

# 5. التقييم النهائي على Test Set
print("\n📊 جاري تقييم الموديل على مجموعة الاختبار (Test Set)...")
y_true, y_pred = [], []
for images, labels in test_ds_opt:
    preds = best_model.predict(images, verbose=0)
    y_true.extend(np.argmax(labels.numpy(), axis=1))
    y_pred.extend(np.argmax(preds, axis=1))

y_true = np.array(y_true)
y_pred = np.array(y_pred)

test_acc = float(np.mean(y_true == y_pred))
macro_f1 = float(f1_score(y_true, y_pred, average="macro"))
report_text = classification_report(y_true, y_pred, target_names=CLASS_NAMES, digits=4)

# قياس سرعة التنبؤ للصورة الواحدة (Inference Latency)
dummy_frame = np.random.randint(0, 255, (1, 224, 224, 3), dtype=np.uint8).astype(np.float32)
for _ in range(5):
    best_model.predict(dummy_frame, verbose=0)
t0 = time.perf_counter()
for _ in range(30):
    best_model.predict(dummy_frame, verbose=0)
avg_inference_ms = ((time.perf_counter() - t0) / 30.0) * 1000.0

print("=" * 65)
print(f"🎯 دقة الاختبار النهائية (Test Accuracy): {test_acc * 100:.2f}%")
print(f"📈 متوسط F1 Score (Macro F1):          {macro_f1 * 100:.2f}%")
print(f"⚡ زمن التنبؤ للصورة الواحدة:          {avg_inference_ms:.1f} ms")
print("=" * 65)
print("\n📋 تقرير الأداء التفصيلي لكل فئة:\n")
print(report_text)

# حفظ مصفوفة الارتباك (Confusion Matrix)
cm = confusion_matrix(y_true, y_pred)
plt.figure(figsize=(10, 8))
sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=CLASS_NAMES, yticklabels=CLASS_NAMES)
plt.title(f"WasteVision 3D - Confusion Matrix (Acc: {test_acc*100:.2f}%)")
plt.xlabel("Predicted Label")
plt.ylabel("True Label")
plt.tight_layout()
plt.savefig(os.path.join(MODELS_DIR, "confusion_matrix.png"), dpi=150)

# حفظ منحنيات التدريب (Accuracy & Loss)
acc = history_1.history["accuracy"] + history_2.history["accuracy"]
val_acc = history_1.history["val_accuracy"] + history_2.history["val_accuracy"]
loss = history_1.history["loss"] + history_2.history["loss"]
val_loss = history_1.history["val_loss"] + history_2.history["val_loss"]

plt.figure(figsize=(12, 4))
plt.subplot(1, 2, 1)
plt.plot(acc, label="Train Acc")
plt.plot(val_acc, label="Val Acc")
plt.axvline(len(history_1.history["accuracy"]) - 1, color="red", linestyle="--", label="Fine-Tuning Start")
plt.title("Model Accuracy")
plt.legend()

plt.subplot(1, 2, 2)
plt.plot(loss, label="Train Loss")
plt.plot(val_loss, label="Val Loss")
plt.axvline(len(history_1.history["loss"]) - 1, color="red", linestyle="--", label="Fine-Tuning Start")
plt.title("Model Loss")
plt.legend()
plt.tight_layout()
plt.savefig(os.path.join(MODELS_DIR, "training_curves.png"), dpi=150)

# حفظ ملف المقاييس للتوثيق في العرض الأكاديمي
metrics_summary = {
    "test_accuracy": round(test_acc, 4),
    "macro_f1": round(macro_f1, 4),
    "inference_time_ms": round(avg_inference_ms, 2),
    "model_path": best_model_path,
    "classes": CLASS_NAMES
}
with open(os.path.join(MODELS_DIR, "evaluation_metrics.json"), "w", encoding="utf-8") as f:
    json.dump(metrics_summary, f, indent=4)

print(f"✅ تم حفظ الموديل والرسوم البيانية في: {MODELS_DIR}")