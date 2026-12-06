from ursina import Entity, Text, color, camera


def register(ctx):
    """يخفي جدول IoT من الواجهة لإظهار السلة كاملة، ويضيف أزرار [-] / [+] لباقي الجداول بمحاذاة دقيقة."""
    app_ns = ctx["namespace"]

    quads = [
        e for e in camera.ui.children
        if hasattr(e, "model") and e.model and getattr(e.model, "name", "") == "quad"
    ]

    top_bg = next((q for q in quads if q.x < -0.3 and q.y > 0.35), None)
    iot_bg = next((q for q in quads if q.x < -0.3 and q.y < -0.15), None)
    iot_hdr = next((q for q in quads if q.x < -0.3 and -0.12 <= q.y <= -0.05), None)
    cam_bg = next((q for q in quads if q.x > 0.3 and q.y > 0.05 and q.scale_y > 0.2), None)
    ai_bg = next((q for q in quads if q.x > 0.3 and q.y < -0.10), None)

    # ضبط عرض ومكان الصندوق العلوي ليحتوي النصوص من اليسار وزرار [-] من اليمين بالكامل
    if top_bg is not None:
        top_bg.x = -0.435
        top_bg.scale_x = 0.86

    # 1. إخفاء جدول IoT بالكامل من الشاشة (مع استمرار تسجيل الـ CSV في الخلفية)
    iot_title = next(
        (c for c in camera.ui.children if isinstance(c, Text) and "LIVE IoT" in c.text),
        None
    )
    for item in (
        iot_bg,
        iot_hdr,
        iot_title,
        app_ns.get("iot_sensor_text"),
        app_ns.get("impact_weight_text"),
        app_ns.get("impact_co2_text"),
        app_ns.get("bin_breakdown_text"),
        app_ns.get("csv_status_text"),
    ):
        if item is not None:
            item.enabled = False

    # 2. إبقاء أزرار الطي والفتح لباقي الجداول الثلاثة
    groups = {
        "top": {
            "items": [top_bg, app_ns["score_text"], app_ns["mode_text"]],
            "btn_pos": (-0.045, 0.446),
            "color": color.hex("#334155"),
            "open": True,
        },
        "cam": {
            "items": [cam_bg, app_ns["cam_screen"]],
            "btn_pos": (0.81, 0.385),
            "color": color.hex("#7F1D1D"),
            "open": True,
        },
        "ai": {
            "items": [
                ai_bg,
                app_ns["ai_class_text"],
                app_ns["ai_conf_text"],
                app_ns["stability_text"],
                app_ns["status_banner"],
            ],
            "btn_pos": (0.81, -0.115),
            "color": color.hex("#1E3A8A"),
            "open": True,
        },
    }

    def make_toggle(key):
        g = groups[key]
        bx, by = g["btn_pos"]
        btn = Entity(
            parent=camera.ui,
            model="quad",
            collider="box",
            color=g["color"],
            position=(bx, by, -0.15),
            scale=(0.048, 0.032),
        )
        lbl = Text(
            text="[-]",
            parent=camera.ui,
            origin=(0, 0),
            position=(bx, by, -0.20),
            scale=0.70,
            color=color.white,
        )

        def on_click():
            g["open"] = not g["open"]
            lbl.text = "[-]" if g["open"] else "[+]"
            for item in g["items"]:
                if item is not None:
                    item.enabled = g["open"]

        btn.on_click = on_click

    for k in groups:
        make_toggle(k)

    print("[PLUGIN] Loaded: collapsible_sidebar (IoT panel hidden; 3D station unobstructed)")