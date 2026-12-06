import os
import csv
from datetime import datetime


REAL_CSV_HEADERS = [
    "Timestamp",
    "Session_ID",
    "Event_Type",
    "Detected_Item",
    "Target_Bin",
    "AI_Confidence_Pct",
    "Bin_Fill_Pct",
    "Total_Sorted_Count",
    "Diversion_Rate_Pct",
]


def register(ctx):
    """ينظف الواجهة وملف الـ CSV من أي أرقام افتراضية ويبقي على بيانات السلة الحقيقية فقط."""
    app_ns = ctx["namespace"]
    csv_path = app_ns["CSV_REPORT_PATH"]
    session_id = app_ns["SESSION_ID"]

    # 1. تنظيف ملف الـ CSV أو إعادة إنشائه بالأعمدة الحقيقية فقط إذا كان بالهيكل القديم
    def ensure_clean_csv():
        needs_reinit = not os.path.exists(csv_path)
        if not needs_reinit:
            try:
                with open(csv_path, mode="r", encoding="utf-8-sig") as f:
                    first_line = f.readline().strip()
                if "Est_Weight_g" in first_line or not first_line:
                    needs_reinit = True
            except Exception:
                needs_reinit = True

        if needs_reinit:
            with open(csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(REAL_CSV_HEADERS)

    def clean_append_csv(
        event_type, item_label, bin_name, conf_pct,
        weight_g, co2_g, val_egp, bin_fill_pct, total_cnt, diversion_pct
    ):
        try:
            ensure_clean_csv()
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(csv_path, mode="a", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow([
                    ts,
                    session_id,
                    event_type,
                    item_label,
                    bin_name,
                    f"{conf_pct:.1f}",
                    f"{bin_fill_pct:.1f}",
                    total_cnt,
                    f"{diversion_pct:.1f}",
                ])
            return True
        except Exception:
            return False

    ensure_clean_csv()
    app_ns["init_csv_logger"] = ensure_clean_csv
    app_ns["append_csv_record"] = clean_append_csv

    # 2. تصفير معاملات الافتراضيات في الذاكرة
    if "BIN_IMPACT_METRICS" in app_ns:
        for b_key in app_ns["BIN_IMPACT_METRICS"]:
            app_ns["BIN_IMPACT_METRICS"][b_key] = {"weight_g": 0.0, "co2_g": 0.0, "value_egp": 0.0}

    # 3. تحديث الشريط العلوي ليعرض إحصائيات الفرز الحقيقية فقط
    def real_score_hud():
        total_cnt = app_ns.get("total_sorted", 0)
        sfx_label = "ON" if app_ns.get("sound_enabled", True) else "OFF"
        div_rate = app_ns["compute_diversion_rate"]()
        app_ns["score_text"].text = f"SORTED ITEMS: {total_cnt}   |   DIVERSION: {div_rate:.1f}%   |   SFX: {sfx_label}"

    # 4. تحديث لوحة الإحصائيات لعرض حالة السلة ونسبة التحويل الحقيقية فقط
    def real_analytics_hud(last_csv_msg=None):
        cum = app_ns["cumulative_counts"]
        fills = app_ns["fill_levels"]
        div_rate = app_ns["compute_diversion_rate"]()
        rows_cnt = app_ns.get("csv_rows_written", 0)

        avg_fill = sum(fills.values()) / max(1, len(fills))
        app_ns["impact_weight_text"].text = f"Diversion Rate: {div_rate:.1f}%  |  Avg Station Fill: {avg_fill:.0f}%"
        app_ns["impact_co2_text"].text = (
            f"Fill -> P:{fills['Plastic']:.0f}% | M:{fills['Metal']:.0f}% | "
            f"Ppr:{fills['Paper']:.0f}% | Org:{fills['Organic']:.0f}% | Gen:{fills['General']:.0f}%"
        )
        app_ns["bin_breakdown_text"].text = (
            f"Count -> P: {cum['Plastic']} | M: {cum['Metal']} | "
            f"Paper: {cum['Paper']} | Org: {cum['Organic']} | Gen: {cum['General']}"
        )

        if last_csv_msg:
            app_ns["csv_status_text"].text = last_csv_msg
        else:
            app_ns["csv_status_text"].text = f"Log: recycling_analytics_report.csv ({rows_cnt} real rows)"

    # 5. تنقية شريط الحالة السفلي من النقاط الوهمية (+100 pts)
    orig_trigger = app_ns["trigger_sort_animation"]

    def clean_trigger_sort(bin_name, detected_label="Manual", conf_pct=100.0):
        orig_trigger(bin_name, detected_label, conf_pct)
        fill_now = int(round(app_ns["fill_levels"][bin_name]))
        app_ns["status_banner"].text = f"Sorted [{detected_label.upper()}] -> {bin_name} Bin ({fill_now}% Full)"

    app_ns["refresh_score_hud"] = real_score_hud
    app_ns["refresh_analytics_hud"] = real_analytics_hud
    app_ns["trigger_sort_animation"] = clean_trigger_sort

    real_score_hud()
    real_analytics_hud()
    print("[PLUGIN] Loaded: real_metrics_only (Clean CSV Schema & Real Bin Metrics Only)")