import os
import csv
import json
import threading
import winsound
from datetime import datetime
import cv2
import numpy as np
from PIL import Image
import tensorflow as tf
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input
from ursina import (
    Ursina, Entity, Texture, Cylinder, color, Sky, DirectionalLight, AmbientLight,
    Text, curve, destroy, invoke, EditorCamera, camera, window, time
)

# =====================================================================
# 1. Load Configuration, Trained Dataset Model & Fast YOLOv8 Detector
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "project_config.json")
MODEL_PATH = os.path.join(BASE_DIR, "models", "wastevision_mobilenetv2.keras")
CSV_REPORT_PATH = os.path.join(BASE_DIR, "recycling_analytics_report.csv")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

CLASS_NAMES = config["classes"]
CLASS_TO_BIN = config["class_to_bin"]

ITEM_VOLUME_PERCENT = {
    "cardboard": 18.0,
    "plastic": 15.0,
    "textile": 18.0,
    "glass": 14.0,
    "metal": 12.0,
    "organic": 16.0,
    "trash": 12.0,
    "paper": 8.0,
    "battery": 6.0,
    "Manual-Plastic": 15.0,
    "Manual-Metal": 12.0,
    "Manual-Paper": 10.0,
    "Manual-Organic": 16.0,
    "Manual-General": 12.0,
}

BIN_IMPACT_METRICS = {
    "Plastic": {"weight_g": 28.0, "co2_g": 42.0,  "value_egp": 0.45},
    "Metal":   {"weight_g": 18.0, "co2_g": 135.0, "value_egp": 0.85},
    "Paper":   {"weight_g": 35.0, "co2_g": 31.5,  "value_egp": 0.30},
    "Organic": {"weight_g": 45.0, "co2_g": 24.0,  "value_egp": 0.20},
    "General": {"weight_g": 40.0, "co2_g": 0.0,   "value_egp": 0.05},
}

print("[INFO] Loading trained MobileNetV2 dataset model...")
ai_model = tf.keras.models.load_model(
    MODEL_PATH,
    custom_objects={"preprocess_input": preprocess_input},
    safe_mode=False
)
_warmup_tensor = tf.zeros((1, 224, 224, 3), dtype=tf.float32)
_ = ai_model(_warmup_tensor, training=False)
print("[INFO] Dataset model loaded and warmed up.")

DETECTOR_BACKEND = "NONE"
yolo_detector = None
tv_detector = None
tv_categories = []
torch_mod = None

try:
    from ultralytics import YOLO
    yolo_detector = YOLO("yolov8n.pt")
    DETECTOR_BACKEND = "YOLOv8"
    print("[INFO] Full-Frame Awareness Engine: YOLOv8n active.")
except Exception:
    try:
        import torch
        from torchvision.models.detection import (
            ssdlite320_mobilenet_v3_large,
            SSDLite320_MobileNet_V3_Large_Weights
        )
        torch_mod = torch
        weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT
        tv_categories = weights.meta["categories"]
        tv_detector = ssdlite320_mobilenet_v3_large(weights=weights)
        tv_detector.eval()
        DETECTOR_BACKEND = "SSDLite"
        print("[INFO] Full-Frame Awareness Engine: Torchvision SSDLite active.")
    except Exception as e:
        print(f"[WARN] Semantic object detector unavailable ({e}).")

PERSON_LABELS = {"person"}
IGNORED_ROOM_LABELS = {
    "bed", "couch", "chair", "dining table", "tv", "laptop", "keyboard",
    "mouse", "monitor", "refrigerator", "oven", "sink", "toilet", "clock",
    "potted plant", "bench", "cat", "dog", "teddy bear"
}
# Food / organic items are ignored by AI auto-routing (controlled manually via [5])
IGNORED_FOOD_LABELS = {
    "banana", "apple", "orange", "broccoli", "carrot",
    "hot dog", "pizza", "donut", "cake", "sandwich"
}
BOTTLE_LABELS = {"bottle"}
CONTAINER_LABELS = {"cup", "wine glass", "bowl", "vase"}
PAPER_HINT_LABELS = {"book"}
METAL_HINT_LABELS = {"fork", "knife", "spoon", "scissors"}
EWASTE_HINT_LABELS = {"cell phone", "remote", "hair drier"}

PORTABLE_WASTE_LABELS = {
    *BOTTLE_LABELS, *CONTAINER_LABELS, *PAPER_HINT_LABELS,
    *METAL_HINT_LABELS, *EWASTE_HINT_LABELS,
    "toothbrush", "backpack", "handbag"
}

# =====================================================================
# 2. Automated CSV Sustainability Logger
# =====================================================================
SESSION_ID = datetime.now().strftime("SES-%Y%m%d-%H%M%S")
CSV_HEADERS = [
    "Timestamp", "Session_ID", "Event_Type", "Detected_Item", "Target_Bin",
    "Confidence_Pct", "Est_Weight_g", "CO2_Saved_g", "Est_Value_EGP",
    "Bin_Fill_Pct", "Total_Sorted_Count", "Diversion_Rate_Pct"
]


def init_csv_logger():
    if not os.path.exists(CSV_REPORT_PATH):
        with open(CSV_REPORT_PATH, mode="w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(CSV_HEADERS)


def append_csv_record(event_type, item_label, bin_name, conf_pct, weight_g, co2_g, val_egp, bin_fill_pct, total_cnt, diversion_pct):
    try:
        init_csv_logger()
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(CSV_REPORT_PATH, mode="a", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow([
                ts, SESSION_ID, event_type, item_label, bin_name,
                f"{conf_pct:.1f}", f"{weight_g:.1f}", f"{co2_g:.1f}",
                f"{val_egp:.2f}", f"{bin_fill_pct:.1f}", total_cnt, f"{diversion_pct:.1f}"
            ])
        return True
    except Exception:
        return False


init_csv_logger()

# =====================================================================
# 3. Non-Blocking Procedural Sound Effects Engine (Windows Built-In)
# =====================================================================
sound_enabled = True


def play_sound_async(event_type):
    if not sound_enabled:
        return

    def _worker():
        try:
            if event_type == "scan_tick":
                winsound.Beep(560, 45)
            elif event_type == "sort_success":
                winsound.Beep(660, 75)
                winsound.Beep(880, 75)
                winsound.Beep(1120, 110)
            elif event_type == "combo_bonus":
                winsound.Beep(880, 65)
                winsound.Beep(1175, 65)
                winsound.Beep(1568, 130)
            elif event_type == "bin_full":
                winsound.Beep(950, 110)
                winsound.Beep(620, 160)
            elif event_type == "empty_bins":
                winsound.Beep(520, 70)
                winsound.Beep(780, 110)
            elif event_type == "game_start":
                winsound.Beep(523, 85)
                winsound.Beep(659, 85)
                winsound.Beep(784, 140)
            elif event_type == "game_over":
                winsound.Beep(784, 110)
                winsound.Beep(659, 110)
                winsound.Beep(523, 220)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


# =====================================================================
# 4. Full-Frame Multi-Object Detection & Skin-Isolated Hand Handling
# =====================================================================
def boxes_iou(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = float(iw * ih)
    if inter <= 0:
        return 0.0
    area_a = float(max(1, (ax2 - ax1) * (ay2 - ay1)))
    area_b = float(max(1, (bx2 - bx1) * (by2 - by1)))
    return inter / (area_a + area_b - inter)


def get_human_skin_mask(bgr_frame):
    ycrcb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YCrCb)
    mask_ycrcb = cv2.inRange(
        ycrcb,
        np.array([45, 134, 78], dtype=np.uint8),
        np.array([252, 172, 127], dtype=np.uint8)
    )
    hsv = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2HSV)
    mask_hsv = cv2.inRange(
        hsv,
        np.array([1, 28, 48], dtype=np.uint8),
        np.array([24, 165, 252], dtype=np.uint8)
    )
    skin = cv2.bitwise_and(mask_ycrcb, mask_hsv)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, kernel)
    skin = cv2.dilate(skin, kernel, iterations=1)
    return skin


