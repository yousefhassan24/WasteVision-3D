import os
import math
import wave
import struct
import random
import threading
import winsound
from ursina import Entity, Text, color, camera

# إعدادات الهوية الحسية لكل مادة (لون الإضاءة + الرسالة التحفيزية الفورية)
MATERIAL_PROFILES = {
    "Plastic": {
        "color": color.hex("#0EA5E9"),
        "hex": "#0EA5E9",
        "msg": "PLASTIC SAVED! Power saved = 3 hrs of phone charging!",
        "wav": "sfx_plastic_bubble.wav",
    },
    "Metal": {
        "color": color.hex("#FACC15"),
        "hex": "#FACC15",
        "msg": "METAL RECYCLED! Saves 95% energy vs raw aluminum!",
        "wav": "sfx_metal_chime.wav",
    },
    "Paper": {
        "color": color.hex("#F5E6D3"),
        "hex": "#F5E6D3",
        "msg": "PAPER RESCUED! Protecting NMU campus trees & water!",
        "wav": "sfx_paper_crisp.wav",
    },
    "Organic": {
        "color": color.hex("#22C55E"),
        "hex": "#22C55E",
        "msg": "ORGANIC SORTED! Heading to Hot Compost & Biogas!",
        "wav": "sfx_organic_nature.wav",
    },
    "General": {
        "color": color.hex("#A855F7"),
        "hex": "#A855F7",
        "msg": "ITEM CONTAINED! Keeping NMU campus clean & green!",
        "wav": "sfx_general_soft.wav",
    },
}


