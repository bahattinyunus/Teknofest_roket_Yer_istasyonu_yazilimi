# -*- coding: utf-8 -*-
"""
Telemetri veri modeli, güvenli ayrıştırıcı, uçuş durum izleyicisi ve CSV kayıtçısı.
"""

import csv
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

import data

EXPECTED_FIELD_COUNT = 17


@dataclass
class TelemetryFrame:
    """Seri porttan alınan tek bir roket telemetri satırını temsil eder."""

    irtifa: float
    gps_irtifa: float
    enlem: float
    boylam: float
    ivme_x: float
    ivme_y: float
    ivme_z: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    aci: float
    ates_1: bool
    ates_2: bool
    faydali_yuk_gps_irtifa: float
    faydali_yuk_enlem: float
    faydali_yuk_boylam: float
    takim_id: int
    timestamp: float = field(default_factory=time.time)

    @property
    def parasut_durum(self) -> int:
        return data.compute_parachute_status(self.ates_1, self.ates_2)

    def to_raw_list(self) -> List[str]:
        """Geriye dönük uyumluluk için 17 elemanlı string listesi döndürür."""
        return [
            f"{self.irtifa:.2f}",
            f"{self.gps_irtifa:.2f}",
            f"{self.enlem:.6f}",
            f"{self.boylam:.6f}",
            f"{self.ivme_x:.3f}",
            f"{self.ivme_y:.3f}",
            f"{self.ivme_z:.3f}",
            f"{self.gyro_x:.3f}",
            f"{self.gyro_y:.3f}",
            f"{self.gyro_z:.3f}",
            f"{self.aci:.2f}",
            "1" if self.ates_1 else "0",
            "1" if self.ates_2 else "0",
            f"{self.faydali_yuk_gps_irtifa:.2f}",
            f"{self.faydali_yuk_enlem:.6f}",
            f"{self.faydali_yuk_boylam:.6f}",
            str(self.takim_id),
        ]


def _parse_flag(token: str) -> bool:
    return token.strip().lower() in ("1", "true", "yes")


def parse_telemetry_line(line: str, timestamp: Optional[float] = None) -> TelemetryFrame:
    """
    Virgülle ayrılmış 17 alanlık telemetri satırını güvenli biçimde ayrıştırır.

    Format:
      0:irtifa, 1:gps_irtifa, 2:enlem, 3:boylam,
      4:ivme_x, 5:ivme_y, 6:ivme_z,
      7:gyro_x, 8:gyro_y, 9:gyro_z, 10:aci,
      11:ates_1, 12:ates_2,
      13:fy_gps_irtifa, 14:fy_enlem, 15:fy_boylam, 16:takim_id
    """
    cleaned = line.strip()
    if not cleaned:
        raise ValueError("Boş telemetri satırı")

    parts = [p.strip() for p in cleaned.split(",")]
    if len(parts) < EXPECTED_FIELD_COUNT:
        raise ValueError(
            f"Eksik telemetri alanı: en az {EXPECTED_FIELD_COUNT} bekleniyor, {len(parts)} geldi"
        )

    return TelemetryFrame(
        irtifa=float(parts[0]),
        gps_irtifa=float(parts[1]),
        enlem=float(parts[2]),
        boylam=float(parts[3]),
        ivme_x=float(parts[4]),
        ivme_y=float(parts[5]),
        ivme_z=float(parts[6]),
        gyro_x=float(parts[7]),
        gyro_y=float(parts[8]),
        gyro_z=float(parts[9]),
        aci=float(parts[10]),
        ates_1=_parse_flag(parts[11]),
        ates_2=_parse_flag(parts[12]),
        faydali_yuk_gps_irtifa=float(parts[13]),
        faydali_yuk_enlem=float(parts[14]),
        faydali_yuk_boylam=float(parts[15]),
        takim_id=int(float(parts[16])),
        timestamp=time.time() if timestamp is None else timestamp,
    )