def detect_full_frame_entities(bgr_frame, idle_bg_float, warmup_remaining=0):
    fh, fw = bgr_frame.shape[:2]
    frame_area = float(fh * fw)

    person_boxes = []
    furniture_boxes = []
    waste_candidates = []

    if DETECTOR_BACKEND == "YOLOv8" and yolo_detector is not None:
        results = yolo_detector.predict(bgr_frame, imgsz=320, conf=0.25, verbose=False)
        if len(results) > 0 and results[0].boxes is not None:
            boxes = results[0].boxes
            xyxy_arr = boxes.xyxy.cpu().numpy()
            cls_arr = boxes.cls.cpu().numpy().astype(int)
            conf_arr = boxes.conf.cpu().numpy()
            names_map = results[0].names

            for (x1, y1, x2, y2), cls_id, conf in zip(xyxy_arr, cls_arr, conf_arr):
                label = names_map.get(cls_id, "")
                box = (int(x1), int(y1), int(x2), int(y2))
                if label in PERSON_LABELS:
                    person_boxes.append(box)
                elif label in IGNORED_ROOM_LABELS or label in IGNORED_FOOD_LABELS:
                    furniture_boxes.append(box)
                elif label in PORTABLE_WASTE_LABELS:
                    bw = max(1, box[2] - box[0])
                    bh = max(1, box[3] - box[1])
                    area_ratio = (bw * bh) / frame_area
                    if 0.008 <= area_ratio <= 0.48:
                        closeness = area_ratio * (0.70 + 0.30 * (box[3] / float(fh)))
                        waste_candidates.append({
                            "box": box,
                            "coco_label": label,
                            "det_conf": float(conf),
                            "closeness": closeness,
                        })

    elif DETECTOR_BACKEND == "SSDLite" and tv_detector is not None and torch_mod is not None:
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        img_t = torch_mod.from_numpy(rgb).permute(2, 0, 1).float() / 255.0
        with torch_mod.no_grad():
            out = tv_detector([img_t])[0]
        boxes_np = out["boxes"].cpu().numpy()
        labels_np = out["labels"].cpu().numpy()
        scores_np = out["scores"].cpu().numpy()

        for (x1, y1, x2, y2), lbl_idx, conf in zip(boxes_np, labels_np, scores_np):
            if conf < 0.35 or lbl_idx >= len(tv_categories):
                continue
            label = tv_categories[lbl_idx]
            box = (int(x1), int(y1), int(x2), int(y2))
            if label in PERSON_LABELS:
                person_boxes.append(box)
            elif label in IGNORED_ROOM_LABELS or label in IGNORED_FOOD_LABELS:
                furniture_boxes.append(box)
            elif label in PORTABLE_WASTE_LABELS:
                bw = max(1, box[2] - box[0])
                bh = max(1, box[3] - box[1])
                area_ratio = (bw * bh) / frame_area
                if 0.008 <= area_ratio <= 0.48:
                    closeness = area_ratio * (0.70 + 0.30 * (box[3] / float(fh)))
                    waste_candidates.append({
                        "box": box,
                        "coco_label": label,
                        "det_conf": float(conf),
                        "closeness": closeness,
                    })

    has_foreground_activity = False
    if idle_bg_float is not None and warmup_remaining <= 0:
        gray_curr = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
        blur_curr = cv2.GaussianBlur(gray_curr, (11, 11), 0)
        bg_uint8 = cv2.convertScaleAbs(idle_bg_float)
        diff = cv2.absdiff(bg_uint8, blur_curr)
        _, fg_mask = cv2.threshold(diff, 26, 255, cv2.THRESH_BINARY)

        skin_mask = get_human_skin_mask(bgr_frame)
        fg_mask = cv2.bitwise_and(fg_mask, cv2.bitwise_not(skin_mask))

        for (fx1, fy1, fx2, fy2) in furniture_boxes:
            fg_mask[max(0, fy1):min(fh, fy2), max(0, fx1):min(fw, fx2)] = 0

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

        total_changed_ratio = float(np.count_nonzero(fg_mask)) / frame_area
        if total_changed_ratio >= 0.015:
            has_foreground_activity = True

        if total_changed_ratio <= 0.36:
            contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                area_ratio = area / frame_area
                if 0.018 <= area_ratio <= 0.34:
                    cx, cy, cw, ch = cv2.boundingRect(cnt)
                    aspect = float(cw) / float(max(1, ch))
                    if not (0.20 <= aspect <= 4.8):
                        continue

                    skin_patch = skin_mask[cy:cy + ch, cx:cx + cw]
                    if (float(np.count_nonzero(skin_patch)) / float(max(1, cw * ch))) >= 0.30:
                        continue

                    patch_gray = gray_curr[cy:cy + ch, cx:cx + cw]
                    edge_energy = float(np.mean(np.abs(cv2.Laplacian(patch_gray, cv2.CV_32F))))
                    if edge_energy < 7.0:
                        continue

                    box = (cx, cy, cx + cw, cy + ch)
                    if any(boxes_iou(box, fb) > 0.25 for fb in furniture_boxes):
                        continue
                    if any(boxes_iou(box, existing["box"]) > 0.30 for existing in waste_candidates):
                        continue

                    closeness = area_ratio * (0.70 + 0.30 * (box[3] / float(fh)))
                    waste_candidates.append({
                        "box": box,
                        "coco_label": "foreground_item",
                        "det_conf": 0.72,
                        "closeness": closeness,
                    })

    waste_candidates.sort(key=lambda item: item["closeness"], reverse=True)
    return person_boxes, waste_candidates, has_foreground_activity


