"""
Gerçek Zamanlı Filtre Web Uygulaması — Flask Backend
=====================================================
Çalıştırmak için:
    pip install flask opencv-python numpy psutil
    python app.py

Tarayıcıda aç:
    http://localhost:5000
"""

import cv2
import multiprocessing as mp
import threading
import time
import queue
import numpy as np
import psutil
from collections import deque
from flask import Flask, Response, jsonify, render_template

app = Flask(__name__)

# ─────────────────────────────────────────────
# PAYLAŞILAN DURUM
# ─────────────────────────────────────────────
state = {
    "running":    False,
    "mod":        "seri",       # "seri" | "paralel"
    "frame":      None,         # Son işlenmiş kare (bytes, JPEG)
    "metrics":    {},
    "lock":       threading.Lock(),
}

# Metrik takip için basit deque yapısı
_fps_times:  deque = deque(maxlen=30)
_sure_hist:  deque = deque(maxlen=30)
_cpu_hist:   deque = deque(maxlen=30)

# Paralel mod process referansları
_par_procs = []
_stop_event = mp.Event()


# ─────────────────────────────────────────────
# FİLTRE
# ─────────────────────────────────────────────
def agir_filtre(frame: np.ndarray) -> np.ndarray:
    """bilateral (d=9) → medianBlur(7)  — renkli BGR çıktı"""
    f = cv2.bilateralFilter(frame, d=9, sigmaColor=75, sigmaSpace=75)
    f = cv2.medianBlur(f, 7)
    return f


# ─────────────────────────────────────────────
# METRİK HESAPLAMA
# ─────────────────────────────────────────────
def _fps_hesapla() -> float:
    t = list(_fps_times)
    if len(t) < 2:
        return 0.0
    dt = t[-1] - t[0]
    return (len(t) - 1) / dt if dt > 0 else 0.0


def _ort(d: deque) -> float:
    return sum(d) / len(d) if d else 0.0


def metrik_guncelle(sure_ms: float, cpu_pct: float) -> None:
    _fps_times.append(time.perf_counter())
    _sure_hist.append(sure_ms)
    _cpu_hist.append(cpu_pct)


def metrik_oku(isci_sayisi: int = 0,
               seri_fps: float = 0.0, seri_ms: float = 0.0) -> dict:
    fps     = _fps_hesapla()
    ort_ms  = _ort(_sure_hist)
    cpu_pct = _ort(_cpu_hist)
    out = {
        "fps":     round(fps, 1),
        "sure_ms": round(ort_ms, 1),
        "cpu_pct": round(cpu_pct, 1),
    }
    if isci_sayisi > 0:
        out["isci_sayisi"] = isci_sayisi
        out["toplam_cekirdek"] = mp.cpu_count()
        if seri_fps > 0 and ort_ms > 0:
            out["speedup_fps"]  = round(fps / seri_fps, 2)
            out["speedup_sure"] = round(seri_ms / ort_ms, 2)
            out["seri_fps"]     = round(seri_fps, 1)
            out["seri_ms"]      = round(seri_ms, 1)
    return out


# ─────────────────────────────────────────────
# SERİ İŞLEME THREAD'İ
# ─────────────────────────────────────────────
def seri_thread_fn():
    global _fps_times, _sure_hist, _cpu_hist
    _fps_times.clear(); _sure_hist.clear(); _cpu_hist.clear()

    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    while state["running"] and state["mod"] == "seri":
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.01)
            continue

        t0     = time.perf_counter()
        result = agir_filtre(frame)
        sure   = (time.perf_counter() - t0) * 1000.0

        cpu = psutil.cpu_percent(interval=None)
        metrik_guncelle(sure, cpu)

        ok, buf = cv2.imencode(".jpg", result, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with state["lock"]:
                state["frame"]   = buf.tobytes()
                state["metrics"] = metrik_oku()

    cap.release()


# ─────────────────────────────────────────────
# PARALEL İŞÇİ (subprocess)
# ─────────────────────────────────────────────
def _kamera_proc(giris_q: mp.Queue, stop_ev: mp.Event) -> None:
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    fid = 0
    while not stop_ev.is_set():
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.01); continue
        if giris_q.qsize() < 8:
            giris_q.put((fid, frame)); fid += 1
        else:
            time.sleep(0.005)
    cap.release()


