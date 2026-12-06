import cv2
import numpy as np


def _analyze_paper_cues(bgr_crop):
    if bgr_crop is None or bgr_crop.size == 0:
        return 100.0, 100.0, 0.0
    hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
    mean_sat = float(np.mean(hsv[:, :, 1]))
    mean_val = float(np.mean(hsv[:, :, 2]))
    white_ratio = float(
        np.count_nonzero((hsv[:, :, 1] < 65) & (hsv[:, :, 2] > 145))
    ) / float(max(1, bgr_crop.shape[0] * bgr_crop.shape[1]))
    return mean_sat, mean_val, white_ratio


def register(ctx):
    """تربط تحسين اكتشاف الأجسام الصغيرة والورق الأبيض تلقائياً بالمحرك الأساسي."""
    app_ns = ctx["namespace"]

    # السماح لـ YOLO بالتقاط cell phone لفحصه هل هو هاتف أم ورقة بيضاء صغيرة
    if "PORTABLE_WASTE_LABELS" in app_ns:
        app_ns["PORTABLE_WASTE_LABELS"].add("cell phone")

    orig_detect = app_ns.get("detect_full_frame_entities")
    orig_classify = app_ns.get("classify_with_semantic_fusion")

    def enhanced_detect(bgr_frame, idle_bg_float, warmup_remaining=0):
        fh, fw = bgr_frame.shape[:2]
        frame_area = float(fh * fw)
        yolo_det = app_ns.get("yolo_detector")

        if app_ns.get("DETECTOR_BACKEND") == "YOLOv8" and yolo_det is not None:
            person_boxes = []
            waste_candidates = []
            # رفع دقة الفحص إلى 480px وخفض الحد الأدنى للمساحة لالتقاط الورق الصغير
            results = yolo_det.predict(bgr_frame, imgsz=480, conf=0.20, verbose=False)
            if len(results) > 0 and results[0].boxes is not None:
                boxes = results[0].boxes
                for (x1, y1, x2, y2), cls_id, conf in zip(
                    boxes.xyxy.cpu().numpy(),
                    boxes.cls.cpu().numpy().astype(int),
                    boxes.conf.cpu().numpy()
                ):
                    label = results[0].names.get(cls_id, "")
                    box = (int(x1), int(y1), int(x2), int(y2))
                    if label in app_ns["PERSON_LABELS"]:
                        person_boxes.append(box)
                    elif label in app_ns["IGNORED_ROOM_LABELS"] or label in app_ns["IGNORED_FOOD_LABELS"]:
                        continue
                    elif label in app_ns["PORTABLE_WASTE_LABELS"]:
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
            if waste_candidates:
                waste_candidates.sort(key=lambda item: item["closeness"], reverse=True)
                app_ns["_last_bgr_frame"] = bgr_frame
                return person_boxes, waste_candidates, True

        app_ns["_last_bgr_frame"] = bgr_frame
        return orig_detect(bgr_frame, idle_bg_float, warmup_remaining)

    def enhanced_classify(preds, coco_label=""):
        class_names = app_ns["CLASS_NAMES"]
        prob_map = {cls: float(preds[i]) for i, cls in enumerate(class_names)}

        # فك الارتباط القسري لـ cell phone إذا كان الجسم ورقة بيضاء صغيرة
        if coco_label == "cell phone":
            frame = app_ns.get("_last_bgr_frame")
            cands = app_ns.get("cached_waste_candidates", [])
            white_ratio, mean_val, mean_sat = 0.0, 100.0, 100.0
            if frame is not None and len(cands) > 0:
                x1, y1, x2, y2 = cands[0]["box"]
                mean_sat, mean_val, white_ratio = _analyze_paper_cues(frame[y1:y2, x1:x2])

            if white_ratio >= 0.35 or (mean_val > 140 and mean_sat < 70):
                paper_conf = max(0.86, prob_map.get("paper", 0.0) + prob_map.get("cardboard", 0.0))
                return True, "Paper", "PAPER / NOTE", min(0.98, paper_conf)

        return orig_classify(preds, coco_label)

    app_ns["detect_full_frame_entities"] = enhanced_detect
    app_ns["classify_with_semantic_fusion"] = enhanced_classify
    print("[PLUGIN] Loaded: small_paper_vision (480px + HSV Paper Filter)")