# =====================================================================
# 5. Aspect-Preserving Crop + Neuro-Symbolic Dataset Classifier
# =====================================================================
def prepare_square_crop(bgr_crop):
    rgb = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    side = max(h, w)
    square = np.full((side, side, 3), 128, dtype=np.uint8)
    y_off = (side - h) // 2
    x_off = (side - w) // 2
    square[y_off:y_off + h, x_off:x_off + w] = rgb

    resized = cv2.resize(square, (224, 224), interpolation=cv2.INTER_AREA).astype(np.float32)
    return np.expand_dims(resized, axis=0)


def classify_with_semantic_fusion(preds, coco_label=""):
    prob_map = {cls: float(preds[i]) for i, cls in enumerate(CLASS_NAMES)}

    if coco_label in EWASTE_HINT_LABELS:
        conf = max(0.84, prob_map.get("battery", 0.0))
        return True, "General", "E-WASTE", conf

    if coco_label in BOTTLE_LABELS:
        p_plastic = prob_map.get("plastic", 0.0)
        p_glass = prob_map.get("glass", 0.0)
        p_metal = prob_map.get("metal", 0.0)

        if p_metal >= 0.65 and p_metal > p_plastic + 0.25:
            return True, "Metal", "METAL BOTTLE", p_metal
        if p_glass >= 0.58 and p_glass > p_plastic + 0.22:
            return True, "General", "GLASS BOTTLE", p_glass

        plastic_conf = max(0.84, p_plastic + 0.5 * prob_map.get("paper", 0.0))
        return True, "Plastic", "PLASTIC BOTTLE", min(0.99, plastic_conf)

    if coco_label in CONTAINER_LABELS:
        p_plastic = prob_map.get("plastic", 0.0)
        p_glass = prob_map.get("glass", 0.0)
        p_paper = prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0)
        if p_paper >= 0.78:
            return True, "Paper", "PAPER CUP", p_paper
        if p_glass > p_plastic + 0.15 and p_glass >= 0.45:
            return True, "General", "GLASSWARE", p_glass
        if p_plastic >= 0.35 or coco_label == "cup":
            return True, "Plastic", "PLASTIC CUP", max(0.78, p_plastic)

    if coco_label in PAPER_HINT_LABELS:
        p_paper = prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0)
        return True, "Paper", "PAPER / BOOK", max(0.85, p_paper)

    if coco_label in METAL_HINT_LABELS:
        p_metal = prob_map.get("metal", 0.0)
        if p_metal >= 0.28:
            return True, "Metal", "METAL UTENSIL", max(0.80, p_metal)

    gen_sub_scores = {}
    for cls in CLASS_NAMES:
        if CLASS_TO_BIN[cls] == "General":
            if cls == "organic":
                gen_sub_scores[cls] = 0.0
            elif cls == "textile":
                gen_sub_scores[cls] = prob_map[cls] if prob_map[cls] >= 0.96 else 0.0
            else:
                gen_sub_scores[cls] = prob_map[cls]

    bin_scores = {
        "Plastic": prob_map.get("plastic", 0.0),
        "Metal": prob_map.get("metal", 0.0),
        "Paper": prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0),
        "General": sum(gen_sub_scores.values()),
    }

    ranked_bins = sorted(bin_scores.items(), key=lambda kv: kv[1], reverse=True)
    best_bin, best_conf = ranked_bins[0]
    _, second_conf = ranked_bins[1]
    margin = best_conf - second_conf

    if best_bin == "Paper":
        display_label = "CARDBOARD" if prob_map.get("cardboard", 0.0) > prob_map.get("paper", 0.0) else "PAPER"
    elif best_bin == "General":
        top_gen_cls = max(gen_sub_scores, key=gen_sub_scores.get)
        display_label = top_gen_cls.upper()
    else:
        display_label = best_bin.upper()

    is_valid_waste = (best_conf >= 0.72) and (margin >= 0.24)
    return is_valid_waste, best_bin, display_label, best_conf


# =====================================================================
# 6. 5-Compartment 3D Smart Waste Station (Includes Manual ORGANIC Door)
# =====================================================================
app = Ursina(
    title="WasteVision 3D - 5-Bin Smart Sorting & IoT Analytics",
    borderless=False,
    development_mode=False
)

window.exit_button.visible = False
window.fps_counter.enabled = False
window.entity_counter.enabled = False
window.collider_counter.enabled = False

window.color = color.hex("#DCE3EC")
Sky(color=color.hex("#DCE3EC"))
DirectionalLight(y=12, z=-10, shadows=True, rotation=(45, -35, 0))
AmbientLight(color=color.rgba(0.75, 0.75, 0.75, 1.0))

BEIGE_BODY = color.hex("#D6C7B2")
BEIGE_DARK = color.hex("#C2B099")
MATTE_BLACK = color.hex("#1E2022")
TRIM_RED = color.hex("#C83E37")
METAL_SILVER = color.hex("#9AA3AC")

BINS_CONFIG = [
    {"name": "Plastic", "x": -3.0, "accent": color.hex("#2B8CBE"), "key": "1", "manual_only": False},
    {"name": "Metal",   "x": -1.5, "accent": color.hex("#E69F00"), "key": "2", "manual_only": False},
    {"name": "Paper",   "x":  0.0, "accent": color.hex("#009E73"), "key": "3", "manual_only": False},
    {"name": "Organic", "x":  1.5, "accent": color.hex("#16A34A"), "key": "5", "manual_only": True},
    {"name": "General", "x":  3.0, "accent": color.hex("#CC79A7"), "key": "4", "manual_only": False},
]

station = Entity(name="SmartWasteStation")

Entity(parent=station, model="cube", color=MATTE_BLACK, position=(0, 0.08, 0), scale=(7.9, 0.16, 2.30))
Entity(parent=station, model="cube", color=BEIGE_BODY, position=(0, 0.94, 0), scale=(7.7, 1.62, 2.20))
Entity(parent=station, model="cube", color=BEIGE_BODY, position=(0, 2.02, 0.64), scale=(7.7, 0.56, 0.92))

chute_deck = Entity(parent=station, position=(0, 1.92, -0.34), rotation=(18, 0, 0))
Entity(parent=chute_deck, model="cube", color=BEIGE_BODY, position=(0, 0, 0), scale=(7.7, 0.34, 1.38))

for side_x in (-3.91, 3.91):
    Entity(parent=station, model="cube", color=MATTE_BLACK, position=(side_x, 1.12, 0.05), scale=(0.18, 2.16, 2.34))
    Entity(parent=station, model="cube", color=TRIM_RED, position=(side_x * 1.01, 1.75, 0.10), scale=(0.06, 0.36, 1.50))

for div_x in (-2.25, -0.75, 0.75, 2.25):
    Entity(parent=station, model="cube", color=MATTE_BLACK, position=(div_x, 0.94, -1.11), scale=(0.08, 1.58, 0.06))

