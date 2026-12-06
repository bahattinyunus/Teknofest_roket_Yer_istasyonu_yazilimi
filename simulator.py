# -*- coding: utf-8 -*-
"""
Donanımsız test ve demo için fizik tabanlı TEKNOFEST Roket Uçuş Simülatörü.

Aşamalar:
  1. Rampa bekleme (0..2 s)
  2. Motor yanma / Boost (2..6 s, yüksek ivme)
  3. Süzülme / Coast (6 s -> Apogee)
  4. Apogee -> Sürüklenme paraşütü açılması (ates_1 = 1)
  5. İrtifa < 600 m -> Ana paraşüt açılması (ates_2 = 1)
  6. Yere iniş (irtifa = 0 m)
"""

import math
import random
import time
from typing import Iterator

from telemetry import TelemetryFrame


class RocketFlightSimulator:
    """Basitleştirilmiş 1B dikey + GPS sürüklenme roket uçuş simülatörü."""

    def __init__(
        self,
        team_id: int = 42,
        launch_lat: float = 38.3991,
        launch_lon: float = 33.7125,
        ground_alt_msl: float = 930.0,
        main_chute_alt: float = 600.0,
        seed: int = 42,
    ):
        self.team_id = team_id
        self.lat = launch_lat
        self.lon = launch_lon
        self.payload_lat = launch_lat
        self.payload_lon = launch_lon
        self.ground_alt_msl = ground_alt_msl
        self.main_chute_alt = main_chute_alt
        self._rng = random.Random(seed)

        self.sim_time = 0.0
        self.altitude = 0.0
        self.velocity = 0.0
        self.accel_z = 1.0
        self.ates_1 = False
        self.ates_2 = False
        self.landed = False
        self._base_timestamp = time.time()

    def step(self, dt: float = 0.1) -> TelemetryFrame:
        """Simülasyonu dt saniye ilerletir ve bir TelemetryFrame döndürür."""
        g = 9.80665
        self.sim_time += dt

        if self.landed:
            self.altitude = 0.0
            self.velocity = 0.0
            self.accel_z = 1.0
        elif self.sim_time < 2.0:
            # Rampa bekleme
            self.altitude = 0.0
            self.velocity = 0.0
            self.accel_z = 1.0
        elif self.sim_time < 6.0:
            # Motor yanma fazı (~8g net ivme)
            net_accel = 78.0 - 0.0008 * self.velocity * abs(self.velocity)
            self.velocity += net_accel * dt
            self.altitude += self.velocity * dt
            self.accel_z = (net_accel + g) / g
        else:
            # Süzülme veya paraşütlü iniş
            if not self.ates_1 and self.velocity <= 0.0 and self.altitude > 100.0:
                self.ates_1 = True
            if self.ates_1 and not self.ates_2 and self.altitude <= self.main_chute_alt:
                self.ates_2 = True

            if self.ates_2:
                # Ana paraşüt terminal hız ~7 m/s
                target_v = -7.0
                net_accel = (target_v - self.velocity) * 2.5
            elif self.ates_1:
                # Sürüklenme paraşütü terminal hız ~25 m/s
                target_v = -25.0
                net_accel = (target_v - self.velocity) * 1.8
            else:
                drag = 0.0005 * self.velocity * abs(self.velocity)
                net_accel = -g - drag

            self.velocity += net_accel * dt
            self.altitude += self.velocity * dt
            self.accel_z = (net_accel + g) / g

            if self.altitude <= 0.0:
                self.altitude = 0.0
                self.velocity = 0.0
                self.accel_z = 1.0
                self.landed = True

        # Rüzgar sürüklenmesi (GPS koordinatları)
        if not self.landed and self.altitude > 0.0:
            self.lat += 0.000004 * dt
            self.lon += 0.000003 * dt
            if self.ates_1:
                self.payload_lat += 0.000006 * dt
                self.payload_lon += 0.000002 * dt
            else:
                self.payload_lat = self.lat
                self.payload_lon = self.lon

        noise = lambda amp: self._rng.uniform(-amp, amp)
        tilt_angle = 2.0 + abs(noise(1.5)) if not self.ates_1 else 18.0 + abs(noise(5.0))

        return TelemetryFrame(
            irtifa=max(0.0, self.altitude + noise(0.3)),
            gps_irtifa=self.ground_alt_msl + max(0.0, self.altitude + noise(1.2)),
            enlem=self.lat,
            boylam=self.lon,
            ivme_x=noise(0.08),
            ivme_y=noise(0.08),
            ivme_z=self.accel_z + noise(0.05),
            gyro_x=noise(2.0),
            gyro_y=noise(2.0),
            gyro_z=noise(5.0) if not self.landed else 0.0,
            aci=tilt_angle,
            ates_1=self.ates_1,
            ates_2=self.ates_2,
            faydali_yuk_gps_irtifa=self.ground_alt_msl + max(0.0, self.altitude * 0.96),
            faydali_yuk_enlem=self.payload_lat,
            faydali_yuk_boylam=self.payload_lon,
            takim_id=self.team_id,
            timestamp=self._base_timestamp + self.sim_time,
        )

    def next_csv_line(self, dt: float = 0.1) -> str:
        """Seri port formatında CSV satırı üretir."""
        return ",".join(self.step(dt).to_raw_list())

    def stream(
        self, dt: float = 0.1, max_steps: int = 2000, settle_steps: int = 10
    ) -> Iterator[TelemetryFrame]:
        """Uçuş tamamlanana ve yerde birkaç paket sabitlenene kadar telemetri üretir."""
        landed_frames = 0
        for _ in range(max_steps):
            frame = self.step(dt)
            yield frame
            if self.landed:
                landed_frames += 1
                if landed_frames >= settle_steps:
                    break


if __name__ == "__main__":
    sim = RocketFlightSimulator()
    for i, f in enumerate(sim.stream(dt=0.5)):
        if i % 10 == 0 or f.ates_1 or f.ates_2:
            print(
                f"t={sim.sim_time:5.1f}s | alt={f.irtifa:7.1f}m | "
                f"drogue={int(f.ates_1)} | main={int(f.ates_2)} | status={f.parasut_durum}"
            )
