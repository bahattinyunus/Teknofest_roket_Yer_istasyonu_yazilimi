# -*- coding: utf-8 -*-
"""
TEKNOFEST Roket Yarışması Yer İstasyonu Ana Uygulaması.

Kullanım:
  python main.py              # Normal seri port modu
  python main.py --simulate   # Donanımsız uçuş simülasyon modu
"""

import argparse
import sys
from typing import Optional

import folium
from folium import plugins
import serial
from PyQt5 import QtCore
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

import data
from bağlantı_penceresi_fonksiyon import OtherWindow
from simulator import RocketFlightSimulator
from telemetry import FlightTracker, TelemetryFrame, TelemetryLogger, parse_telemetry_line
from yeristasyonu import Ui_MainWindow


class MainWindow(QMainWindow):
    def __init__(self, simulate: bool = False):
        super().__init__()

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.ui.ates_1.setStyleSheet("background-color: red")
        self.ui.ates_2.setStyleSheet("background-color: red")

        # Zamanlayıcılar
        self.timer1 = QtCore.QTimer(self)
        self.timer1.timeout.connect(self.goster)
        self.timer2 = QtCore.QTimer(self)
        self.timer2.timeout.connect(self.portread)
        self.timer3 = QtCore.QTimer(self)
        self.timer3.timeout.connect(self.portSendData)
        self.timer4 = QtCore.QTimer(self)
        self.timer4.timeout.connect(self.harita)

        # Menü aksiyonları
        self.ui.action_port_ayarlari.triggered.connect(self.port_ayar)
        self.ui.action_baglan.triggered.connect(self.portConnect)
        self.ui.action_baglant_kes.triggered.connect(self.portDisconnect)

        # Durum değişkenleri
        self.other_window: Optional[OtherWindow] = None
        self.seri_read: Optional[serial.Serial] = None
        self.seri_write: Optional[serial.Serial] = None
        self.tracker = FlightTracker()
        self.logger = TelemetryLogger(log_dir="logs")
        self.latest_frame: Optional[TelemetryFrame] = None
        self.veriler = None
        self.ates1 = False
        self.ates2 = False
        self.paraşüt_durum = data.PARACHUTE_NONE

        self.lan1 = 39.925173282115004
        self.lon1 = 32.8368795246721
        self._simulate = simulate
        self._simulator: Optional[RocketFlightSimulator] = (
            RocketFlightSimulator() if simulate else None
        )

        # Başlangıç haritası
        self._render_map(self.lan1, self.lon1)

        if self._simulate:
            self.setWindowTitle("TEKNOFEST Yer İstasyonu [SİMÜLASYON MODU]")
            self.logger.start()
            self.timer()

    def _render_map(self, lat: float, lon: float, payload_lat: Optional[float] = None, payload_lon: Optional[float] = None):
        m = folium.Map(zoom_start=15, location=(lat, lon))
        plugins.Fullscreen().add_to(m)
        folium.Marker(
            location=[lat, lon],
            tooltip="Roket",
            icon=folium.Icon(color="red", icon="rocket", prefix="fa"),
        ).add_to(m)
        if payload_lat is not None and payload_lon is not None and (payload_lat != 0.0 or payload_lon != 0.0):
            folium.Marker(
                location=[payload_lat, payload_lon],
                tooltip="Faydalı Yük",
                icon=folium.Icon(color="blue", icon="cube", prefix="fa"),
            ).add_to(m)
        self.ui.webEngineView.setHtml(m._repr_html_())

    def closeEvent(self, event):
        self.portDisconnect()
        self.logger.close()
        event.accept()

    def port_ayar(self):
        if self.other_window is None:
            self.other_window = OtherWindow()
        else:
            self.other_window.listSerialPorts()
        self.other_window.show()

    def harita(self):
        if self.latest_frame is None:
            return
        try:
            self.lan1 = self.latest_frame.enlem
            self.lon1 = self.latest_frame.boylam
            self._render_map(
                self.lan1,
                self.lon1,
                self.latest_frame.faydali_yuk_enlem,
                self.latest_frame.faydali_yuk_boylam,
            )
        except Exception:
            pass

    def portDisconnect(self):
        for handle in (self.seri_read, self.seri_write):
            if handle is not None:
                try:
                    if handle.is_open:
                        handle.close()
                except Exception:
                    pass
        self.seri_read = None
        self.seri_write = None
        self.timer1.stop()
        self.timer2.stop()
        self.timer3.stop()
        self.timer4.stop()

    def goster(self):
        frame = self.latest_frame
        if frame is None:
            return

        self.ui.data_irtifa.setText(f"{frame.irtifa:.2f}")
        self.ui.data_enlem.setText(f"{frame.enlem:.6f}")
        self.ui.data_boylam.setText(f"{frame.boylam:.6f}")
        self.ui.data_ivme_x.setText(f"{frame.ivme_x:.3f}")
        self.ui.data_ivme_y.setText(f"{frame.ivme_y:.3f}")
        self.ui.data_ivme_z.setText(f"{frame.ivme_z:.3f}")
        self.ui.data_gyro_x.setText(f"{frame.gyro_x:.2f}")
        self.ui.data_gyro_y.setText(f"{frame.gyro_y:.2f}")
        self.ui.data_gyro_z.setText(f"{frame.gyro_z:.2f}")
        self.ui.data_hiz.setText(f"{self.tracker.vertical_velocity:.2f}")

        if self.tracker.altitude_history:
            self.ui.examplePlotWidgetCurve.setData(self.tracker.altitude_history)

        self.ates1 = self.tracker.ates1
        self.ates2 = self.tracker.ates2
        self.paraşüt_durum = self.tracker.parachute_status

        if self.ates1:
            self.ui.ates_1.setStyleSheet("background-color: green")
        if self.ates2:
            self.ui.ates_2.setStyleSheet("background-color: green")

        if self.statusBar() is not None:
            self.statusBar().showMessage(
                f"Faz: {self.tracker.flight_phase} | "
                f"Apogee: {self.tracker.max_altitude:.1f} m | "
                f"Paket: {self.tracker.packet_count} | "
                f"Hata: {self.tracker.error_count} | "
                f"Paraşüt Kodu: {self.paraşüt_durum}"
            )

    def _ingest_frame(self, frame: TelemetryFrame):
        self.latest_frame = frame
        self.veriler = frame.to_raw_list()
        self.tracker.update(frame)
        self.logger.log(
            frame,
            vertical_velocity=self.tracker.vertical_velocity,
            parachute_status=self.tracker.parachute_status,
        )

    def portread(self):
        if self._simulate and self._simulator is not None:
            frame = self._simulator.step(dt=0.1)
            self._ingest_frame(frame)
            return

        if self.seri_read is None or not self.seri_read.is_open:
            return

        try:
            if self.seri_read.in_waiting:
                raw = self.seri_read.readline()
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    return
                frame = parse_telemetry_line(line)
                self._ingest_frame(frame)
        except ValueError:
            self.tracker.error_count += 1
        except serial.SerialException:
            self.tracker.error_count += 1
            self.portDisconnect()

    def portSendData(self):
        if self.latest_frame is None or self.seri_write is None or not self.seri_write.is_open:
            return

        f = self.latest_frame
        self.paraşüt_durum = self.tracker.parachute_status
        try:
            paket_1, paket_2 = data.paket(
                f.takim_id,
                f.irtifa,
                f.gps_irtifa,
                f.enlem,
                f.boylam,
                f.faydali_yuk_gps_irtifa,
                f.faydali_yuk_enlem,
                f.faydali_yuk_boylam,
                f.gyro_x,
                f.gyro_y,
                f.gyro_z,
                f.ivme_x,
                f.ivme_y,
                f.ivme_z,
                f.aci,
                self.paraşüt_durum,
            )
            self.seri_write.write(bytearray(paket_1))
            self.seri_write.write(bytearray(paket_2))
        except serial.SerialException:
            self.tracker.error_count += 1

    def portConnect(self):
        if self.other_window is None or not self.other_window.port_read:
            QMessageBox.warning(
                self,
                "Port Ayarı Eksik",
                "Lütfen önce Menü -> Port Ayarları kısmından seri portları seçin.",
                QMessageBox.Ok,
            )
            return

        self.portDisconnect()
        try:
            self.seri_read = serial.Serial(
                self.other_window.port_read,
                int(self.other_window.baud_read),
                timeout=1,
            )
            if self.other_window.port_write:
                self.seri_write = serial.Serial(
                    self.other_window.port_write,
                    int(self.other_window.baud_write),
                    timeout=1,
                )
        except (serial.SerialException, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Bağlantı Hatası",
                f"Seri port açılamadı:\n{exc}",
                QMessageBox.Close,
            )
            self.portDisconnect()
            return

        if self.seri_read is not None and self.seri_read.is_open:
            self.logger.start()
            QMessageBox.information(
                self,
                "Bilgilendirme",
                f"Bağlantı gerçekleşti.\nKayıt dosyası: {self.logger.filepath}",
                QMessageBox.Ok,
            )
            self.timer()
        else:
            QMessageBox.warning(
                self, "Hata", "Bağlantı gerçekleştirilemedi!", QMessageBox.Close
            )
            self.portDisconnect()

    def timer(self):
        self.timer1.start(250)
        self.timer2.start(50)
        self.timer3.start(200)
        self.timer4.start(5000)


def parse_args():
    parser = argparse.ArgumentParser(description="TEKNOFEST Roket Yer İstasyonu")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Donanım olmadan gerçekçi roket uçuş simülasyonu ile başlat",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    app = QApplication(sys.argv)
    window = MainWindow(simulate=args.simulate)
    window.show()
    sys.exit(app.exec())
