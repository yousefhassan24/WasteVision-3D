from ursina import (
    Ursina, Entity, color, Sky, DirectionalLight, AmbientLight,
    Text, curve, destroy, invoke, EditorCamera, camera, window
)

app = Ursina(title="WasteVision 3D - Smart Sorting Station", borderless=False)

# إعدادات الإضاءة والخلفية
window.color = color.hex("#E6EAF0")
Sky(color=color.hex("#E6EAF0"))
DirectionalLight(y=10, z=-10, shadows=True, rotation=(45, -35, 0))
AmbientLight(color=color.rgba(180, 180, 180, 255))

# ألوان التصميم الأصلي للسلة
BEIGE_BODY = color.hex("#D6C7B2")
BEIGE_DARK = color.hex("#BFAEA0")
MATTE_BLACK = color.hex("#1E2022")
TRIM_RED = color.hex("#C83E37")
METAL_SILVER = color.hex("#A8B0B8")

# بيانات الأقسام الأربعة (من اليسار لليمين)
BINS_CONFIG = [
    {"name": "Plastic", "ar": "بلاستيك", "x": -2.4, "accent": color.hex("#2B8CBE"), "key": "1"},
    {"name": "Metal",   "ar": "معادن",   "x": -0.8, "accent": color.hex("#E69F00"), "key": "2"},
    {"name": "Paper",   "ar": "ورق",     "x":  0.8, "accent": color.hex("#009E73"), "key": "3"},
    {"name": "General", "ar": "عام",     "x":  2.4, "accent": color.hex("#CC79A7"), "key": "4"},
]

# مجسم السلة الرئيسي
station = Entity(name="SmartWasteStation")

# 1. القاعدة السفلية والجسم الرئيسي البيج
base_plinth = Entity(
    parent=station, model="cube", color=MATTE_BLACK,
    position=(0, 0.08, 0), scale=(6.5, 0.16, 2.25)
)
main_body = Entity(
    parent=station, model="cube", color=BEIGE_BODY,
    position=(0, 1.15, 0), scale=(6.4, 2.0, 2.15)
)

# 2. الإطارات الجانبية السوداء واللمسات الحمراء (Industrial Exoskeleton)
for side_x in (-3.26, 3.26):
    Entity(parent=station, model="cube", color=MATTE_BLACK,
           position=(side_x, 1.15, 0), scale=(0.18, 2.12, 2.28))
    Entity(parent=station, model="cube", color=TRIM_RED,
           position=(side_x * 1.01, 1.85, 0), scale=(0.06, 0.35, 1.6))

# فواصل رأسية بين الأبواب الأربعة
for div_x in (-1.6, 0.0, 1.6):
    Entity(parent=station, model="cube", color=MATTE_BLACK,
           position=(div_x, 1.05, -1.08), scale=(0.08, 1.85, 0.06))

# 3. وحدة الإلكترونيات العلوية (Electronics Box + Sensor + Antenna)
elec_collar = Entity(
    parent=station, model="cylinder", color=TRIM_RED,
    position=(0, 2.18, 0.25), scale=(1.1, 0.14, 1.1)
)
elec_box = Entity(
    parent=station, model="cube", color=BEIGE_BODY,
    position=(0, 2.52, 0.25), scale=(2.3, 0.56, 1.05)
)
elec_top_cap = Entity(
    parent=station, model="cube", color=MATTE_BLACK,
    position=(0, 2.82, 0.25), scale=(2.34, 0.08, 1.09)
)
# عدسة الكاميرا/الحساس في الوحدة العلوية
sensor_housing = Entity(
    parent=station, model="cube", color=MATTE_BLACK,
    position=(0.85, 2.55, -0.30), scale=(0.28, 0.28, 0.12)
)
sensor_lens = Entity(
    parent=station, model="sphere", color=color.hex("#111111"),
    position=(0.85, 2.55, -0.36), scale=(0.14, 0.14, 0.08)
)
# لمبة الحالة (Status LED)
status_led = Entity(
    parent=station, model="sphere", color=color.lime,
    position=(-0.85, 2.62, -0.28), scale=0.11
)
# الأنتينا
antenna = Entity(
    parent=station, model="cylinder", color=MATTE_BLACK,
    position=(0.95, 3.15, 0.55), scale=(0.04, 0.65, 0.04)
)

# 4. بناء الأقسام الأربعة (الأبواب + الفتحات الحمراء + الأغطية المتحركة)
bin_objects = {}
counts = {b["name"]: 0 for b in BINS_CONFIG}

