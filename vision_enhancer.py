import cv2
import numpy as np


def analyze_paper_cues(bgr_crop):
    """يفحص التشبع اللوني والسطوع لتمييز الورق الأبيض عن الإلكترونيات الداكنة."""
    if bgr_crop is None or bgr_crop.size == 0:
        return 100.0, 100.0, 0.0
    hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
    mean_sat = float(np.mean(hsv[:, :, 1]))
    mean_val = float(np.mean(hsv[:, :, 2]))
    white_ratio = float(
        np.count_nonzero((hsv[:, :, 1] < 65) & (hsv[:, :, 2] > 145))
    ) / float(max(1, bgr_crop.shape[0] * bgr_crop.shape[1]))
    return mean_sat, mean_val, white_ratio


def detect_small_waste_candidates(bgr_frame, yolo_detector, person_labels, ignored_labels, portable_labels):
    """يكتشف الأجسام الصغيرة (بدءاً من 0.3% من الكادر) بدقة 480px بدون تكرار تحميل الموديل."""
    fh, fw = bgr_frame.shape[:2]
    frame_area = float(fh * fw)
    person_boxes = []
    waste_candidates = []

    if yolo_detector is None:
        return person_boxes, waste_candidates

    results = yolo_detector.predict(bgr_frame, imgsz=480, conf=0.20, verbose=False)
    if len(results) > 0 and results[0].boxes is not None:
        boxes = results[0].boxes
        for (x1, y1, x2, y2), cls_id, conf in zip(
            boxes.xyxy.cpu().numpy(),
            boxes.cls.cpu().numpy().astype(int),
            boxes.conf.cpu().numpy()
        ):
            label = results[0].names.get(cls_id, "")
            box = (int(x1), int(y1), int(x2), int(y2))
            if label in person_labels:
                person_boxes.append(box)
            elif label in ignored_labels:
                continue
            elif label in portable_labels or label == "cell phone":
                bw, bh = max(1, box[2] - box[0]), max(1, box[3] - box[1])
                area_ratio = (bw * bh) / frame_area
                if 0.003 <= area_ratio <= 0.48:
                    closeness = area_ratio * (0.70 + 0.30 * (box[3] / float(fh)))
                    waste_candidates.append({
                        "box": box,
                        "coco_label": label,
                        "det_conf": float(conf),
                        "closeness": closeness,
                    })

    waste_candidates.sort(key=lambda item: item["closeness"], reverse=True)
    return person_boxes, waste_candidates


def smart_classify_with_existing_model(ai_model, crop_batch, bgr_crop, coco_label, class_names, class_to_bin):
    """يستخدم wastevision_mobilenetv2.keras المحمّل مسبقاً مع تصحيح الورق الأبيض الصغير."""
    preds = ai_model(crop_batch, training=False).numpy()[0]
    prob_map = {cls: float(preds[i]) for i, cls in enumerate(class_names)}
    mean_sat, mean_val, white_ratio = analyze_paper_cues(bgr_crop)

    # فك الارتباط القسري لـ cell phone إذا كان الجسم ورقة بيضاء صغيرة
    if coco_label == "cell phone":
        if white_ratio >= 0.35 or (mean_val > 140 and mean_sat < 70):
            paper_conf = max(0.86, prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0))
            return True, "Paper", "PAPER / NOTE", min(0.98, paper_conf)
        elif prob_map.get("battery", 0.0) >= 0.65:
            return True, "General", "E-WASTE", prob_map.get("battery", 0.0)

    paper_boost = 0.22 if (white_ratio >= 0.42 and mean_sat < 65) else 0.0
    bin_scores = {
        "Plastic": prob_map.get("plastic", 0.0),
        "Metal": prob_map.get("metal", 0.0),
        "Paper": min(0.99, prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0) + paper_boost),
        "General": sum(
            prob_map[c] for c in class_names
            if class_to_bin[c] == "General" and c not in ("organic", "textile")
        ),
    }

    ranked = sorted(bin_scores.items(), key=lambda kv: kv[1], reverse=True)
    best_bin, best_conf = ranked[0]
    margin = best_conf - ranked[1][1]
    display_label = "PAPER" if best_bin == "Paper" else best_bin.upper()
    return (best_conf >= 0.68 and margin >= 0.20), best_bin, display_label, best_conf