ELEC_Z = 0.66
Entity(parent=station, model=Cylinder(resolution=24, start=-0.5), color=TRIM_RED, position=(0, 2.34, ELEC_Z), scale=(0.95, 0.12, 0.95))
Entity(parent=station, model="cube", color=BEIGE_BODY, position=(0, 2.64, ELEC_Z), scale=(2.10, 0.50, 0.72))
Entity(parent=station, model="cube", color=MATTE_BLACK, position=(0, 2.91, ELEC_Z), scale=(2.14, 0.07, 0.76))

Entity(parent=station, model="cube", color=MATTE_BLACK, position=(0.78, 2.65, ELEC_Z - 0.37), scale=(0.24, 0.24, 0.10))
Entity(parent=station, model="sphere", color=color.hex("#0B0C0E"), position=(0.78, 2.65, ELEC_Z - 0.42), scale=(0.13, 0.13, 0.07))
status_led = Entity(parent=station, model="sphere", color=color.lime, position=(-0.78, 2.72, ELEC_Z - 0.36), scale=0.10)
Entity(parent=station, model=Cylinder(resolution=12, start=-0.5), color=MATTE_BLACK, position=(0.88, 3.22, ELEC_Z + 0.22), scale=(0.04, 0.62, 0.04))

bin_objects = {}
counts = {b["name"]: 0 for b in BINS_CONFIG}
fill_levels = {b["name"]: 0.0 for b in BINS_CONFIG}

GAUGE_BOTTOM_Y = 0.58
GAUGE_MAX_HEIGHT = 0.58


def empty_single_bin(bin_name):
    if bin_name not in bin_objects:
        return
    obj = bin_objects[bin_name]
    counts[bin_name] = 0
    fill_levels[bin_name] = 0.0
    obj["count_label"].text = "0"
    obj["pct_label"].text = "0%"
    obj["pct_label"].color = MATTE_BLACK
    obj["fill_bar"].scale_y = 0.004
    obj["fill_bar"].y = GAUGE_BOTTOM_Y + 0.002
    obj["fill_bar"].color = color.hex("#22C55E")
    obj["empty_btn"].color = color.hex("#334155")
    status_led.color = color.lime
    status_banner.text = f"{bin_name.upper()} bin emptied (0%)! Ready for {bin_name}."
    play_sound_async("empty_bins")


for b in BINS_CONFIG:
    bx = b["x"]
    bname = b["name"]
    is_manual_only = b["manual_only"]

    Entity(parent=station, model="cube", color=BEIGE_DARK, position=(bx, 0.92, -1.11), scale=(1.36, 1.48, 0.05))
    Entity(parent=station, model="cube", color=METAL_SILVER, position=(bx + 0.54, 0.92, -1.15), scale=(0.05, 0.28, 0.05))
    for hinge_y in (0.42, 1.42):
        Entity(parent=station, model="cube", color=METAL_SILVER, position=(bx - 0.62, hinge_y, -1.14), scale=(0.08, 0.13, 0.04))

    header_color = color.hex("#15803D") if is_manual_only else MATTE_BLACK
    Text(text=bname.upper(), parent=station, position=(bx - 0.53, 1.36, -1.16), scale=3.7, color=header_color)
    count_label = Text(text="0", parent=station, position=(bx - 0.35, 0.98, -1.16), scale=4.8, color=TRIM_RED)
    sub_tag = "BTN [5]" if is_manual_only else "ITEMS"
    Text(text=sub_tag, parent=station, position=(bx - 0.45, 0.68, -1.16), scale=2.1, color=header_color)

    pct_label = Text(text="0%", parent=station, position=(bx + 0.06, 1.34, -1.16), scale=3.0, color=MATTE_BLACK)

    Entity(
        parent=station, model="cube", color=MATTE_BLACK,
        position=(bx + 0.22, GAUGE_BOTTOM_Y + (GAUGE_MAX_HEIGHT * 0.5), -1.14),
        scale=(0.20, GAUGE_MAX_HEIGHT + 0.06, 0.03)
    )
    Entity(
        parent=station, model="cube", color=color.hex("#26292E"),
        position=(bx + 0.22, GAUGE_BOTTOM_Y + (GAUGE_MAX_HEIGHT * 0.5), -1.155),
        scale=(0.15, GAUGE_MAX_HEIGHT, 0.02)
    )

    fill_bar = Entity(
        parent=station, model="cube", color=color.hex("#22C55E"),
        position=(bx + 0.22, GAUGE_BOTTOM_Y + 0.002, -1.168),
        scale=(0.15, 0.004, 0.025)
    )

    empty_btn = Entity(
        parent=station,
        model="cube",
        collider="box",
        color=color.hex("#334155"),
        position=(bx + 0.22, 0.34, -1.155),
        scale=(0.48, 0.20, 0.045)
    )
    Text(
        text="EMPTY",
        parent=empty_btn,
        position=(-0.36, 0.26, -0.60),
        scale=(4.8, 12.0, 1.0),
        color=color.white
    )
    empty_btn.on_click = (lambda target_name=bname: empty_single_bin(target_name))
    empty_btn.on_mouse_enter = (
        lambda btn=empty_btn: setattr(btn, "color", color.hex("#EF4444"))
    )
    empty_btn.on_mouse_exit = (
        lambda btn=empty_btn, target_name=bname: setattr(
            btn, "color", color.hex("#DC2626") if fill_levels[target_name] > 0 else color.hex("#334155")
        )
    )

    chute_trim_color = color.hex("#16A34A") if is_manual_only else TRIM_RED
    Entity(parent=chute_deck, model="cube", color=chute_trim_color, position=(bx, 0.18, 0.02), scale=(1.28, 0.05, 1.16))
    Entity(parent=chute_deck, model="cube", color=color.hex("#0D0D0D"), position=(bx, 0.19, 0.02), scale=(1.06, 0.04, 0.96))

    lid_hinge = Entity(parent=chute_deck, position=(bx, 0.22, 0.48))
    Entity(parent=lid_hinge, model="cube", color=MATTE_BLACK, position=(0, 0, -0.46), scale=(1.08, 0.06, 0.94))

    bin_objects[bname] = {
        "hinge": lid_hinge,
        "count_label": count_label,
        "pct_label": pct_label,
        "fill_bar": fill_bar,
        "empty_btn": empty_btn,
        "x": bx,
        "accent": b["accent"]
    }


