from ursina import mouse, held_keys, time


def register(ctx):
    """يضيف تحكم الدوران 360 درجة حول محور السلة بالماوس والأسهم ومفتاح T."""
    app_ns = ctx["namespace"]
    station = app_ns["station"]
    spin_state = {"auto": False}

    orig_update = app_ns.get("update")
    orig_input = app_ns.get("input")

    def wrapped_update():
        if spin_state["auto"]:
            station.rotation_y = (station.rotation_y + 28.0 * time.dt) % 360.0
        if mouse.right:
            station.rotation_y = (station.rotation_y - mouse.velocity[0] * 180.0) % 360.0
            station.rotation_x = max(-35.0, min(45.0, station.rotation_x + mouse.velocity[1] * 120.0))
        if held_keys["left arrow"]:
            station.rotation_y = (station.rotation_y + 90.0 * time.dt) % 360.0
        if held_keys["right arrow"]:
            station.rotation_y = (station.rotation_y - 90.0 * time.dt) % 360.0
        if orig_update:
            orig_update()

    def wrapped_input(key):
        if key == "t":
            spin_state["auto"] = not spin_state["auto"]
            if "status_banner" in app_ns:
                app_ns["status_banner"].text = "360° Spin: ON" if spin_state["auto"] else "360° Spin: OFF"
        if orig_input:
            orig_input(key)

    app_ns["update"] = wrapped_update
    app_ns["input"] = wrapped_input
    print("[PLUGIN] Loaded: station_360_controls (Right-Drag / Arrows / [T])")