from __future__ import annotations

from fastapi import FastAPI, File, UploadFile, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import numpy as np
import cv2
from PIL import Image
import io
from pathlib import Path
import base64

from .inference import detector
from .utils import ensure_run_dir, new_request_id, now_iso
from .db import init_db, add_request, list_requests
from .reports import make_pdf_report, make_xlsx_report

app = FastAPI(title="Weapon detector (YOLOv8)")

BASE_DIR = Path(__file__).resolve().parents[1]
TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.mount("/runs", StaticFiles(directory=str(BASE_DIR / "runs")), name="runs")

@app.on_event("startup")
def _startup():
    init_db()

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return TEMPLATES.TemplateResponse("index.html", {"request": request, "model_path": detector.model_path})

@app.get("/history", response_class=HTMLResponse)
def history_page(request: Request):
    rows = list_requests(limit=100)
    return TEMPLATES.TemplateResponse("history.html", {"request": request, "rows": rows})

def _read_image_from_upload(file: UploadFile) -> np.ndarray:
    data = file.file.read()
    img = Image.open(io.BytesIO(data)).convert("RGB")
    rgb = np.array(img)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return bgr

def _save_image(path: Path, bgr_img: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), bgr_img)

@app.post("/api/detect/image")
def detect_image_api(
    file: UploadFile = File(...),
    conf: float = Form(0.25),
    iou: float = Form(0.45),
    multiscale: bool = Form(True),
):
    request_id = new_request_id()
    run_dir = ensure_run_dir(request_id)

    bgr = _read_image_from_upload(file)

    if multiscale:
        dets, latency_ms = detector.detect_image_multiscale(
            bgr, conf=conf, iou=iou, imgsz_list=[640, 960], merge_nms_iou=0.5
        )
    else:
        dets, latency_ms = detector.detect_general(bgr, conf=conf, iou=iou, imgsz=640)

    vis = detector.draw_detections(bgr, dets)
    out_path = run_dir / "result.jpg"
    _save_image(out_path, vis)

    add_request(
        request_id=request_id,
        timestamp=now_iso(),
        input_type="image",
        filename=file.filename or "upload",
        model=detector.model_path,
        conf=conf,
        iou=iou,
        latency_ms=latency_ms,
        frames_processed=0,
        detections=dets,
        saved_result_path=f"/runs/{request_id}/result.jpg",
    )

    return {
        "request_id": request_id,
        "detections": dets,
        "latency_ms": latency_ms,
        "result_url": f"/runs/{request_id}/result.jpg",
        "multiscale": multiscale,
    }

@app.post("/api/detect/frame_json")
def detect_frame_json_api(
    image_base64: str = Form(...),
    mode: str = Form("sensitive"),  # "sensitive" | "strict"
):
    if "," in image_base64:
        image_base64 = image_base64.split(",", 1)[1]

    raw = base64.b64decode(image_base64)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    rgb = np.array(img)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    dets, latency_ms = detector.detect_live(bgr, mode=mode, iou=0.45, imgsz=960)

    return {
        "w": int(img.width),
        "h": int(img.height),
        "latency_ms": latency_ms,
        "detections": dets,
        "mode": mode,
    }

@app.post("/api/detect/video")
def detect_video_api(
    file: UploadFile = File(...),
    conf: float = Form(0.25),
    iou: float = Form(0.45),
    max_frames: int = Form(300),
    frame_step: int = Form(2),
    save_hit_frames: int = Form(30),
):
    request_id = new_request_id()
    run_dir = ensure_run_dir(request_id)

    input_path = run_dir / "input_video"
    suffix = Path(file.filename or "").suffix or ".mp4"
    input_path = input_path.with_suffix(suffix)

    content = file.file.read()
    input_path.write_bytes(content)

    cap = cv2.VideoCapture(str(input_path))
    if not cap.isOpened():
        return JSONResponse({"error": "Cannot open video"}, status_code=400)

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 480)

    out_path = run_dir / "annotated.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, fps, (width, height))

    frames_dir = run_dir / "hit_frames"
    frames_dir.mkdir(exist_ok=True)

    all_dets = []
    frames = 0
    processed = 0
    latency_sum = 0.0

    hit_frame_meta = []

    while processed < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        frames += 1
        if frames % frame_step != 0:
            continue

        dets, latency_ms = detector.detect_general(frame, conf=conf, iou=iou, imgsz=640)
        latency_sum += latency_ms
        processed += 1

        all_dets.extend(dets)

        vis = detector.draw_detections(frame, dets)
        if writer.isOpened():
            writer.write(vis)

        if dets and len(hit_frame_meta) < int(save_hit_frames):
            fname = f"frame_{frames:06d}.jpg"
            fpath = frames_dir / fname
            cv2.imwrite(str(fpath), vis)

            url = f"/runs/{request_id}/hit_frames/{fname}"
            hit_frame_meta.append({
                "frame_index": frames,
                "timestamp_s": float(frames / fps),
                "url": url,
                "detections": dets[:10],
            })

    cap.release()
    if writer.isOpened():
        writer.release()

    avg_latency = (latency_sum / processed) if processed else 0.0

    result_url = f"/runs/{request_id}/annotated.mp4" if out_path.exists() else ""
    add_request(
        request_id=request_id,
        timestamp=now_iso(),
        input_type="video",
        filename=file.filename or "video",
        model=detector.model_path,
        conf=conf,
        iou=iou,
        latency_ms=avg_latency,
        frames_processed=processed,
        detections=all_dets[:5000],
        saved_result_path=result_url,
    )

    by_class = {}
    for d in all_dets:
        by_class[d["class_name"]] = by_class.get(d["class_name"], 0) + 1

    return {
        "request_id": request_id,
        "frames_processed": processed,
        "avg_latency_ms": avg_latency,
        "detections_total": len(all_dets),
        "detections_by_class": by_class,
        "result_url": result_url,
        "hit_frames": hit_frame_meta,
    }

@app.get("/api/history")
def history_api(limit: int = 50):
    return {"rows": list_requests(limit=limit)}

@app.get("/report/pdf")
def report_pdf():
    rows = list_requests(limit=500)
    data = make_pdf_report(rows)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="report.pdf"'},
    )

@app.get("/report/xlsx")
def report_xlsx():
    rows = list_requests(limit=2000)
    data = make_xlsx_report(rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="report.xlsx"'},
    )