def update_bin_fill_visuals(bin_name, added_volume=0.0):
    target = bin_objects[bin_name]
    fill_levels[bin_name] = min(100.0, fill_levels[bin_name] + added_volume)
    pct = fill_levels[bin_name]

    pct_int = int(round(pct))
    target["pct_label"].text = f"{pct_int}%"

    ratio = pct / 100.0
    bar_h = max(0.004, GAUGE_MAX_HEIGHT * ratio)
    bar = target["fill_bar"]
    bar.scale_y = bar_h
    bar.y = GAUGE_BOTTOM_Y + (bar_h * 0.5)

    if pct > 0:
        target["empty_btn"].color = color.hex("#DC2626")

    if pct >= 85.0:
        bar.color = color.hex("#EF4444")
        target["pct_label"].color = TRIM_RED
    elif pct >= 50.0:
        bar.color = color.hex("#F59E0B")
        target["pct_label"].color = color.hex("#B45309")
    else:
        bar.color = color.hex("#22C55E")
        target["pct_label"].color = MATTE_BLACK

    return pct >= 100.0


# =====================================================================
# 7. Sleek Dark HUD Overlay, Dedicated ORGANIC Button, IoT Panel & Cam
# =====================================================================
PANEL_BG = color.rgba(0.10, 0.11, 0.13, 0.92)

Entity(parent=camera.ui, model="quad", color=PANEL_BG, position=(-0.43, 0.40, 0.10), scale=(0.84, 0.14))
score_text = Text(
    text="SCORE: 0   |   COMBO: x1   |   SORTED: 0   |   SFX: ON",
    parent=camera.ui, position=(-0.83, 0.435, -0.10), scale=1.05, color=color.hex("#FACC15")
)
mode_text = Text(
    text="[SPACE] Pause | [M] Mute | [B] Bg | [E] Export CSV | [5] Organic | [R] Reset",
    parent=camera.ui, position=(-0.83, 0.375, -0.10), scale=0.65, color=color.white
)

# Dedicated On-Screen Button for Manual ORGANIC (Food Waste) Chute
organic_ui_btn = Entity(
    parent=camera.ui,
    model="quad",
    collider="box",
    color=color.hex("#16A34A"),
    position=(-0.67, 0.275, -0.05),
    scale=(0.36, 0.068)
)
Text(
    text="OPEN ORGANIC BIN [5] (FOOD WASTE)",
    parent=camera.ui,
    position=(-0.835, 0.283, -0.10),
    scale=0.72,
    color=color.white
)
organic_ui_btn.on_click = (lambda: trigger_sort_animation("Organic", "Manual-Organic", conf_pct=100.0))
organic_ui_btn.on_mouse_enter = (lambda: setattr(organic_ui_btn, "color", color.hex("#22C55E")))
organic_ui_btn.on_mouse_exit = (lambda: setattr(organic_ui_btn, "color", color.hex("#16A34A")))

# Bottom-Left Live IoT & Sustainability Analytics Dashboard
Entity(parent=camera.ui, model="quad", color=PANEL_BG, position=(-0.56, -0.25, 0.10), scale=(0.58, 0.33))
Entity(parent=camera.ui, model="quad", color=color.hex("#009E73"), position=(-0.56, -0.075, 0.10), scale=(0.58, 0.032))
Text(
    text="LIVE IoT & SUSTAINABILITY ANALYTICS",
    parent=camera.ui, position=(-0.83, -0.064, -0.10), scale=0.80, color=color.white
)

iot_sensor_text = Text(
    text="Ultrasonic Gate: 42.0 cm (Standby) | Auto-CSV: ON",
    parent=camera.ui, position=(-0.83, -0.115, -0.10), scale=0.72, color=color.hex("#38BDF8")
)
impact_weight_text = Text(
    text="Recycled Mass: 0.0 g  |  Diversion Rate: 0.0%",
    parent=camera.ui, position=(-0.83, -0.165, -0.10), scale=0.76, color=color.hex("#4ADE80")
)
impact_co2_text = Text(
    text="CO2 Prevented: 0.0 g  |  Est. Value: 0.00 EGP",
    parent=camera.ui, position=(-0.83, -0.215, -0.10), scale=0.76, color=color.hex("#FACC15")
)
bin_breakdown_text = Text(
    text="P: 0 | M: 0 | Paper: 0 | Org: 0 | Gen: 0",
    parent=camera.ui, position=(-0.83, -0.265, -0.10), scale=0.70, color=color.hex("#CBD5E1")
)
csv_status_text = Text(
    text="Log: recycling_analytics_report.csv (0 rows)",
    parent=camera.ui, position=(-0.83, -0.320, -0.10), scale=0.68, color=color.hex("#94A3B8")
)

# Top-Right Webcam Vision Feed
Entity(parent=camera.ui, model="quad", color=MATTE_BLACK, position=(0.56, 0.15, 0.10), scale=(0.56, 0.44))
Entity(parent=camera.ui, model="quad", color=TRIM_RED, position=(0.56, 0.385, 0.10), scale=(0.56, 0.035))
cam_header_text = Text(
    text=f"FULL-FRAME AI VISION ({DETECTOR_BACKEND})",
    parent=camera.ui, position=(0.30, 0.397, -0.10), scale=0.88, color=color.white
)

placeholder_img = Image.new("RGBA", (320, 240), (20, 22, 26, 255))
cam_screen = Entity(
    parent=camera.ui,
    model="quad",
    texture=Texture(placeholder_img),
    position=(0.56, 0.15, -0.05),
    scale=(0.53, 0.40)
)

# Bottom-Right Classification Lock Panel
Entity(parent=camera.ui, model="quad", color=PANEL_BG, position=(0.56, -0.23, 0.10), scale=(0.56, 0.27))
ai_class_text = Text(text="Detected: Calibrating Camera...", parent=camera.ui, position=(0.30, -0.13, -0.10), scale=1.00, color=color.white)
ai_conf_text = Text(text="Confidence: 0.0%  |  Bin: ---", parent=camera.ui, position=(0.30, -0.185, -0.10), scale=0.92, color=color.hex("#38BDF8"))
stability_text = Text(text="Fast Lock: [0/2]", parent=camera.ui, position=(0.30, -0.24, -0.10), scale=0.92, color=color.hex("#4ADE80"))
status_banner = Text(text="AI: Plastic/Metal/Paper/Gen | Organic: Button [5]", parent=camera.ui, position=(0.30, -0.30, -0.10), scale=0.73, color=color.hex("#E2E8F0"))

# =====================================================================
# 8. Auto-Webcam Detection, Safe Synchronous Scan & 3D Animation
# =====================================================================
def configure_fast_camera(cap_obj):
    cap_obj.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap_obj.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap_obj.set(cv2.CAP_PROP_BUFFERSIZE, 1)


def find_working_camera():
    for idx in range(4):
        test_cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if test_cap.isOpened():
            configure_fast_camera(test_cap)
            ret, frame = False, None
            for _ in range(5):
                ret, frame = test_cap.read()
            if ret and frame is not None and float(np.mean(frame)) > 8.0:
                print(f"[INFO] Active webcam locked at index {idx} (DirectShow 640x480)")
                return idx, test_cap
            test_cap.release()

    for idx in range(3):
        test_cap = cv2.VideoCapture(idx)
        if test_cap.isOpened():
            configure_fast_camera(test_cap)
            ret, frame = test_cap.read()
            if ret and frame is not None and float(np.mean(frame)) > 8.0:
                print(f"[INFO] Active webcam locked at index {idx} (Default)")
                return idx, test_cap
            test_cap.release()

    print("[WARN] No active RGB webcam detected. Press [C] to cycle or [1-5] for manual demo.")
    return 0, None