def _write_wav(filepath, samples, sample_rate=22050):
    with wave.open(filepath, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        packed = b"".join(
            struct.pack("<h", max(-32767, min(32767, int(s * 32767))))
            for s in samples
        )
        wf.writeframes(packed)


def _generate_material_sounds(sfx_dir):
    """يولّد مؤثرات صوتية مخصصة لكل مادة بصيغة WAV تلقائياً عند التشغيل."""
    os.makedirs(sfx_dir, exist_ok=True)
    sr = 22050

    p_path = os.path.join(sfx_dir, "sfx_plastic_bubble.wav")
    if not os.path.exists(p_path):
        dur = 0.45
        samples = []
        bubbles = [(0.00, 0.14, 420, 880), (0.12, 0.28, 540, 1120), (0.24, 0.44, 680, 1450)]
        for i in range(int(sr * dur)):
            t = i / sr
            val = 0.0
            for start, end, f0, f1 in bubbles:
                if start <= t <= end:
                    prog = (t - start) / (end - start)
                    freq = f0 + (f1 - f0) * (prog ** 1.6)
                    env = math.sin(math.pi * prog)
                    val += 0.45 * env * math.sin(2 * math.pi * freq * t)
            samples.append(val)
        _write_wav(p_path, samples, sr)

    m_path = os.path.join(sfx_dir, "sfx_metal_chime.wav")
    if not os.path.exists(m_path):
        dur = 0.55
        samples = []
        partials = [(1046.5, 0.40, 6.0), (1568.0, 0.30, 7.5), (2093.0, 0.22, 9.0), (2637.0, 0.14, 11.0)]
        for i in range(int(sr * dur)):
            t = i / sr
            val = sum(amp * math.exp(-decay * t) * math.sin(2 * math.pi * freq * t) for freq, amp, decay in partials)
            samples.append(val)
        _write_wav(m_path, samples, sr)

    pa_path = os.path.join(sfx_dir, "sfx_paper_crisp.wav")
    if not os.path.exists(pa_path):
        dur = 0.38
        samples = []
        rng = random.Random(42)
        for i in range(int(sr * dur)):
            t = i / sr
            env = math.sin(math.pi * min(1.0, t / dur))
            noise = (rng.uniform(-1, 1) * 0.18) * math.exp(-10 * t)
            tone = 0.35 * math.exp(-7 * t) * math.sin(2 * math.pi * 659.25 * t)
            samples.append(env * (noise + tone))
        _write_wav(pa_path, samples, sr)

    o_path = os.path.join(sfx_dir, "sfx_organic_nature.wav")
    if not os.path.exists(o_path):
        dur = 0.48
        samples = []
        notes = [(0.0, 392.0), (0.14, 523.25)]
        for i in range(int(sr * dur)):
            t = i / sr
            val = 0.0
            for start, freq in notes:
                if t >= start:
                    dt = t - start
                    val += 0.42 * math.exp(-8 * dt) * math.sin(2 * math.pi * freq * dt)
            samples.append(val)
        _write_wav(o_path, samples, sr)

    g_path = os.path.join(sfx_dir, "sfx_general_soft.wav")
    if not os.path.exists(g_path):
        dur = 0.32
        samples = []
        for i in range(int(sr * dur)):
            t = i / sr
            val = 0.38 * math.exp(-11 * t) * math.sin(2 * math.pi * 493.88 * t)
            samples.append(val)
        _write_wav(g_path, samples, sr)


def _extract_entities(bin_entry):
    """يستخرج كائنات Entity القابلة للتلوين سواء كان المدخل Entity أو dict من الأجزاء."""
    if bin_entry is None:
        return []
    if hasattr(bin_entry, "color"):
        return [bin_entry]
    if isinstance(bin_entry, dict):
        return [v for v in bin_entry.values() if hasattr(v, "color")]
    return []


def register(ctx):
    """يفعّل المؤثرات الصوتية والضوئية المخصصة لكل مادة مع شريط التفاعل اللحظي."""
    app_ns = ctx["namespace"]
    base_dir = app_ns.get("BASE_DIR", os.getcwd())
    sfx_dir = os.path.join(base_dir, "custom_sfx")
    _generate_material_sounds(sfx_dir)

    # تعطيل أصوات الفرز الافتراضية القديمة فقط مع إبقاء صوت البونص (combo_bonus) للـ QR
    trigger_fn = app_ns.get("trigger_sort_animation")
    main_globals = trigger_fn.__globals__ if (trigger_fn and hasattr(trigger_fn, "__globals__")) else {}
    orig_play = main_globals.get("play_sound_async") or app_ns.get("play_sound_async")
    if orig_play is not None:
        def _filtered_play_sound(sound_type="sort", *args, **kwargs):
            if sound_type == "combo_bonus":
                return orig_play(sound_type, *args, **kwargs)
            return None

        if "play_sound_async" in main_globals:
            main_globals["play_sound_async"] = _filtered_play_sound
        app_ns["play_sound_async"] = _filtered_play_sound

    toast_bg = Entity(
        parent=camera.ui,
        model="quad",
        color=color.rgba(0.06, 0.07, 0.09, 0.92),
        position=(0.0, 0.30, -0.22),
        scale=(0.76, 0.056),
        enabled=False,
    )
    toast_accent = Entity(
        parent=toast_bg,
        model="quad",
        color=color.hex("#22C55E"),
        position=(-0.49, 0, -0.02),
        scale=(0.02, 1.0),
    )
    toast_text = Text(
        text="",
        parent=toast_bg,
        origin=(0, 0),
        position=(0.01, 0, -0.05),
        scale=(0.88, 11.5),
        color=color.white,
    )

    state = {
        "hide_timer": 0.0,
        "glow_timer": 0.0,
        "lit_entities": [],  # قائمة من (entity, orig_color)
    }

    def _restore_lit_entities():
        for ent, orig_col in state["lit_entities"]:
            try:
                ent.color = orig_col
            except Exception:
                pass
        state["lit_entities"].clear()

    def _play_material_wav(bin_name):
        if not app_ns.get("sfx_enabled", True):
            return
        prof = MATERIAL_PROFILES.get(bin_name, MATERIAL_PROFILES["General"])
        wav_path = os.path.join(sfx_dir, prof["wav"])
        if os.path.exists(wav_path):
            threading.Thread(
                target=lambda: winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC),
                daemon=True,
            ).start()

    def _trigger_sensory_feedback(bin_name):
        prof = MATERIAL_PROFILES.get(bin_name, MATERIAL_PROFILES["General"])

        # 1. تشغيل الصوت المخصص للمادة
        _play_material_wav(bin_name)

        # 2. إظهار رسالة التفاعل البيئي الفورية بلون المادة
        toast_accent.color = prof["color"]
        toast_text.text = prof["msg"]
        toast_text.color = prof["color"]
        toast_bg.enabled = True
        state["hide_timer"] = 3.2

        # 3. وميض ضوئي تفاعلي آمن على أجزاء السلة في المجسم 3D
        _restore_lit_entities()
        bin_objs = app_ns.get("bin_objects", {})
        entities = _extract_entities(bin_objs.get(bin_name))
        for ent in entities:
            state["lit_entities"].append((ent, ent.color))
            ent.color = prof["color"]
        if state["lit_entities"]:
            state["glow_timer"] = 1.6

    prev_trigger = app_ns["trigger_sort_animation"]

    def trigger_with_sensory(bin_name, detected_label="Manual", conf_pct=100.0):
        was_busy = app_ns.get("is_busy", False)
        is_full = app_ns["fill_levels"].get(bin_name, 0.0) >= 100.0
        prev_trigger(bin_name, detected_label, conf_pct)
        if not was_busy and not is_full and bin_name in app_ns.get("bin_objects", {}):
            _trigger_sensory_feedback(bin_name)

    app_ns["trigger_sort_animation"] = trigger_with_sensory

    class SensoryTimer(Entity):
        def update(self):
            from ursina import time as utime
            dt = utime.dt
            if state["hide_timer"] > 0:
                state["hide_timer"] -= dt
                if state["hide_timer"] <= 0:
                    toast_bg.enabled = False

            if state["glow_timer"] > 0:
                state["glow_timer"] -= dt
                if state["glow_timer"] <= 0:
                    _restore_lit_entities()

    SensoryTimer()
    print("[PLUGIN] Loaded: material_sensory_feedback (Custom Material Sounds + 3D Glow + Eco Toast)")