for b in BINS_CONFIG:
    bx = b["x"]
    bname = b["name"]

    # الباب الأمامي
    door = Entity(
        parent=station, model="cube", color=BEIGE_DARK,
        position=(bx, 1.02, -1.08), scale=(1.44, 1.70, 0.05)
    )
    # مقبض الباب والمفصلات
    Entity(parent=station, model="cube", color=METAL_SILVER,
           position=(bx + 0.52, 1.02, -1.12), scale=(0.06, 0.32, 0.06))
    for hinge_y in (0.45, 1.55):
        Entity(parent=station, model="cube", color=METAL_SILVER,
               position=(bx - 0.66, hinge_y, -1.11), scale=(0.08, 0.14, 0.04))

    # اسم القسم على الباب
    Text(
        text=bname.upper(), parent=station,
        position=(bx - 0.42, 1.28, -1.12), scale=4.2, color=MATTE_BLACK
    )
    count_label = Text(
        text="0", parent=station,
        position=(bx - 0.08, 0.85, -1.12), scale=5.0, color=TRIM_RED
    )

    # إطار الفتحة العلوية الأحمر + التجويف الداخلي
    Entity(parent=station, model="cube", color=TRIM_RED,
           position=(bx, 2.17, -0.15), scale=(1.36, 0.06, 1.32))
    Entity(parent=station, model="cube", color=color.hex("#0D0D0D"),
           position=(bx, 2.18, -0.15), scale=(1.14, 0.05, 1.10))

    # مفصلة الغطاء (Pivot) عند الحافة الخلفية للفتحة لفتح واقعي
    lid_hinge = Entity(parent=station, position=(bx, 2.22, 0.38))
    lid_mesh = Entity(
        parent=lid_hinge, model="cube", color=MATTE_BLACK,
        position=(0, 0, -0.53), scale=(1.16, 0.07, 1.08)
    )

    bin_objects[bname] = {
        "hinge": lid_hinge,
        "count_label": count_label,
        "x": bx,
        "accent": b["accent"]
    }

# واجهة معلومات تجريبية أعلى الشاشة (HUD)
hud_title = Text(
    text="WasteVision 3D | Press [1] Plastic  [2] Metal  [3] Paper  [4] General | Right-Click Drag to Orbit",
    position=(-0.85, 0.46), scale=1.05, color=MATTE_BLACK
)
status_banner = Text(
    text="Status: Ready (Waiting for Waste Input...)",
    position=(-0.85, 0.41), scale=1.15, color=TRIM_RED
)

is_busy = False

def create_waste_prop(bin_name, x_pos):
    """إنشاء مجسم 3D بسيط يعبر عن نوع المخلف"""
    if bin_name == "Plastic":
        return Entity(model="cylinder", color=color.hex("#38BDF8"), position=(x_pos, 3.6, -0.15), scale=(0.28, 0.65, 0.28))
    elif bin_name == "Metal":
        return Entity(model="cylinder", color=color.hex("#94A3B8"), position=(x_pos, 3.6, -0.15), scale=(0.32, 0.45, 0.32))
    elif bin_name == "Paper":
        return Entity(model="cube", color=color.hex("#F8FAFC"), position=(x_pos, 3.6, -0.15), scale=(0.55, 0.12, 0.45), rotation=(15, 25, 10))
    else:
        return Entity(model="sphere", color=color.hex("#F59E0B"), position=(x_pos, 3.6, -0.15), scale=0.42)

def trigger_sort_animation(bin_name):
    global is_busy
    if is_busy or bin_name not in bin_objects:
        return

    is_busy = True
    target = bin_objects[bin_name]
    hinge = target["hinge"]
    bx = target["x"]

    # تحديث الحالة واللمبة
    status_led.color = target["accent"]
    status_banner.text = f"Detected -> Routing to [{bin_name.upper()}] Compartment..."

    # 1. فتح الغطاء
    hinge.animate_rotation_x(68, duration=0.35, curve=curve.out_cubic)

    # 2. ظهور وسقوط المخلف داخل الفتحة
    waste_item = create_waste_prop(bin_name, bx)
    waste_item.animate_position((bx, 1.45, -0.15), duration=0.55, delay=0.25, curve=curve.in_quad)
    waste_item.animate_rotation((180, 120, 45), duration=0.55, delay=0.25)

    def finish_cycle():
        global is_busy
        destroy(waste_item)
        counts[bin_name] += 1
        target["count_label"].text = str(counts[bin_name])
        hinge.animate_rotation_x(0, duration=0.35, curve=curve.in_out_cubic)
        status_led.color = color.lime
        status_banner.text = f"Sorted into [{bin_name.upper()}]! Total {bin_name}: {counts[bin_name]}"
        is_busy = False

    invoke(finish_cycle, delay=0.85)

def input(key):
    for b in BINS_CONFIG:
        if key == b["key"]:
            trigger_sort_animation(b["name"])

# كاميرا تفاعلية بزاوية عرض ثلاثية الأبعاد
ec = EditorCamera(position=(0, 1.35, 0), rotation=(22, -24, 0))
camera.z = -9.2

app.run()