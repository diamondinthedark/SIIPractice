from __future__ import annotations

from typing import Any, Dict, List, Optional
from sqlalchemy import create_engine, Column, String, Float, Integer, Text
from sqlalchemy.orm import declarative_base, sessionmaker
import json
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "history.db"
ENGINE = create_engine(f"sqlite:///{DB_PATH}", future=True)
SessionLocal = sessionmaker(bind=ENGINE, autoflush=False, autocommit=False, future=True)

Base = declarative_base()

class RequestRow(Base):
    __tablename__ = "requests"

    id = Column(String, primary_key=True, index=True)
    timestamp = Column(String, index=True)
    input_type = Column(String)   
    filename = Column(String)
    model = Column(String)
    conf = Column(Float)
    iou = Column(Float)
    latency_ms = Column(Float)
    frames_processed = Column(Integer, default=0)  
    detections_json = Column(Text)   
    saved_result_path = Column(String)

def init_db() -> None:
    Base.metadata.create_all(bind=ENGINE)

def add_request(
    *,
    request_id: str,
    timestamp: str,
    input_type: str,
    filename: str,
    model: str,
    conf: float,
    iou: float,
    latency_ms: float,
    frames_processed: int,
    detections: List[Dict[str, Any]],
    saved_result_path: str,
) -> None:
    with SessionLocal() as s:
        row = RequestRow(
            id=request_id,
            timestamp=timestamp,
            input_type=input_type,
            filename=filename,
            model=model,
            conf=conf,
            iou=iou,
            latency_ms=latency_ms,
            frames_processed=frames_processed,
            detections_json=json.dumps(detections, ensure_ascii=False),
            saved_result_path=saved_result_path,
        )
        s.add(row)
        s.commit()

def list_requests(limit: int = 50) -> List[Dict[str, Any]]:
    with SessionLocal() as s:
        rows = s.query(RequestRow).order_by(RequestRow.timestamp.desc()).limit(limit).all()
        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "id": r.id,
                    "timestamp": r.timestamp,
                    "input_type": r.input_type,
                    "filename": r.filename,
                    "model": r.model,
                    "conf": r.conf,
                    "iou": r.iou,
                    "latency_ms": r.latency_ms,
                    "frames_processed": r.frames_processed,
                    "detections": json.loads(r.detections_json) if r.detections_json else [],
                    "saved_result_path": r.saved_result_path,
                }
            )
        return out