def _filtre_proc(giris_q: mp.Queue, cikis_q: mp.Queue, stop_ev: mp.Event) -> None:
    while not stop_ev.is_set():
        try:
            fid, frame = giris_q.get(timeout=0.1)
            t0     = time.perf_counter()
            result = agir_filtre(frame)
            sure   = (time.perf_counter() - t0) * 1000.0
            cikis_q.put((fid, result, sure))
        except Exception:
            continue


def paralel_thread_fn(seri_fps: float, seri_ms: float):
    global _fps_times, _sure_hist, _cpu_hist, _par_procs, _stop_event
    _fps_times.clear(); _sure_hist.clear(); _cpu_hist.clear()

    _stop_event = mp.Event()
    isci_sayisi = max(2, mp.cpu_count() - 2)

    giris_q = mp.Queue()
    cikis_q = mp.Queue()

    p_cam = mp.Process(target=_kamera_proc,
                       args=(giris_q, _stop_event), daemon=True)
    p_cam.start()

    workers = [
        mp.Process(target=_filtre_proc,
                   args=(giris_q, cikis_q, _stop_event), daemon=True)
        for _ in range(isci_sayisi)
    ]
    for p in workers: p.start()
    _par_procs = [p_cam] + workers

    beklenen_id = 0
    buf: dict   = {}

    while state["running"] and state["mod"] == "paralel":
        try:
            fid, result, sure = cikis_q.get(timeout=0.05)
            buf[fid] = (result, sure)
        except queue.Empty:
            pass

        while beklenen_id in buf:
            kare, sure = buf.pop(beklenen_id)
            beklenen_id += 1

            cpu = psutil.cpu_percent(interval=None)
            metrik_guncelle(sure, cpu)

            ok, enc = cv2.imencode(".jpg", kare, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                with state["lock"]:
                    state["frame"]   = enc.tobytes()
                    state["metrics"] = metrik_oku(
                        isci_sayisi=isci_sayisi,
                        seri_fps=seri_fps, seri_ms=seri_ms,
                    )

    _stop_event.set()
    for p in _par_procs:
        p.terminate()
    _par_procs.clear()


# ─────────────────────────────────────────────
# FLASK ROTALAR
# ─────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html", cpu_count=mp.cpu_count())


@app.route("/start/<mod>")
def start(mod):
    """mod: 'seri' veya 'paralel'"""
    stop_all()
    time.sleep(0.3)

    if mod not in ("seri", "paralel"):
        return jsonify({"error": "geçersiz mod"}), 400

    state["running"] = True
    state["mod"]     = mod
    state["frame"]   = None

    if mod == "seri":
        t = threading.Thread(target=seri_thread_fn, daemon=True)
        t.start()
    else:
        # Paralel için seri metriği referans al (son ölçüm)
        seri_ref = state.get("seri_ref", {"fps": 0.0, "islem_ms": 0.0})
        t = threading.Thread(
            target=paralel_thread_fn,
            args=(seri_ref.get("fps", 0.0), seri_ref.get("islem_ms", 0.0)),
            daemon=True,
        )
        t.start()

    return jsonify({"status": "ok", "mod": mod})


@app.route("/stop")
def stop_route():
    stop_all()
    return jsonify({"status": "stopped"})


@app.route("/save_seri_ref")
def save_seri_ref():
    """Seri mod kapanmadan önce son metriği sakla (paralel speedup referansı için)."""
    m = state.get("metrics", {})
    state["seri_ref"] = {
        "fps":      m.get("fps", 0.0),
        "islem_ms": m.get("sure_ms", 0.0),
    }
    return jsonify(state["seri_ref"])


def stop_all():
    state["running"] = False
    _stop_event.set()
    for p in _par_procs:
        try: p.terminate()
        except: pass
    _par_procs.clear()


@app.route("/metrics")
def metrics():
    return jsonify(state.get("metrics", {}))


@app.route("/video_feed")
def video_feed():
    def gen():
        while True:
            with state["lock"]:
                frame = state.get("frame")
            if frame:
                yield (b"--frame\r\n"
                       b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")
            else:
                time.sleep(0.03)
    return Response(gen(),
                    mimetype="multipart/x-mixed-replace; boundary=frame")


# ─────────────────────────────────────────────
# GİRİŞ NOKTASI
# ─────────────────────────────────────────────
if __name__ == "__main__":
    psutil.cpu_percent(interval=None)   # ısındır
    print("=" * 52)
    print("  Filtre Web Uygulaması başlatılıyor...")
    print(f"  Sistem: {mp.cpu_count()} mantıksal çekirdek")
    print("  Tarayıcıda aç: http://localhost:5000")
    print("=" * 52)
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)