class FlightTracker:
    """Uçuş sırasında dikey hız, apogee, paraşüt kilidi ve paket istatistiklerini izler."""

    def __init__(self, max_history: int = 2000):
        self.max_history = max_history
        self.altitude_history: List[float] = []
        self.velocity_history: List[float] = []
        self.max_altitude: float = 0.0
        self.vertical_velocity: float = 0.0
        self.ates1: bool = False
        self.ates2: bool = False
        self.packet_count: int = 0
        self.error_count: int = 0
        self._last_frame: Optional[TelemetryFrame] = None

    def update(self, frame: TelemetryFrame) -> None:
        self.packet_count += 1

        if frame.irtifa > self.max_altitude:
            self.max_altitude = frame.irtifa

        if self._last_frame is not None:
            dt = frame.timestamp - self._last_frame.timestamp
            if dt > 1e-4:
                raw_vel = (frame.irtifa - self._last_frame.irtifa) / dt
                if self.packet_count == 2:
                    self.vertical_velocity = raw_vel
                else:
                    # Üstel alçak geçiren filtre ile barometrik gürültüyü azalt
                    self.vertical_velocity = 0.25 * raw_vel + 0.75 * self.vertical_velocity

        # Paraşüt tetiklemeleri latch edilir (bir kez açılınca açık kalır)
        if frame.ates_1:
            self.ates1 = True
        if frame.ates_2:
            self.ates2 = True

        self.altitude_history.append(frame.irtifa)
        self.velocity_history.append(self.vertical_velocity)
        if len(self.altitude_history) > self.max_history:
            self.altitude_history.pop(0)
            self.velocity_history.pop(0)

        self._last_frame = frame

    @property
    def parachute_status(self) -> int:
        return data.compute_parachute_status(self.ates1, self.ates2)

    @property
    def flight_phase(self) -> str:
        if self._last_frame is None:
            return "BEKLEMEDE"
        if self.ates2:
            if abs(self.vertical_velocity) < 1.2 and self._last_frame.irtifa < 15.0:
                return "İNİŞ TAMAMLANDI"
            return "ANA PARAŞÜT"
        if self.ates1:
            return "SÜRÜKLENME PARAŞÜTÜ"
        if self._last_frame.irtifa > 10.0 or self.vertical_velocity > 3.0:
            return "YÜKSELME"
        return "RAMPA"


class TelemetryLogger:
    """Gelen tüm telemetri paketlerini zaman damgalı CSV dosyasına kaydeder."""

    HEADER = [
        "iso_time",
        "timestamp",
        "takim_id",
        "irtifa",
        "gps_irtifa",
        "dikey_hiz",
        "enlem",
        "boylam",
        "ivme_x",
        "ivme_y",
        "ivme_z",
        "gyro_x",
        "gyro_y",
        "gyro_z",
        "aci",
        "ates_1",
        "ates_2",
        "parasut_durum",
        "fy_gps_irtifa",
        "fy_enlem",
        "fy_boylam",
    ]

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        self.filepath: Optional[str] = None
        self._file = None
        self._writer = None

    def start(self) -> str:
        os.makedirs(self.log_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.filepath = os.path.join(self.log_dir, f"telemetry_{stamp}.csv")
        self._file = open(self.filepath, mode="w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        self._writer.writerow(self.HEADER)
        self._file.flush()
        return self.filepath

    def log(self, frame: TelemetryFrame, vertical_velocity: float = 0.0, parachute_status: Optional[int] = None) -> None:
        if self._writer is None:
            self.start()
        status_code = frame.parasut_durum if parachute_status is None else parachute_status
        self._writer.writerow(
            [
                datetime.fromtimestamp(frame.timestamp).isoformat(timespec="milliseconds"),
                f"{frame.timestamp:.3f}",
                frame.takim_id,
                f"{frame.irtifa:.3f}",
                f"{frame.gps_irtifa:.3f}",
                f"{vertical_velocity:.3f}",
                f"{frame.enlem:.6f}",
                f"{frame.boylam:.6f}",
                f"{frame.ivme_x:.4f}",
                f"{frame.ivme_y:.4f}",
                f"{frame.ivme_z:.4f}",
                f"{frame.gyro_x:.4f}",
                f"{frame.gyro_y:.4f}",
                f"{frame.gyro_z:.4f}",
                f"{frame.aci:.2f}",
                int(frame.ates_1),
                int(frame.ates_2),
                status_code,
                f"{frame.faydali_yuk_gps_irtifa:.3f}",
                f"{frame.faydali_yuk_enlem:.6f}",
                f"{frame.faydali_yuk_boylam:.6f}",
            ]
        )
        self._file.flush()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
            self._writer = None
