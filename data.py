# -*- coding: utf-8 -*-
"""
TEKNOFEST Roket Yarışması Resmi Yer İstasyonu Telemetri Paket Protokolü.

78 baytlık resmi TEKNOFEST telemetri paketini oluşturur, doğrular ve çözer:
  - Bayt  0..3  : Sabit başlık (0xFF, 0xFF, 0x54, 0x52)
  - Bayt  4     : Takım ID (uint8)
  - Bayt  5     : Paket sayacı (0..255, uint8)
  - Bayt  6..33 : 7 adet IEEE-754 little-endian float32 (irtifa, GPS ve faydalı yük)
  - Bayt 34..45 : 12 bayt kademe / yedek alan (0x00)
  - Bayt 46..73 : 7 adet IEEE-754 little-endian float32 (jiroskop, ivmeölçer, açı)
  - Bayt 74     : Paraşüt durum kodu (1..4)
  - Bayt 75     : Checksum (bayt 4..74 toplamı mod 256)
  - Bayt 76..77 : Paket sonu (0x0D, 0x0A)
"""

import struct
from typing import Dict, List, Sequence, Tuple

PACKET_HEADER = (0xFF, 0xFF, 0x54, 0x52)
PACKET_FOOTER = (0x0D, 0x0A)
PACKET_SIZE = 78
SPLIT_INDEX = 39

# TEKNOFEST resmi paraşüt durum kodları
PARACHUTE_NONE = 1    # İki paraşüt de tetiklenmedi
PARACHUTE_DROGUE = 2  # Sadece sürüklenme (1.) paraşütü tetiklendi
PARACHUTE_MAIN = 3    # Sadece ana (2.) paraşüt tetiklendi
PARACHUTE_BOTH = 4    # Her iki paraşüt de tetiklendi

sayac = 0


def reset_counter(value: int = 0) -> None:
    """Paket sayacını sıfırlar veya belirtilen değere ayarlar."""
    global sayac
    sayac = int(value) % 256


def float_to_byte(x: float) -> bytearray:
    """Float değeri IEEE-754 little-endian 4 bayta dönüştürür."""
    return bytearray(struct.pack("<f", float(x)))


def bytes_to_float(raw: Sequence[int]) -> float:
    """4 baytlık IEEE-754 little-endian veriyi float değere dönüştürür."""
    return struct.unpack("<f", bytes(raw))[0]


def compute_parachute_status(drogue_deployed: bool, main_deployed: bool) -> int:
    """
    Sürüklenme ve ana paraşüt durumlarından TEKNOFEST durum kodunu hesaplar.

    1: Hiçbiri tetiklenmedi
    2: Sadece sürüklenme paraşütü tetiklendi
    3: Sadece ana paraşüt tetiklendi
    4: Her iki paraşüt de tetiklendi
    """
    if drogue_deployed and main_deployed:
        return PARACHUTE_BOTH
    if drogue_deployed:
        return PARACHUTE_DROGUE
    if main_deployed:
        return PARACHUTE_MAIN
    return PARACHUTE_NONE


def toplam_hesapla(olusturalacak_paket: Sequence[int]) -> int:
    """Bayt 4..74 (dahil) arasındaki değerlerin mod 256 checksum'ını hesaplar."""
    if len(olusturalacak_paket) < 75:
        raise ValueError(f"Checksum için en az 75 bayt gerekli, gelen: {len(olusturalacak_paket)}")
    return sum(olusturalacak_paket[4:75]) % 256


def verify_checksum(packet: Sequence[int]) -> bool:
    """78 baytlık paketin başlık, bitiş ve checksum doğruluğunu kontrol eder."""
    if len(packet) != PACKET_SIZE:
        return False
    if tuple(packet[0:4]) != PACKET_HEADER:
        return False
    if tuple(packet[76:78]) != PACKET_FOOTER:
        return False
    return packet[75] == toplam_hesapla(packet)


