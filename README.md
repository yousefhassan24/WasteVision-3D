# WasteVision 3D - Smart Circular Campus

AI-driven 5-compartment smart recycling station with a real-time **Ursina 3D Digital Twin** and gamified campus rewards (**NMU Faculty Cup**), developed by **Team TeraByte** (Faculty of Computer Science & Engineering, New Mansoura University) for the **Green Loop Sustainability Competition**.

## Overview
Traditional campus recycling bins rely on open-loop user compliance, leading to organic cross-contamination and lost material value. **WasteVision 3D** closes the loop at the point of disposal using real-time computer vision, automated 5-stream routing, isolated organic hygiene control, and faculty-level gamification.

## Key Engineering Metrics
- **Test Accuracy:** 92.39% (`Macro F1`: 92.02%) across 9 waste classes
- **Model Inference Speed:** 65.65 ms per frame (end-to-end 2-frame lock in `< 0.25 s`)
- **Audited Dataset:** 26,216 deduplicated images (`MD5` & `SHA-256` verified, zero train/val/test leakage) refined from 43,920 raw samples
- **5-Stream Routing:** `Plastic`, `Metal`, `Paper` (AI + HSV area filter), `General` (Glass, Textile, Battery, Trash), and isolated `Organic` chute (manual hygiene button only)

## Tech Stack
- **Computer Vision & Deep Learning:** OpenCV, YOLOv8n + HSV Hand Mask, Fine-tuned MobileNetV2 (TensorFlow / Keras)
- **3D Digital Twin & UI:** Ursina Engine
- **Backend & Connectivity:** Python Modular Plugin Architecture, Cloudflare Tunnel (`trycloudflare`)
- **Local Persistence:** Structured `JSON` & `CSV` telemetry and leaderboard logging

## Project Structure
- `wastevision_app.py` — Main real-time vision pipeline, 3D Digital Twin, and dynamic plugin loader
- `train_model.py` — MobileNetV2 two-stage training and fine-tuning pipeline
- `prepare_dataset.py` & `audit_dataset.py` — MD5/SHA-256 deduplication and stratified dataset splitting
- `plugins/` — Modular extensions (including `NMU Faculty Cup` dynamic QR rewards server)
- `models/` — Trained model weights (`wastevision_mobilenetv2.keras`, `yolov8n.pt`) and evaluation metrics

## Visual Validation & Dataset Audit
### Confusion Matrix (92.39% Test Accuracy)
![Confusion Matrix](models/confusion_matrix.png)

### Training & Fine-Tuning Curves
![Training Curves](models/training_curves.png)

### Audited Class Distribution (26,216 Images)
![Class Distribution](class_distribution.png)

## Quick Start
1. Clone the repository:
```bash
git clone [https://github.com/yousefhassan24/WasteVision-3D.git](https://github.com/yousefhassan24/WasteVision-3D.git)
cd WasteVision-3D
```
2. Install dependencies:
```bash
pip install -r requirements.txt
```
3. Run the live station & 3D Digital Twin:
```bash
python wastevision_app.py
```

## Team TeraByte — New Mansoura University
Built as the validated software prototype pillar of the **Smart Circular Campus** initiative alongside **Hot Compost**, **CIRCUIT** (Biogas), and **EcoTENG** (Triboelectric Energy Harvesting).
