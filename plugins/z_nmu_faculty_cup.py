import os
import csv
import json
import threading
from PIL import Image
from ursina import Entity, Text, Texture, color, camera

NMU_FACULTIES = [
    "Computer Science",
    "Engineering",
    "Law",
    "Business",
    "Pharmacy",
    "Dentistry",
    "Human Medicine",
    "Health Sciences",
]


def _find_reward_handler_class():
    """يبحث في الذاكرة عن كلاس RewardHandler الخاص بسيرفر الـ QR لتطوير صفحة الموبايل دون لمس الملف الأصلي."""
    import gc
    from http.server import BaseHTTPRequestHandler
    for obj in gc.get_objects():
        if isinstance(obj, type) and issubclass(obj, BaseHTTPRequestHandler) and obj.__name__ == "RewardHandler":
            return obj
    return None


def register(ctx):
    """إضافة مستقلة تماماً: اختيار الكلية أثناء كتابة الاسم على الموبايل + زر FAC داخل الشريط الأحمر."""
    app_ns = ctx["namespace"]
    base_dir = app_ns.get("BASE_DIR", os.getcwd())
    registry_json_path = os.path.join(base_dir, "users_registry.json")
    faculty_map_path = os.path.join(base_dir, "user_faculties_map.json")
    faculties_csv_path = os.path.join(base_dir, "nmu_faculties_ranking.csv")
    winner_csv_path = os.path.join(base_dir, "winning_faculty_top_students.csv")
    nmu_bg_path = os.path.join(base_dir, "nmu_bg.jpg")

    state = {
        "user_faculties": {},      # uid -> faculty_name
        "fp_or_token_fac": {},     # token/fp -> faculty_name
        "last_reg_mtime": 0.0,
        "fac_page_open": False,
        "dirty": True,
    }
    lock = threading.Lock()

    def _load_faculty_map():
        if os.path.exists(faculty_map_path):
            try:
                with open(faculty_map_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                state["user_faculties"] = data.get("users", {})
                state["fp_or_token_fac"] = data.get("devices", {})
            except Exception:
                pass

    def _save_faculty_map():
        try:
            with open(faculty_map_path, "w", encoding="utf-8") as f:
                json.dump(
                    {"users": state["user_faculties"], "devices": state["fp_or_token_fac"]},
                    f, ensure_ascii=False, indent=2
                )
        except Exception:
            pass

    _load_faculty_map()

    def _read_users_registry():
        if not os.path.exists(registry_json_path):
            return {}
        try:
            with open(registry_json_path, "r", encoding="utf-8") as f:
                return json.load(f).get("users", {})
        except Exception:
            return {}

    # =========================================================================
    # 1. حقن قائمة الكليات الثماني داخل صفحة الموبايل الأصلية (/claim) في الذاكرة
    # =========================================================================
    handler_cls = _find_reward_handler_class()
    if handler_cls is not None:
        orig_do_GET = handler_cls.do_GET
        orig_do_POST = handler_cls.do_POST

        faculty_opts = "".join(f'<option value="{f}">{f}</option>' for f in NMU_FACULTIES)
        injected_script_and_select = f"""
<script>
(function() {{
  window.addEventListener("DOMContentLoaded", function() {{
    const nameBox = document.getElementById("name_box");
    const saveBtn = nameBox ? nameBox.querySelector("button") : null;
    if (nameBox && saveBtn && !document.getElementById("ufaculty")) {{
      const lbl = document.createElement("div");
      lbl.innerText = "اختر كليتك (مرة واحدة فقط):";
      lbl.style.cssText = "font-size:13px; color:#F5E6D3; margin-top:10px;";
      const sel = document.createElement("select");
      sel.id = "ufaculty";
      sel.innerHTML = `{faculty_opts}`;
      sel.style.cssText = "width:90%; padding:10px; border-radius:8px; border:1px solid #7F1D1D; background:#141010; color:#fff; margin-top:6px; font-size:15px; text-align:center;";
      nameBox.insertBefore(lbl, saveBtn);
      nameBox.insertBefore(sel, saveBtn);
    }}
  }});

  const _origFetch = window.fetch;
  window.fetch = function(url, opts) {{
    if (url === "/api/name" && opts && opts.body) {{
      try {{
        const parsed = JSON.parse(opts.body);
        const sel = document.getElementById("ufaculty");
        if (sel) parsed.faculty = sel.value;
        opts.body = JSON.stringify(parsed);
      }} catch (e) {{}}
    }}
    return _origFetch.apply(this, arguments);
  }};
}})();
</script>
</body>"""

        def patched_do_GET(self):
            if self.path.startswith("/claim"):
                orig_wfile = self.wfile

                class _CaptureStream:
                    def __init__(self):
                        self.buf = bytearray()

                    def write(self, data):
                        self.buf.extend(data)

                cap = _CaptureStream()
                self.wfile = cap
                orig_do_GET(self)
                self.wfile = orig_wfile
                html_str = cap.buf.decode("utf-8", errors="ignore")
                if "</body>" in html_str:
                    html_str = html_str.replace("</body>", injected_script_and_select)
                self.wfile.write(html_str.encode("utf-8"))
            else:
                orig_do_GET(self)

        def patched_do_POST(self):
            if self.path == "/api/name":
                length = int(self.headers.get("Content-Length", 0))
                raw_bytes = self.rfile.read(length)
                try:
                    payload = json.loads(raw_bytes.decode("utf-8") or "{}")
                    fac = payload.get("faculty", "").strip()
                    tk = payload.get("token", "").strip()
                    fp = payload.get("fp", "").strip()
                    if fac in NMU_FACULTIES:
                        with lock:
                            if tk:
                                state["fp_or_token_fac"][tk] = fac
                            if fp:
                                state["fp_or_token_fac"][fp] = fac
                            _save_faculty_map()
                            state["dirty"] = True
                except Exception:
                    pass

                import io
                self.rfile = io.BytesIO(raw_bytes)
                self.headers["Content-Length"] = str(len(raw_bytes))
                orig_do_POST(self)
                with lock:
                    state["dirty"] = True
            else:
                orig_do_POST(self)

        handler_cls.do_GET = patched_do_GET
        handler_cls.do_POST = patched_do_POST

    # =========================================================================
    # 2. حساب ترتيب الكليات الثماني وتصدير ملفات الخلفية
    # =========================================================================
    def _compute_faculty_standings():
        users = _read_users_registry()
        stats = {fac: {"pts": 0, "scans": 0, "students": []} for fac in NMU_FACULTIES}

        with lock:
            if not users and state["user_faculties"]:
                # تصفير خريطة الكليات تلقائياً عند الضغط على CLR في الجدول
                state["user_faculties"].clear()
                state["fp_or_token_fac"].clear()
                _save_faculty_map()

            fmap = state["user_faculties"]
            dmap = state["fp_or_token_fac"]
            changed = False

            for uid, u in users.items():
                if uid not in fmap:
                    matched_fac = None
                    fp = u.get("fp", "")
                    if fp and fp in dmap:
                        matched_fac = dmap[fp]
                    if not matched_fac:
                        for tk in u.get("tokens", []):
                            if tk in dmap:
                                matched_fac = dmap[tk]
                                break
                    fmap[uid] = matched_fac if matched_fac in NMU_FACULTIES else "Computer Science"
                    changed = True

                fac = fmap[uid]
                pts = int(u.get("points", 0))
                scans = max(1, pts // 2) if pts > 0 else 0
                stats[fac]["pts"] += pts
                stats[fac]["scans"] += scans
                stats[fac]["students"].append({
                    "uid": uid,
                    "name": u.get("name", uid),
                    "points": pts,
                    "scans": scans,
                })

            if changed:
                _save_faculty_map()

        ranked = sorted(
            NMU_FACULTIES,
            key=lambda f: (stats[f]["pts"], stats[f]["scans"]),
            reverse=True
        )
        return ranked, stats

    def _export_background_csvs(ranked, stats):
        try:
            with open(faculties_csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["Rank", "Faculty", "Total_Points", "Participations", "Students_Count"])
                for idx, fac in enumerate(ranked, start=1):
                    w.writerow([idx, fac, stats[fac]["pts"], stats[fac]["scans"], len(stats[fac]["students"])])

            top_fac = ranked[0]
            if stats[top_fac]["pts"] > 0:
                top_students = sorted(stats[top_fac]["students"], key=lambda s: s["points"], reverse=True)
                with open(winner_csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["Rank", "Winning_Faculty", "Student_Name", "Points", "Participations"])
                    for idx, st in enumerate(top_students, start=1):
                        w.writerow([idx, top_fac, st["name"], st["points"], st["scans"]])
        except Exception:
            pass

    # =========================================================================
    # 3. زر FAC داخل الشريط الأحمر بجوار CLR + صفحة جدول الكليات الثماني
    # =========================================================================
    # إحداثيات الشريط الأحمر في qr_student_rewards.py:
    # lb_root عند (-0.62, -0.31) والشريط الأحمر عند y = +0.092 -> الإحداثي العالمي y = -0.218
    # زر CLR عند x = -0.505 -> نضع زر FAC على يساره مباشرة عند x = -0.568, y = -0.218
    btn_fac = Entity(
        parent=camera.ui,
        model="quad",
        collider="box",
        color=color.hex("#0369A1"),
        position=(-0.568, -0.218, -0.04),
        scale=(0.056, 0.026),
    )
    lbl_fac = Text(
        text="FAC",
        parent=camera.ui,
        origin=(0, 0),
        position=(-0.568, -0.218, -0.07),
        scale=0.55,
        color=color.white,
    )

    LB_W = 0.56
    LB_H = 0.28
    fac_page_root = Entity(parent=camera.ui, position=(-0.62, -0.31, -0.10), enabled=False)

    Entity(parent=fac_page_root, model="quad", color=color.hex("#881337"), position=(0, 0.092, 0.02), scale=(LB_W, 0.036))
    Text(
        text="NMU FACULTIES RANKING",
        parent=fac_page_root, position=(-0.265, 0.101, -0.05), scale=0.58, color=color.hex("#F5E6D3")
    )

    btn_back = Entity(parent=fac_page_root, model="quad", collider="box", color=color.hex("#15803D"), position=(0.215, 0.092, -0.03), scale=(0.098, 0.026))
    Text(text="STUDENTS", parent=fac_page_root, origin=(0, 0), position=(0.215, 0.092, -0.06), scale=0.52, color=color.white)

    lb_bg_tex = None
    if os.path.exists(nmu_bg_path):
        try:
            bg_img = Image.open(nmu_bg_path).convert("RGBA").resize((460, 240))
            lb_bg_tex = Texture(bg_img)
        except Exception:
            lb_bg_tex = None

    Entity(
        parent=fac_page_root, model="quad",
        texture=lb_bg_tex,
        color=color.rgba(1.0, 1.0, 1.0, 0.25) if lb_bg_tex else color.hex("#18181B"),
        position=(0, -0.044, 0.02), scale=(LB_W, LB_H - 0.036)
    )
    Entity(
        parent=fac_page_root, model="quad",
        color=color.rgba(0.07, 0.07, 0.09, 0.88),
        position=(0, -0.044, 0.01), scale=(LB_W, LB_H - 0.036)
    )

    Text(
        text="RANK | FACULTY            | PTS  | SCANS",
        parent=fac_page_root, position=(-0.265, 0.062, -0.05), scale=0.52, color=color.hex("#FACC15")
    )

    fac_rows = []
    for idx in range(8):
        rt = Text(
            text="",
            parent=fac_page_root,
            position=(-0.265, 0.034 - idx * 0.0245, -0.05),
            scale=0.49,
            color=color.white,
        )
        fac_rows.append(rt)

    def _toggle_fac_page():
        state["fac_page_open"] = not state["fac_page_open"]
        fac_page_root.enabled = state["fac_page_open"]
        btn_fac.enabled = not state["fac_page_open"]
        lbl_fac.enabled = not state["fac_page_open"]
        if state["fac_page_open"]:
            state["dirty"] = True

    btn_fac.on_click = _toggle_fac_page
    btn_back.on_click = _toggle_fac_page

    def _refresh_faculties():
        ranked, stats = _compute_faculty_standings()
        _export_background_csvs(ranked, stats)
        for idx, fname in enumerate(ranked):
            pts = stats[fname]["pts"]
            scn = stats[fname]["scans"]
            tag = " [1ST]" if (idx == 0 and pts > 0) else ""
            disp = f"{fname}{tag}"[:18]
            fac_rows[idx].text = f"#{idx + 1}   {disp:<18} | {pts:>3}  | {scn:>3}"
            fac_rows[idx].color = color.hex("#4ADE80") if (idx == 0 and pts > 0) else color.white

    class FacultyWatcher(Entity):
        def update(self):
            try:
                mtime = os.path.getmtime(registry_json_path) if os.path.exists(registry_json_path) else 0.0
            except Exception:
                mtime = 0.0

            if mtime != state["last_reg_mtime"] or state["dirty"]:
                state["last_reg_mtime"] = mtime
                state["dirty"] = False
                _refresh_faculties()

    FacultyWatcher()
    _refresh_faculties()
    print("[PLUGIN] Loaded: z_nmu_faculty_cup (Mobile Faculty Dropdown + Aligned FAC Button + 8-Faculty Ranking)")