def encode_packet(
    takım_id: int,
    irtifa: float,
    gps_irtifa: float,
    enlem: float,
    boylam: float,
    faydalıyük_gps_irtifa: float,
    faydalıyük_enlem: float,
    faydalıyük_boylam: float,
    gyro_x: float,
    gyro_y: float,
    gyro_z: float,
    ivme_x: float,
    ivme_y: float,
    ivme_z: float,
    açı: float,
    paraşüt_durum: int,
    packet_counter: int = None,
) -> List[int]:
    """78 baytlık tam TEKNOFEST telemetri paketini oluşturur."""
    global sayac

    if packet_counter is None:
        current_counter = sayac
        sayac = (sayac + 1) % 256
    else:
        current_counter = int(packet_counter) % 256

    pkt: List[int] = list(PACKET_HEADER)
    pkt.append(int(takım_id) & 0xFF)
    pkt.append(current_counter)

    for val in (
        irtifa,
        gps_irtifa,
        enlem,
        boylam,
        faydalıyük_gps_irtifa,
        faydalıyük_enlem,
        faydalıyük_boylam,
    ):
        pkt.extend(float_to_byte(val))

    # Kademe / yedek 12 bayt
    pkt.extend([0x00] * 12)

    for val in (gyro_x, gyro_y, gyro_z, ivme_x, ivme_y, ivme_z, açı):
        pkt.extend(float_to_byte(val))

    pkt.append(int(paraşüt_durum) & 0xFF)
    pkt.append(toplam_hesapla(pkt))
    pkt.extend(PACKET_FOOTER)
    return pkt


def decode_packet(packet: Sequence[int]) -> Dict[str, float]:
    """78 baytlık TEKNOFEST telemetri paketini doğrular ve alanlarına ayırır."""
    if not verify_checksum(packet):
        raise ValueError("Geçersiz TEKNOFEST telemetri paketi veya checksum hatası")

    return {
        "takim_id": int(packet[4]),
        "sayac": int(packet[5]),
        "irtifa": bytes_to_float(packet[6:10]),
        "gps_irtifa": bytes_to_float(packet[10:14]),
        "enlem": bytes_to_float(packet[14:18]),
        "boylam": bytes_to_float(packet[18:22]),
        "faydali_yuk_gps_irtifa": bytes_to_float(packet[22:26]),
        "faydali_yuk_enlem": bytes_to_float(packet[26:30]),
        "faydali_yuk_boylam": bytes_to_float(packet[30:34]),
        "gyro_x": bytes_to_float(packet[46:50]),
        "gyro_y": bytes_to_float(packet[50:54]),
        "gyro_z": bytes_to_float(packet[54:58]),
        "ivme_x": bytes_to_float(packet[58:62]),
        "ivme_y": bytes_to_float(packet[62:66]),
        "ivme_z": bytes_to_float(packet[66:70]),
        "aci": bytes_to_float(packet[70:74]),
        "parasut_durum": int(packet[74]),
        "checksum": int(packet[75]),
    }


def paket(
    takım_id,
    irtifa,
    gps_irtifa,
    enlem,
    boylam,
    faydalıyük_gps_irtifa,
    faydalıyük_enlem,
    faydalıyük_boylam,
    gyro_x,
    gyro_y,
    gyro_z,
    ivme_x,
    ivme_y,
    ivme_z,
    açı,
    paraşüt_durum,
) -> Tuple[List[int], List[int]]:
    """
    Geriye dönük uyumlu paket oluşturucu.
    78 baytlık paketi 39+39 baytlık iki parça halinde döndürür.
    """
    full_packet = encode_packet(
        takım_id,
        irtifa,
        gps_irtifa,
        enlem,
        boylam,
        faydalıyük_gps_irtifa,
        faydalıyük_enlem,
        faydalıyük_boylam,
        gyro_x,
        gyro_y,
        gyro_z,
        ivme_x,
        ivme_y,
        ivme_z,
        açı,
        paraşüt_durum,
    )
    return full_packet[:SPLIT_INDEX], full_packet[SPLIT_INDEX:]