cam_index, cap = find_working_camera()
if cap is not None:
    cam_header_text.text = f"FULL-FRAME VISION - CAM {cam_index} ({DETECTOR_BACKEND})"
else:
    cam_header_text.text = "CAMERA OFFLINE - PRESS [C] OR [1-5]"

ai_enabled = True
is_busy = False
cooldown_until = 0.0
last_infer_time = 0.0
last_frame_time = 0.0
last_full_alert_time = 0.0

idle_bg_float = None
reset_idle_bg = True
warmup_frames = 12

REQUIRED_STREAK = 2
streak_bin = None
streak_count = 0

score = 0
combo = 0
total_sorted = 0
game_active = False
game_time_left = 60.0

cumulative_counts = {b["name"]: 0 for b in BINS_CONFIG}
total_recycled_weight_g = 0.0
total_co2_saved_g = 0.0
total_value_egp = 0.0
csv_rows_written = 0

cached_person_boxes = []
cached_waste_candidates = []


def compute_diversion_rate():
    diverted = (
        cumulative_counts["Plastic"]
        + cumulative_counts["Metal"]
        + cumulative_counts["Paper"]
        + cumulative_counts["Organic"]
    )
    total = diverted + cumulative_counts["General"]
    if total == 0:
        return 0.0
    return (diverted / float(total)) * 100.0


def refresh_analytics_hud(last_csv_msg=None):
    div_rate = compute_diversion_rate()
    impact_weight_text.text = f"Recycled Mass: {total_recycled_weight_g:.1f} g  |  Diversion Rate: {div_rate:.1f}%"
    impact_co2_text.text = f"CO2 Prevented: {total_co2_saved_g:.1f} g  |  Est. Value: {total_value_egp:.2f} EGP"
    bin_breakdown_text.text = (
        f"P: {cumulative_counts['Plastic']} | M: {cumulative_counts['Metal']} | "
        f"Paper: {cumulative_counts['Paper']} | Org: {cumulative_counts['Organic']} | Gen: {cumulative_counts['General']}"
    )
    if last_csv_msg:
        csv_status_text.text = last_csv_msg
    else:
        csv_status_text.text = f"Auto-CSV: recycling_analytics_report.csv ({csv_rows_written} rows)"


