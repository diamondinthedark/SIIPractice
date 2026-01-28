from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import time
import numpy as np
import cv2

from ultralytics import YOLO
from .utils import get_model_path

def normalize_weapon_class(name: str) -> Optional[str]:
    n = str(name).lower()
    if "knife" in n:
        return "knife"
    if "gun" in n or "pistol" in n or "handgun" in n or "revolver" in n:
        return "gun"
    return None  


def _iou_xyxy(a: np.ndarray, b: np.ndarray) -> float:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    inter_w = max(0.0, x2 - x1)
    inter_h = max(0.0, y2 - y1)
    inter = inter_w * inter_h
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter + 1e-9
    return inter / union


def _nms(dets: List[Dict], iou_thr: float = 0.5) -> List[Dict]:
    
    if not dets:
        return dets

    out: List[Dict] = []

    by_cls: Dict[str, List[Dict]] = {}
    for d in dets:
        by_cls.setdefault(d["class_name"], []).append(d)

    for cls, items in by_cls.items():
        items = sorted(items, key=lambda x: x["confidence"], reverse=True)
        keep: List[Dict] = []
        while items:
            best = items.pop(0)
            keep.append(best)
            bb_best = np.array(best["bbox_xyxy"], dtype=float)
            remain = []
            for it in items:
                bb = np.array(it["bbox_xyxy"], dtype=float)
                if _iou_xyxy(bb_best, bb) < iou_thr:
                    remain.append(it)
            items = remain
        out.extend(keep)

    out.sort(key=lambda x: x["confidence"], reverse=True)
    return out


class Detector:
    def __init__(self):
        self.model_path = get_model_path()
        self.model = YOLO(self.model_path)
        self.names = self.model.names

    def detect_general(
        self,
        bgr_img: np.ndarray,
        conf: float = 0.25,
        iou: float = 0.45,
        imgsz: int = 640,
    ) -> Tuple[List[Dict], float]:
        
        t0 = time.perf_counter()
        results = self.model.predict(source=bgr_img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)
        latency_ms = (time.perf_counter() - t0) * 1000.0

        r = results[0]
        dets: List[Dict] = []
        if r.boxes is None:
            return dets, latency_ms

        for b in r.boxes:
            x1, y1, x2, y2 = map(float, b.xyxy[0].tolist())
            score = float(b.conf[0].item())
            cls_id = int(b.cls[0].item())
            raw_name = str(self.names.get(cls_id, cls_id))

            norm = normalize_weapon_class(raw_name)
            if norm is None:
                continue

            dets.append({
                "class_name": norm,
                "raw_class_name": raw_name,
                "confidence": score,
                "bbox_xyxy": [x1, y1, x2, y2],
            })

        dets.sort(key=lambda d: d["confidence"], reverse=True)
        return dets, latency_ms

    def detect_image_multiscale(
        self,
        bgr_img: np.ndarray,
        conf: float = 0.25,
        iou: float = 0.45,
        imgsz_list: Optional[List[int]] = None,
        merge_nms_iou: float = 0.5,
    ) -> Tuple[List[Dict], float]:
        
        if imgsz_list is None:
            imgsz_list = [640, 960] 

        t0 = time.perf_counter()
        all_dets: List[Dict] = []

        for imgsz in imgsz_list:
            results = self.model.predict(source=bgr_img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)
            r = results[0]
            if r.boxes is None:
                continue
            for b in r.boxes:
                x1, y1, x2, y2 = map(float, b.xyxy[0].tolist())
                score = float(b.conf[0].item())
                cls_id = int(b.cls[0].item())
                raw_name = str(self.names.get(cls_id, cls_id))
                norm = normalize_weapon_class(raw_name)
                if norm is None:
                    continue
                all_dets.append({
                    "class_name": norm,
                    "raw_class_name": raw_name,
                    "confidence": score,
                    "bbox_xyxy": [x1, y1, x2, y2],
                })

        merged = _nms(all_dets, iou_thr=merge_nms_iou)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return merged, latency_ms


    def detect_live(
        self,
        bgr_img: np.ndarray,
        mode: str = "sensitive",  
        iou: float = 0.45,
        imgsz: int = 960,
    ) -> Tuple[List[Dict], float]:
        
        predict_conf = 0.12 if mode == "sensitive" else 0.18

        if mode == "strict":
            min_conf_gun = 0.58
            min_conf_knife = 0.52
            min_area_ratio = 0.008
            min_side_px = 16
        else:
            min_conf_gun = 0.42
            min_conf_knife = 0.38
            min_area_ratio = 0.004
            min_side_px = 12

        H, W = bgr_img.shape[:2]
        t0 = time.perf_counter()
        results = self.model.predict(source=bgr_img, conf=predict_conf, iou=iou, imgsz=imgsz, verbose=False)
        latency_ms = (time.perf_counter() - t0) * 1000.0

        r = results[0]
        dets: List[Dict] = []
        if r.boxes is None:
            return dets, latency_ms

        for b in r.boxes:
            x1, y1, x2, y2 = map(float, b.xyxy[0].tolist())
            score = float(b.conf[0].item())
            cls_id = int(b.cls[0].item())
            raw_name = str(self.names.get(cls_id, cls_id))

            norm = normalize_weapon_class(raw_name)
            if norm is None:
                continue

            bw = max(0.0, x2 - x1)
            bh = max(0.0, y2 - y1)
            if bw < min_side_px or bh < min_side_px:
                continue

            area_ratio = (bw * bh) / (W * H + 1e-9)
            if area_ratio < min_area_ratio:
                continue

            if norm == "gun" and score < min_conf_gun:
                continue
            if norm == "knife" and score < min_conf_knife:
                continue

            dets.append({
                "class_name": norm,
                "raw_class_name": raw_name,
                "confidence": score,
                "bbox_xyxy": [x1, y1, x2, y2],
            })

        dets.sort(key=lambda d: d["confidence"], reverse=True)
        return dets, latency_ms

    @staticmethod
    def draw_detections(bgr_img: np.ndarray, detections: List[Dict]) -> np.ndarray:
        out = bgr_img.copy()
        for d in detections:
            x1, y1, x2, y2 = d["bbox_xyxy"]
            x1i, y1i, x2i, y2i = map(lambda v: int(round(v)), (x1, y1, x2, y2))
            label = f'{d["class_name"]} {d["confidence"]:.2f}'
            cv2.rectangle(out, (x1i, y1i), (x2i, y2i), (0, 255, 0), 2)
            cv2.putText(out, label, (x1i, max(0, y1i - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2, cv2.LINE_AA)
        return out


detector = Detector()
