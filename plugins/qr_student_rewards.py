import os
import re
import csv
import json
import time
import socket
import hashlib
import subprocess
import threading
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import qrcode
from PIL import Image
from ursina import Entity, Text, Texture, color, camera

BIN_REWARD_POINTS = {
    "Metal": 4,
    "Plastic": 3,
    "Organic": 2,
    "General": 2,
    "Paper": 1,
}

TIMEOUT_SECONDS = 20.0
CSV_HEADERS = [
    "Timestamp", "User_ID", "User_Name", "Client_IP",
    "Bin_Type", "Points_Earned", "Total_User_Points"
]


def _get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _sanitize_display_name(raw_name, fallback=""):
    cleaned = "".join(ch for ch in raw_name if 32 <= ord(ch) <= 126).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned if cleaned else fallback


def register(ctx):
    """إدارة صارمة للهوية الدائمة (Fingerprint + Token + Unique Name) مع لوحة متصدرين مدمجة."""
    app_ns = ctx["namespace"]
    base_dir = app_ns.get("BASE_DIR", os.getcwd())
    users_csv_path = os.path.join(base_dir, "student_rewards_leaderboard.csv")
    registry_json_path = os.path.join(base_dir, "users_registry.json")
    nmu_bg_path = os.path.join(base_dir, "nmu_bg.jpg")
    qr_card_bg_path = os.path.join(base_dir, "qr_card_bg.jpg")

    if not os.path.exists(users_csv_path):
        with open(users_csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(CSV_HEADERS)

    state = {
        "port": 8765,
        "public_url": f"http://{_get_local_ip()}:8765",
        "tunnel_mode": "LOCAL_WIFI",
        "active_tx": None,
        "claimed_tx_ids": set(),
        "users": {},         # uid -> {"name": str, "points": int, "ips": list, "tokens": list, "fp": str, "named": bool}
        "token_to_uid": {},  # token -> uid
        "fp_to_uid": {},     # hardware_fingerprint -> uid
        "name_to_uid": {},   # lower(name) -> uid (لمنع تكرار الأسماء نهائياً)
        "overlay_open": False,
        "expires_at": 0.0,
        "prev_ai_enabled": True,
        "lb_open": True,
        "lb_dirty": True,
    }
    lock = threading.Lock()

    def _save_registry():
        payload = {"users": state["users"]}
        try:
            with open(registry_json_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_registry():
        if not os.path.exists(registry_json_path):
            return
        try:
            with open(registry_json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for uid, u in data.get("users", {}).items():
                state["users"][uid] = u
                for tk in u.get("tokens", []):
                    state["token_to_uid"][tk] = uid
                fp = u.get("fp", "")
                if fp:
                    state["fp_to_uid"][fp] = uid
                if u.get("named") and u.get("name"):
                    state["name_to_uid"][u["name"].lower()] = uid
        except Exception:
            pass

    _load_registry()

    def _resolve_or_create_user(token, hw_fp, client_ip):
        # 1. المطابقة عبر Token الجلسة الحالي
        if token and token in state["token_to_uid"]:
            uid = state["token_to_uid"][token]
            if uid in state["users"]:
                u = state["users"][uid]
                if client_ip and client_ip not in u["ips"]:
                    u["ips"].append(client_ip)
                if hw_fp:
                    u["fp"] = hw_fp
                    state["fp_to_uid"][hw_fp] = uid
                return uid, False

        # 2. المطابقة عبر بصمة الجهاز الدائمة (تعمل حتى بعد إغلاق البرنامج وتغير رابط cloudflared أو تبديل 4G/Wi-Fi)
        if hw_fp and hw_fp in state["fp_to_uid"]:
            uid = state["fp_to_uid"][hw_fp]
            if uid in state["users"]:
                u = state["users"][uid]
                if token and token not in u["tokens"]:
                    u["tokens"].append(token)
                    state["token_to_uid"][token] = uid
                if client_ip and client_ip not in u["ips"]:
                    u["ips"].append(client_ip)
                return uid, False

        # 3. إنشاء مستخدم جديد فريد
        uid = f"USR-{int(time.time() * 1000)}-{len(state['users']) + 1}"
        state["users"][uid] = {
            "name": f"Judge #{len(state['users']) + 1}",
            "points": 0,
            "ips": [client_ip] if client_ip else [],
            "tokens": [token] if token else [],
            "fp": hw_fp or "",
            "named": False,
        }
        if token:
            state["token_to_uid"][token] = uid
        if hw_fp:
            state["fp_to_uid"][hw_fp] = uid
        return uid, True

    # --- سيرفر الويب ---
    class RewardHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _get_real_ip(self):
            cf_ip = self.headers.get("CF-Connecting-IP")
            if cf_ip:
                return cf_ip.strip()
            xff = self.headers.get("X-Forwarded-For")
            if xff:
                return xff.split(",")[0].strip()
            return self.client_address[0]

        def do_GET(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            tx_id = qs.get("tx", [""])[0]

            if parsed.path == "/claim":
                html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WasteVision 3D - NMU Rewards</title>
<style>
  body {{ font-family: 'Segoe UI', Tahoma, sans-serif; background: #181414; color: #f8fafc;
         display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; padding: 16px; }}
  .card {{ background: #261E1E; border: 2px solid #DC2626; border-radius: 18px; padding: 24px;
          max-width: 400px; width: 100%; text-align: center; box-shadow: 0 15px 35px rgba(0,0,0,0.5); }}
  h2 {{ color: #F5E6D3; margin-top: 0; }}
  .pts {{ font-size: 42px; font-weight: bold; color: #FACC15; margin: 10px 0; }}
  .meta {{ font-size: 13px; color: #CBD5E1; background: #141010; padding: 10px; border-radius: 10px; margin-top: 12px; text-align: right; line-height: 1.6; }}
  input {{ width: 88%; padding: 10px; border-radius: 8px; border: 1px solid #7F1D1D; background: #141010; color: #fff; margin-top: 10px; font-size: 15px; text-align: center; }}
  button {{ background: #DC2626; color: #fff; border: none; padding: 10px 20px; border-radius: 8px; font-weight: bold; margin-top: 8px; cursor: pointer; font-size: 14px; }}
  .err {{ color: #FCA5A5; font-size: 13px; margin-top: 8px; font-weight: bold; }}
  .link-btn {{ background: transparent; border: 1px solid #475569; color: #94A3B8; font-size: 12px; padding: 6px 12px; margin-top: 10px; }}
</style>
</head>
<body>
<div class="card">
  <h2>♻️ WasteVision 3D — NMU</h2>
  <div id="status">جاري التحقق من هوية الجهاز...</div>
  <div class="pts" id="pts_box"></div>
  <div id="name_box" style="display:none;">
    <input type="text" id="uname" placeholder="Enter unique English name (e.g. Yousef)">
    <button onclick="saveName()">Save Unique Name</button>
    <div class="err" id="err_box"></div>
  </div>
  <div class="meta" id="meta_box"></div>
</div>
<script>
  function getHardwareFingerprint() {{
    try {{
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl") || canvas.getContext("experimental-webgl");
      let renderer = "no-webgl";
      if (gl) {{
        const dbg = gl.getExtension("WEBGL_debug_renderer_info");
        renderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
      }}
      const raw = [
        navigator.platform || "",
        screen.width + "x" + screen.height + "x" + screen.colorDepth,
        window.devicePixelRatio || 1,
        navigator.hardwareConcurrency || 0,
        Intl.DateTimeFormat().resolvedOptions().timeZone || "",
        renderer
      ].join("|");
      let h = 2166136261;
      for (let i = 0; i < raw.length; i++) {{
        h ^= raw.charCodeAt(i);
        h = Math.imul(h, 16777619);
      }}
      return "HW-" + (h >>> 0).toString(16).toUpperCase();
    }} catch (e) {{
      return "HW-FALLBACK";
    }}
  }}

  let token = localStorage.getItem("wv_device_token");
  if (!token) {{
    token = "DEV-" + Math.random().toString(36).substring(2, 8).toUpperCase() + "-" + Date.now().toString().slice(-4);
    localStorage.setItem("wv_device_token", token);
  }}
  const hwFp = getHardwareFingerprint();
  const txId = "{tx_id}";
  let currentEarned = 0;

  fetch("/api/claim", {{
    method: "POST",
    headers: {{ "Content-Type": "application/json" }},
    body: JSON.stringify({{ tx: txId, token: token, fp: hwFp }})
  }})
  .then(r => r.json())
  .then(data => {{
    if (data.ok) {{
      currentEarned = data.earned;
      document.getElementById("status").innerHTML = "Welcome <b>" + data.name + "</b>! Sorted: <b>" + data.bin + "</b>";
      document.getElementById("pts_box").innerText = "+" + data.earned + " Points";
      document.getElementById("meta_box").innerHTML =
        "🏆 Total Balance: <b>" + data.total + " pts</b><br>" +
        "📱 Hardware ID: <code>" + data.fp + "</code><br>" +
        "🌐 Current IP: <code>" + data.ip + "</code>";
      if (!data.named) {{
        document.getElementById("name_box").style.display = "block";
      }}
    }} else {{
      document.getElementById("status").innerText = data.msg || "Code expired or already claimed.";
    }}
  }});

  function saveName() {{
    const n = document.getElementById("uname").value.trim();
    const errBox = document.getElementById("err_box");
    errBox.innerText = "";
    if (!n) {{
      errBox.innerText = "Please enter a valid English name.";
      return;
    }}
    fetch("/api/name", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ token: token, fp: hwFp, name: n }})
    }})
    .then(r => r.json())
    .then(res => {{
      if (res.ok) {{
        document.getElementById("name_box").style.display = "none";
        document.getElementById("status").innerHTML = "Registered Name: <b>" + res.name + "</b> ✅";
        document.getElementById("meta_box").innerHTML =
          "🏆 Total Balance: <b>" + res.total + " pts</b><br>" +
          "📱 Hardware ID: <code>" + hwFp + "</code><br>" +
          "🌐 Current IP: <code>" + res.ip + "</code>";
      }} else {{
        errBox.innerText = res.msg || "Name already taken! Choose another name.";
      }}
    }});
  }}
</script>
</body>
</html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html.encode("utf-8"))
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            client_ip = self._get_real_ip()

            if self.path == "/api/claim":
                tx_id = body.get("tx", "")
                token = body.get("token", "").strip()
                hw_fp = body.get("fp", "").strip()

                with lock:
                    tx = state["active_tx"]
                    if not tx or tx["id"] != tx_id or tx_id in state["claimed_tx_ids"]:
                        resp = {"ok": False, "msg": "Code expired or already scanned."}
                    else:
                        state["claimed_tx_ids"].add(tx_id)
                        state["active_tx"] = None
                        uid, is_new = _resolve_or_create_user(token, hw_fp, client_ip)
                        u = state["users"][uid]
                        u["points"] += tx["points"]
                        state["lb_dirty"] = True
                        _save_registry()

                        with open(users_csv_path, mode="a", newline="", encoding="utf-8-sig") as f:
                            csv.writer(f).writerow([
                                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                uid, u["name"], client_ip,
                                tx["bin"], tx["points"], u["points"]
                            ])

                        resp = {
                            "ok": True,
                            "name": u["name"],
                            "bin": tx["bin"],
                            "earned": tx["points"],
                            "total": u["points"],
                            "fp": u.get("fp") or uid,
                            "ip": client_ip,
                            "named": u.get("named", False),
                        }

                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(resp, ensure_ascii=False).encode("utf-8"))

            elif self.path == "/api/name":
                token = body.get("token", "").strip()
                hw_fp = body.get("fp", "").strip()
                raw_name = body.get("name", "").strip()[:20]
                clean_name = _sanitize_display_name(raw_name, "")

                with lock:
                    if not clean_name or len(clean_name) < 2:
                        resp = {"ok": False, "msg": "Use English letters (at least 2 chars)."}
                    else:
                        uid = state["token_to_uid"].get(token) or state["fp_to_uid"].get(hw_fp)
                        if not uid or uid not in state["users"]:
                            resp = {"ok": False, "msg": "Session not found. Scan QR again."}
                        else:
                            norm = clean_name.lower()
                            owner_uid = state["name_to_uid"].get(norm)
                            # منع تكرار الاسم نهائياً إذا كان محجوزاً لأي مستخدم آخر
                            if owner_uid is not None and owner_uid != uid:
                                resp = {
                                    "ok": False,
                                    "msg": f"Name '{clean_name}' is already taken! Please choose a unique name."
                                }
                            else:
                                # إزالة الاسم القديم من الفهرس إن وجد
                                old_norm = state["users"][uid]["name"].lower()
                                if state["name_to_uid"].get(old_norm) == uid:
                                    state["name_to_uid"].pop(old_norm, None)

                                state["users"][uid]["name"] = clean_name
                                state["users"][uid]["named"] = True
                                state["name_to_uid"][norm] = uid
                                state["lb_dirty"] = True
                                _save_registry()

                                with open(users_csv_path, mode="a", newline="", encoding="utf-8-sig") as f:
                                    csv.writer(f).writerow([
                                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        uid, clean_name, client_ip,
                                        "NAME_REGISTERED", 0, state["users"][uid]["points"]
                                    ])

                                resp = {
                                    "ok": True,
                                    "name": clean_name,
                                    "total": state["users"][uid]["points"],
                                    "ip": client_ip,
                                }

                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(resp, ensure_ascii=False).encode("utf-8"))

    server = ThreadingHTTPServer(("0.0.0.0", state["port"]), RewardHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def start_cloudflare_tunnel():
        cf_exe = os.path.join(base_dir, "cloudflared.exe")
        cmd_bin = cf_exe if os.path.exists(cf_exe) else "cloudflared"
        try:
            proc = subprocess.Popen(
                [cmd_bin, "tunnel", "--url", f"http://127.0.0.1:{state['port']}", "--no-autoupdate"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            for line in proc.stdout:
                m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
                if m:
                    with lock:
                        state["public_url"] = m.group(0)
                        state["tunnel_mode"] = "4G/PUBLIC TUNNEL"
                    print(f"[PLUGIN:QR] Public 4G/Internet URL Active: {state['public_url']}")
                    break
        except Exception:
            print(f"[PLUGIN:QR] Using Local Wi-Fi URL: {state['public_url']}")

    threading.Thread(target=start_cloudflare_tunnel, daemon=True).start()

    # =========================================================================
    # لوحة المتصدرين في الركن السفلي الأيسر
    # =========================================================================
    lb_root = Entity(parent=camera.ui, position=(-0.62, -0.34, 0.0))

    LB_W = 0.56
    LB_H = 0.24

    Entity(parent=lb_root, model="quad", color=color.hex("#881337"), position=(0, 0.102, 0.02), scale=(LB_W, 0.036))
    Text(
        text="NMU QR LEADERBOARD",
        parent=lb_root, position=(-0.265, 0.111, -0.05), scale=0.62, color=color.hex("#F5E6D3")
    )

    btn_clear = Entity(parent=lb_root, model="quad", collider="box", color=color.hex("#B45309"), position=(0.115, 0.102, -0.03), scale=(0.058, 0.026))
    Text(text="CLR", parent=lb_root, origin=(0, 0), position=(0.115, 0.102, -0.06), scale=0.55, color=color.white)

    btn_del = Entity(parent=lb_root, model="quad", collider="box", color=color.hex("#991B1B"), position=(0.180, 0.102, -0.03), scale=(0.054, 0.026))
    Text(text="DEL", parent=lb_root, origin=(0, 0), position=(0.180, 0.102, -0.06), scale=0.55, color=color.white)

    btn_toggle = Entity(parent=lb_root, model="quad", collider="box", color=color.hex("#1E293B"), position=(0.242, 0.102, -0.03), scale=(0.050, 0.026))
    lbl_toggle = Text(text="[-]", parent=lb_root, origin=(0, 0), position=(0.242, 0.102, -0.06), scale=0.60, color=color.white)

    lb_bg_tex = None
    if os.path.exists(nmu_bg_path):
        try:
            bg_img = Image.open(nmu_bg_path).convert("RGBA").resize((460, 220))
            lb_bg_tex = Texture(bg_img)
        except Exception:
            lb_bg_tex = None

    lb_body = Entity(parent=lb_root, position=(0, -0.018, 0.05))
    Entity(
        parent=lb_body, model="quad",
        texture=lb_bg_tex,
        color=color.rgba(1.0, 1.0, 1.0, 0.25) if lb_bg_tex else color.hex("#18181B"),
        position=(0, 0, 0.02), scale=(LB_W, LB_H - 0.036)
    )
    Entity(
        parent=lb_body, model="quad",
        color=color.rgba(0.07, 0.07, 0.09, 0.86),
        position=(0, 0, 0.01), scale=(LB_W, LB_H - 0.036)
    )

    Text(
        text="RANK | NAME          | PTS  | IP",
        parent=lb_body, position=(-0.265, 0.082, -0.05), scale=0.52, color=color.hex("#FACC15")
    )

    lb_rows_texts = []
    for idx in range(4):
        rt = Text(
            text="",
            parent=lb_body,
            position=(-0.265, 0.045 - idx * 0.036, -0.05),
            scale=0.54,
            color=color.white
        )
        lb_rows_texts.append(rt)

    def clear_all_leaderboard():
        with lock:
            state["users"].clear()
            state["token_to_uid"].clear()
            state["fp_to_uid"].clear()
            state["name_to_uid"].clear()
            state["lb_dirty"] = True
            _save_registry()
        with open(users_csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(CSV_HEADERS)
        app_ns["status_banner"].text = "Leaderboard & Registry cleared (0 users)."

    def delete_last_user():
        with lock:
            if not state["users"]:
                return
            last_uid = list(state["users"].keys())[-1]
            removed = state["users"].pop(last_uid)
            for tk in removed.get("tokens", []):
                state["token_to_uid"].pop(tk, None)
            if removed.get("fp"):
                state["fp_to_uid"].pop(removed["fp"], None)
            if removed.get("name"):
                state["name_to_uid"].pop(removed["name"].lower(), None)
            state["lb_dirty"] = True
            _save_registry()
        app_ns["status_banner"].text = f"Removed: {removed['name']}"

    def toggle_leaderboard():
        state["lb_open"] = not state["lb_open"]
        lbl_toggle.text = "[-]" if state["lb_open"] else "[+]"
        lb_body.enabled = state["lb_open"]

    btn_clear.on_click = clear_all_leaderboard
    btn_del.on_click = delete_last_user
    btn_toggle.on_click = toggle_leaderboard

    def refresh_leaderboard_ui():
        with lock:
            if not state["lb_dirty"]:
                return
            state["lb_dirty"] = False
            sorted_users = sorted(
                state["users"].items(),
                key=lambda kv: kv[1]["points"],
                reverse=True
            )

        if not sorted_users:
            lb_rows_texts[0].text = "Waiting for first QR scan..."
            lb_rows_texts[0].color = color.hex("#CBD5E1")
            for idx in range(1, 4):
                lb_rows_texts[idx].text = ""
            return

        for idx in range(4):
            if idx < len(sorted_users):
                uid, info = sorted_users[idx]
                uname = _sanitize_display_name(info["name"], f"Judge #{idx + 1}")[:12]
                pts = info["points"]
                ips = info.get("ips", [])
                last_ip = ips[-1] if ips else "-"
                short_ip = last_ip[-14:]
                lb_rows_texts[idx].text = f"#{idx + 1}   {uname:<12} | {pts:>2}pt | {short_ip}"
                lb_rows_texts[idx].color = color.hex("#4ADE80") if idx == 0 else color.white
            else:
                lb_rows_texts[idx].text = ""

    # تحميل صورة جامعة المنصورة الجديدة لخلفية بطاقة الـ QR
    qr_bg_tex = None
    for ext_name in ("qr_card_bg.jpg", "qr_card_bg.jpeg", "qr_card_bg.png", "qr_card_bg.webp", "qr_card_bg.jpg.jpg", "qr_card_bg.png.png"):
        cand_path = os.path.join(base_dir, ext_name)
        if os.path.exists(cand_path):
            try:
                q_img = Image.open(cand_path).convert("RGBA").resize((520, 820))
                qr_bg_tex = Texture(q_img)
                print(f"[PLUGIN:QR] Background loaded successfully from: {cand_path}")
                break
            except Exception as e:
                print(f"[PLUGIN:QR] Failed to load {cand_path}: {e}")
    if qr_bg_tex is None:
        print(f"[PLUGIN:QR] WARNING: No qr_card_bg image found in {base_dir}")

    # --- نافذة الـ QR المنبثقة بخلفية جامعة المنصورة الجديدة ---
    qr_backdrop = Entity(parent=camera.ui, model="quad", color=color.rgba(0.05, 0.08, 0.12, 0.90), position=(0, 0, -0.30), scale=(2.2, 1.2), enabled=False)
    qr_card = Entity(
        parent=camera.ui, model="quad",
        texture=qr_bg_tex,
        color=color.white if qr_bg_tex else color.hex("#1E293B"),
        position=(0, 0.0, -0.32), scale=(0.48, 0.78), enabled=False
    )
    # طبقة تظليل خفيفة فوق الصورة لوضوح النصوص وكود الـ QR دون إخفاء تفاصيل المبنى والسماء
    qr_card_tint = Entity(
        parent=camera.ui, model="quad",
        color=color.rgba(0.06, 0.08, 0.12, 0.62) if qr_bg_tex else color.rgba(0, 0, 0, 0),
        position=(0, 0.0, -0.325), scale=(0.48, 0.78), enabled=False
    )
    qr_top_bar = Entity(parent=camera.ui, model="quad", color=color.hex("#991B1B"), position=(0, 0.365, -0.33), scale=(0.48, 0.050), enabled=False)

    qr_title = Text(text="SCAN QR TO CLAIM POINTS", parent=camera.ui, origin=(0, 0), position=(0, 0.365, -0.35), scale=0.82, color=color.hex("#F5E6D3"), enabled=False)
    qr_img_box = Entity(parent=camera.ui, model="quad", position=(0, 0.12, -0.34), scale=(0.34, 0.34), enabled=False)
    qr_info_text = Text(text="", parent=camera.ui, origin=(0, 0), position=(0, -0.095, -0.35), scale=0.76, color=color.white, enabled=False)
    qr_timer_text = Text(text="", parent=camera.ui, origin=(0, 0), position=(0, -0.155, -0.35), scale=0.78, color=color.hex("#FACC15"), enabled=False)
    qr_mode_text = Text(text="", parent=camera.ui, origin=(0, 0), position=(0, -0.210, -0.35), scale=0.60, color=color.hex("#38BDF8"), enabled=False)

    skip_btn = Entity(parent=camera.ui, model="quad", collider="box", color=color.hex("#991B1B"), position=(0, -0.285, -0.34), scale=(0.28, 0.048), enabled=False)
    skip_lbl = Text(text="SKIP / RESUME CAM", parent=camera.ui, origin=(0, 0), position=(0, -0.285, -0.36), scale=0.64, color=color.white, enabled=False)

    qr_ui_elements = [
        qr_backdrop, qr_card, qr_card_tint, qr_top_bar, qr_title,
        qr_img_box, qr_info_text, qr_timer_text, qr_mode_text, skip_btn, skip_lbl
    ]

    def close_qr_popup(reason="Resumed"):
        with lock:
            state["active_tx"] = None
            state["overlay_open"] = False
        for el in qr_ui_elements:
            el.enabled = False
        app_ns["ai_enabled"] = state["prev_ai_enabled"]
        app_ns["status_banner"].text = f"QR {reason} -> Camera Active for Next Item!"

    skip_btn.on_click = (lambda: close_qr_popup("Skipped"))

    def show_qr_popup(bin_name):
        pts = BIN_REWARD_POINTS.get(bin_name, 2)
        tx_id = f"TX-{int(time.time() * 1000)}"
        with lock:
            base_url = state["public_url"]
            mode_lbl = state["tunnel_mode"]
            state["active_tx"] = {"id": tx_id, "bin": bin_name, "points": pts}
            state["overlay_open"] = True
            state["expires_at"] = time.time() + TIMEOUT_SECONDS
            state["prev_ai_enabled"] = app_ns.get("ai_enabled", True)

        app_ns["ai_enabled"] = False

        claim_url = f"{base_url}/claim?tx={tx_id}"
        qr = qrcode.QRCode(version=1, box_size=8, border=2)
        qr.add_data(claim_url)
        qr.make(fit=True)
        pil_qr = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGBA")

        old_tex = qr_img_box.texture
        qr_img_box.texture = Texture(pil_qr)
        if old_tex is not None and hasattr(old_tex, "_texture") and old_tex._texture is not None:
            old_tex._texture.releaseAll()

        qr_info_text.text = f"Bin: {bin_name.upper()}   |   Reward: +{pts} Points"
        qr_timer_text.text = f"Auto-closing in {int(TIMEOUT_SECONDS)}s..."
        qr_mode_text.text = f"Mode: {mode_lbl}"
        for el in qr_ui_elements:
            el.enabled = True

    orig_trigger = app_ns["trigger_sort_animation"]

    def trigger_with_qr(bin_name, detected_label="Manual", conf_pct=100.0):
        was_busy = app_ns.get("is_busy", False)
        is_full = app_ns["fill_levels"].get(bin_name, 0.0) >= 100.0
        orig_trigger(bin_name, detected_label, conf_pct)
        if not was_busy and not is_full and bin_name in app_ns["bin_objects"]:
            show_qr_popup(bin_name)

    app_ns["trigger_sort_animation"] = trigger_with_qr

    class QRTimerWatcher(Entity):
        def update(self):
            refresh_leaderboard_ui()
            if state["overlay_open"]:
                with lock:
                    claimed = state["active_tx"] is None
                if claimed:
                    close_qr_popup("Scanned & Claimed!")
                    if "play_sound_async" in app_ns:
                        app_ns["play_sound_async"]("combo_bonus")
                    return

                rem = state["expires_at"] - time.time()
                if rem <= 0:
                    close_qr_popup("Timeout (20s)")
                else:
                    qr_timer_text.text = f"Scan with phone camera ({rem:.1f}s left)..."

    QRTimerWatcher()
    refresh_leaderboard_ui()
    print("[PLUGIN] Loaded: qr_student_rewards (Strict Unique Names + Cross-Restart/Network HW Fingerprint)")