def refresh_score_hud():
    multiplier = min(4, 1 + (combo // 3))
    sfx_label = "ON" if sound_enabled else "OFF"
    score_text.text = f"SCORE: {score}   |   COMBO: x{multiplier}   |   SORTED: {total_sorted}   |   SFX: {sfx_label}"


def create_waste_prop(bin_name, x_pos):
    if bin_name == "Plastic":
        return Entity(model=Cylinder(resolution=20, start=-0.5), color=color.hex("#38BDF8"), position=(x_pos, 3.5, -0.35), scale=(0.28, 0.65, 0.28))
    elif bin_name == "Metal":
        return Entity(model=Cylinder(resolution=20, start=-0.5), color=color.hex("#94A3B8"), position=(x_pos, 3.5, -0.35), scale=(0.32, 0.45, 0.32))
    elif bin_name == "Paper":
        return Entity(model="cube", color=color.hex("#F8FAFC"), position=(x_pos, 3.5, -0.35), scale=(0.55, 0.12, 0.45), rotation=(15, 25, 10))
    elif bin_name == "Organic":
        return Entity(model="sphere", color=color.hex("#22C55E"), position=(x_pos, 3.5, -0.35), scale=(0.44, 0.34, 0.44))
    else:
        return Entity(model="sphere", color=color.hex("#F59E0B"), position=(x_pos, 3.5, -0.35), scale=0.42)


def trigger_sort_animation(bin_name, detected_label="Manual", conf_pct=100.0):
    global is_busy, cooldown_until, score, combo, total_sorted, last_full_alert_time
    global total_recycled_weight_g, total_co2_saved_g, total_value_egp, csv_rows_written

    if is_busy or bin_name not in bin_objects:
        return

    if fill_levels[bin_name] >= 100.0:
        now = time.time()
        status_led.color = TRIM_RED
        ai_conf_text.text = f"ALERT: {bin_name.upper()} BIN IS 100% FULL!"
        stability_text.text = "Blocked: [CLICK EMPTY ON DOOR]"
        status_banner.text = f"{bin_name.upper()} BIN FULL! Click EMPTY button on {bin_name} door."
        if now - last_full_alert_time >= 1.5:
            last_full_alert_time = now
            play_sound_async("bin_full")
        return

    is_busy = True
    target = bin_objects[bin_name]
    hinge = target["hinge"]
    bx = target["x"]

    combo += 1
    total_sorted += 1
    cumulative_counts[bin_name] += 1
    multiplier = min(4, 1 + (combo // 3))
    earned = 100 * multiplier
    score += earned
    refresh_score_hud()

    vol_key = detected_label.lower()
    if "plastic" in vol_key:
        vol_added = 15.0
    elif "cardboard" in vol_key:
        vol_added = 18.0
    elif "paper" in vol_key:
        vol_added = 8.0
    elif "metal" in vol_key:
        vol_added = 12.0
    elif "organic" in vol_key:
        vol_added = 16.0
    elif "glass" in vol_key:
        vol_added = 14.0
    elif "battery" in vol_key or "e-waste" in vol_key:
        vol_added = 6.0
    else:
        vol_added = ITEM_VOLUME_PERCENT.get(vol_key, ITEM_VOLUME_PERCENT.get(detected_label, 12.0))

    just_filled = update_bin_fill_visuals(bin_name, vol_added)

    metrics = BIN_IMPACT_METRICS.get(bin_name, {"weight_g": 25.0, "co2_g": 20.0, "value_egp": 0.25})
    item_w = metrics["weight_g"]
    item_co2 = metrics["co2_g"]
    item_val = metrics["value_egp"]

    total_recycled_weight_g += item_w
    total_co2_saved_g += item_co2
    total_value_egp += item_val
    div_rate = compute_diversion_rate()

    if bin_name == "Organic":
        event_tag = "MANUAL_ORGANIC_BTN"
    elif detected_label.startswith("Manual-"):
        event_tag = "MANUAL_DEMO"
    else:
        event_tag = "AI_AUTO_SORT"

    saved_ok = append_csv_record(
        event_type=event_tag,
        item_label=detected_label.upper(),
        bin_name=bin_name,
        conf_pct=conf_pct,
        weight_g=item_w,
        co2_g=item_co2,
        val_egp=item_val,
        bin_fill_pct=fill_levels[bin_name],
        total_cnt=total_sorted,
        diversion_pct=div_rate
    )
    if saved_ok:
        csv_rows_written += 1
    refresh_analytics_hud()

    if just_filled:
        play_sound_async("bin_full")
    elif combo > 0 and combo % 3 == 0:
        play_sound_async("combo_bonus")
    else:
        play_sound_async("sort_success")

    status_led.color = target["accent"]
    fill_pct_now = int(round(fill_levels[bin_name]))
    status_banner.text = f"+{earned} pts! [{detected_label.upper()}] -> {bin_name} ({fill_pct_now}% Full)"

    hinge.animate_rotation_x(65, duration=0.25, curve=curve.out_cubic)
    waste_item = create_waste_prop(bin_name, bx)
    waste_item.animate_position((bx, 1.45, -0.35), duration=0.38, delay=0.15, curve=curve.in_quad)
    waste_item.animate_rotation((180, 120, 45), duration=0.38, delay=0.15)

    def finish_cycle():
        global is_busy, cooldown_until
        destroy(waste_item)
        counts[bin_name] += 1
        target["count_label"].text = str(counts[bin_name])
        hinge.animate_rotation_x(0, duration=0.25, curve=curve.in_out_cubic)
        status_led.color = color.lime
        if fill_levels[bin_name] >= 100.0:
            status_banner.text = f"{bin_name.upper()} BIN REACHED 100%! Click EMPTY on {bin_name} door."
        else:
            status_banner.text = "AI: Plastic/Metal/Paper/Gen | Organic: Button [5]"
        is_busy = False
        cooldown_until = time.time() + 0.65

    invoke(finish_cycle, delay=0.58)


def update():
    global last_infer_time, last_frame_time, streak_bin, streak_count
    global game_active, game_time_left, idle_bg_float, reset_idle_bg, warmup_frames
    global last_full_alert_time, cached_person_boxes, cached_waste_candidates

    now = time.time()

    if game_active:
        game_time_left -= time.dt
        if game_time_left <= 0:
            game_time_left = 0
            game_active = False
            play_sound_async("game_over")
            mode_text.text = f"TIME UP! Score: {score} | [E] Export CSV | [5] Organic | [R] Reset"
        else:
            mode_text.text = f"60s CHALLENGE | TIME: {int(game_time_left)}s | [5] Organic | [E] Export CSV"

    if cap is not None and cap.isOpened() and (now - last_frame_time >= 0.04):
        ret, frame = cap.read()
        if ret and frame is not None:
            last_frame_time = now
            frame_flipped = cv2.flip(frame, 1)
            brightness = float(np.mean(frame_flipped))
            fh, fw = frame_flipped.shape[:2]

            # Run AI detection + classification cleanly at ~8 Hz so 3D rendering stays smooth and responsive
            run_ai_step = (
                ai_enabled
                and brightness > 8.0
                and not is_busy
                and now >= cooldown_until
                and (now - last_infer_time >= 0.12)
            )

            if run_ai_step:
                last_infer_time = now
                gray_curr = cv2.cvtColor(frame_flipped, cv2.COLOR_BGR2GRAY)
                blur_curr = cv2.GaussianBlur(gray_curr, (11, 11), 0).astype(np.float32)

                if reset_idle_bg or idle_bg_float is None or idle_bg_float.shape != blur_curr.shape:
                    idle_bg_float = blur_curr.copy()
                    reset_idle_bg = False
                    warmup_frames = 8

                if warmup_frames > 0:
                    cv2.accumulateWeighted(blur_curr, idle_bg_float, 0.35)
                    warmup_frames -= 1

                cached_person_boxes, cached_waste_candidates, has_fg_activity = detect_full_frame_entities(
                    frame_flipped, idle_bg_float, warmup_remaining=warmup_frames
                )

                if len(cached_waste_candidates) == 0 and not has_fg_activity and warmup_frames <= 0:
                    cv2.accumulateWeighted(blur_curr, idle_bg_float, 0.05)

                if len(cached_waste_candidates) == 0:
                    streak_count = 0
                    streak_bin = None
                    if len(cached_person_boxes) > 0:
                        ai_class_text.text = f"Humans in View: {len(cached_person_boxes)} (No Waste)"
                        ai_conf_text.text = "Organic Waste: Use Button [5]"
                    else:
                        ai_class_text.text = "Detected: Room / No Waste"
                        ai_conf_text.text = "AI: 4 Bins | Organic: Button [5]"
                    stability_text.text = "Fast Lock: [Waiting for Waste]"
                else:
                    closest = cached_waste_candidates[0]
                    bx1, by1, bx2, by2 = closest["box"]
                    pad_x = int((bx2 - bx1) * 0.05)
                    pad_y = int((by2 - by1) * 0.05)
                    cx1 = max(0, bx1 - pad_x)
                    cy1 = max(0, by1 - pad_y)
                    cx2 = min(fw, bx2 + pad_x)
                    cy2 = min(fh, by2 + pad_y)

                    obj_crop = frame_flipped[cy1:cy2, cx1:cx2]
                    if obj_crop.size > 0:
                        crop_batch = prepare_square_crop(obj_crop)
                        preds = ai_model(tf.convert_to_tensor(crop_batch), training=False).numpy()[0]
                        is_valid_waste, target_bin, display_label, bin_conf = classify_with_semantic_fusion(
                            preds, coco_label=closest["coco_label"]
                        )

                        if is_valid_waste:
                            if fill_levels[target_bin] >= 100.0:
                                streak_count = 0
                                streak_bin = None
                                ai_class_text.text = f"Closest: {display_label} ({bin_conf * 100:.1f}%)"
                                ai_conf_text.text = f"ALERT: {target_bin.upper()} BIN IS 100% FULL!"
                                stability_text.text = "Blocked: [CLICK EMPTY ON DOOR]"
                                status_banner.text = f"{target_bin.upper()} BIN FULL! Click EMPTY button on {target_bin} door."
                                if now - last_full_alert_time >= 1.8:
                                    last_full_alert_time = now
                                    play_sound_async("bin_full")
                            else:
                                extra_info = f" (+{len(cached_waste_candidates) - 1} farther)" if len(cached_waste_candidates) > 1 else ""
                                ai_class_text.text = f"Closest: {display_label}{extra_info}"
                                ai_conf_text.text = f"Confidence: {bin_conf * 100:.1f}%  |  Bin: {target_bin.upper()}"

                                if target_bin == streak_bin:
                                    streak_count += 1
                                else:
                                    streak_bin = target_bin
                                    streak_count = 1

                                stability_text.text = f"Fast Lock: [{streak_count}/{REQUIRED_STREAK}]"
                                if streak_count == 1:
                                    play_sound_async("scan_tick")

                                if streak_count >= REQUIRED_STREAK:
                                    streak_count = 0
                                    streak_bin = None
                                    trigger_sort_animation(target_bin, display_label, conf_pct=bin_conf * 100.0)
                        else:
                            streak_count = max(0, streak_count - 1)
                            if streak_count == 0:
                                streak_bin = None
                            ai_class_text.text = "Not in AI Dataset (Food? Press [5])"
                            ai_conf_text.text = f"Dataset Conf: {bin_conf * 100:.1f}% (Need >= 72%)"
                            stability_text.text = "Fast Lock: [Use Button [5] for Food]"

            if is_busy:
                iot_sensor_text.text = "Ultrasonic Gate: 6.5 cm (CHUTE OPEN) | Auto-CSV: ON"
            elif len(cached_waste_candidates) > 0:
                closeness_val = min(0.35, cached_waste_candidates[0]["closeness"])
                sim_dist = max(8.0, 38.0 - (closeness_val * 85.0))
                iot_sensor_text.text = f"Ultrasonic Gate: {sim_dist:.1f} cm (TARGET IN RANGE) | Auto-CSV: ON"
            else:
                iot_sensor_text.text = "Ultrasonic Gate: 42.0 cm (Standby) | Auto-CSV: ON"

            display_frame = frame_flipped.copy()
            for (px1, py1, px2, py2) in cached_person_boxes:
                cv2.rectangle(display_frame, (px1, py1), (px2, py2), (80, 80, 210), 1)
                cv2.putText(display_frame, "PERSON (Ignored)", (px1 + 4, max(16, py1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 80, 210), 1)

            for idx, item in enumerate(cached_waste_candidates):
                wx1, wy1, wx2, wy2 = item["box"]
                if idx == 0:
                    cv2.rectangle(display_frame, (wx1, wy1), (wx2, wy2), (74, 222, 128), 3)
                    cv2.putText(display_frame, "CLOSEST TARGET", (wx1 + 4, max(18, wy1 - 6)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.50, (74, 222, 128), 2)
                else:
                    cv2.rectangle(display_frame, (wx1, wy1), (wx2, wy2), (56, 189, 248), 1)
                    cv2.putText(display_frame, "FARTHER", (wx1 + 4, max(16, wy1 - 5)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (56, 189, 248), 1)

            rgb_small = cv2.cvtColor(cv2.resize(display_frame, (320, 240)), cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(rgb_small)
            old_tex = cam_screen.texture
            cam_screen.texture = Texture(pil_img)
            if old_tex is not None and hasattr(old_tex, "_texture") and old_tex._texture is not None:
                old_tex._texture.releaseAll()

            if not ai_enabled:
                ai_class_text.text = "Detected: AI PAUSED (Organic [5] Active)"
                stability_text.text = "Press [SPACE] to resume camera scan"
            elif brightness <= 8.0:
                streak_count = 0
                streak_bin = None
                ai_class_text.text = "Detected: Blank / Dark Frame"
                stability_text.text = "Press [C] to switch camera"


def input(key):
    global score, combo, total_sorted, game_active, game_time_left
    global cam_index, cap, ai_enabled, reset_idle_bg, streak_bin, streak_count
    global sound_enabled, csv_rows_written

    if key == "space":
        ai_enabled = not ai_enabled
        streak_bin = None
        streak_count = 0
        status_banner.text = "AI Auto-Scan RESUMED" if ai_enabled else "AI Auto-Scan PAUSED"

    if key == "m":
        sound_enabled = not sound_enabled
        refresh_score_hud()
        status_banner.text = "Sound Effects: UNMUTED" if sound_enabled else "Sound Effects: MUTED"

    if key == "b":
        reset_idle_bg = True
        streak_bin = None
        streak_count = 0
        status_banner.text = "Recalibrating room background..."

    if key == "e":
        div_rate = compute_diversion_rate()
        avg_fill = sum(fill_levels.values()) / float(len(BINS_CONFIG))
        ok = append_csv_record(
            event_type="MANUAL_SNAPSHOT",
            item_label="SESSION_SUMMARY",
            bin_name="ALL_5_BINS",
            conf_pct=100.0,
            weight_g=total_recycled_weight_g,
            co2_g=total_co2_saved_g,
            val_egp=total_value_egp,
            bin_fill_pct=avg_fill,
            total_cnt=total_sorted,
            diversion_pct=div_rate
        )
        if ok:
            csv_rows_written += 1
            refresh_analytics_hud(f"Exported Snapshot -> recycling_analytics_report.csv ({csv_rows_written} rows)")
            status_banner.text = "CSV Sustainability Report exported successfully!"
            play_sound_async("sort_success")

    for b in BINS_CONFIG:
        if key == b["key"]:
            trigger_sort_animation(b["name"], f"Manual-{b['name']}", conf_pct=100.0)

    if key == "g":
        score = 0
        combo = 0
        total_sorted = 0
        game_time_left = 60.0
        game_active = True
        refresh_score_hud()
        play_sound_async("game_start")

    if key == "r":
        score = 0
        combo = 0
        total_sorted = 0
        game_active = False
        refresh_score_hud()
        mode_text.text = "[SPACE] Pause | [M] Mute | [B] Bg | [E] Export CSV | [5] Organic | [R] Reset"
        for bname in list(bin_objects.keys()):
            empty_single_bin(bname)
        status_banner.text = "Full station reset: score and all 5 bins set to 0."

    if key == "c":
        if cap is not None:
            cap.release()
        cam_index = (cam_index + 1) % 4
        new_cap = cv2.VideoCapture(cam_index, cv2.CAP_DSHOW)
        if not new_cap.isOpened():
            new_cap = cv2.VideoCapture(cam_index)
        configure_fast_camera(new_cap)
        cap = new_cap
        reset_idle_bg = True
        streak_bin = None
        streak_count = 0
        cam_header_text.text = f"FULL-FRAME VISION - CAM {cam_index} ({DETECTOR_BACKEND})"
        status_banner.text = f"Switched to Camera Index {cam_index}"


EditorCamera(position=(1.1, 1.35, 0), rotation=(22, -24, 0))
camera.z = -11.8


def on_exit():
    if cap is not None and cap.isOpened():
        cap.release()


app.exitFunc = on_exit

# =====================================================================
# Auto-Discovery Plugin Loader (Runs any .py placed inside /plugins)
# =====================================================================
import importlib
import pkgutil

try:
    import plugins
    _plugin_ctx = {"namespace": globals()}
    for _, _mod_name, _ in pkgutil.iter_modules(plugins.__path__):
        _mod = importlib.import_module(f"plugins.{_mod_name}")
        if hasattr(_mod, "register"):
            _mod.register(_plugin_ctx)
except ModuleNotFoundError:
    print("[INFO] No 'plugins' folder found; running core WasteVision 3D.")

app.run()