# -*- coding: utf-8 -*-
"""Seri port bağlantı ayarları penceresi."""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtSerialPort import QSerialPortInfo
from PyQt5.QtWidgets import QMainWindow

from bağlantı_penceresi import Ui_OtherWindow


class OtherWindow(QMainWindow):
    settings_saved = pyqtSignal(str, int, str, int)

    def __init__(self):
        super().__init__()
        self.ui_other = Ui_OtherWindow()
        self.ui_other.setupUi(self)

        # Güvenli varsayılan değerler
        self.port_read: str = ""
        self.baud_read: int = 9600
        self.port_write: str = ""
        self.baud_write: int = 9600

        self.listSerialPorts()
        self.ui_other.tamam.clicked.connect(self.get_arguman)

    @staticmethod
    def _parse_baud(text: str, default: int = 9600) -> int:
        try:
            return int(str(text).strip())
        except (TypeError, ValueError):
            return default

    def get_arguman(self):
        self.port_read = str(self.ui_other.com.currentText()).strip()
        self.baud_read = self._parse_baud(self.ui_other.bound.currentText())
        self.port_write = str(self.ui_other.com_2.currentText()).strip()
        self.baud_write = self._parse_baud(self.ui_other.bound_2.currentText())
        self.settings_saved.emit(
            self.port_read, self.baud_read, self.port_write, self.baud_write
        )
        self.close()

    def listSerialPorts(self):
        self.ui_other.com.clear()
        self.ui_other.com_2.clear()
        for serialPort in QSerialPortInfo.availablePorts():
            self.ui_other.com.addItem(serialPort.portName())
            self.ui_other.com_2.addItem(serialPort.portName())
