"""Pix manual (BR Code estático por pedido).

Gera payload copia-e-cola com chave, valor e txid do pedido. A confirmação
continua manual pela loja (comprovante no WhatsApp); nenhum dado da chave é
registrado em log por este módulo.
"""

import base64
import io
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP


def _field(field_id, value):
    value = str(value)
    return f"{field_id}{len(value):02d}{value}"


def _normalize_text(value, limit):
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^A-Za-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().upper()
    return text[:limit].strip()


def normalize_txid(order_code):
    """txid do BR Code: somente letras/números, até 25 caracteres."""
    txid = re.sub(r"[^A-Za-z0-9]", "", order_code or "").upper()[:25]
    return txid or "SLPRESENTES"


def crc16_ccitt(payload):
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def build_pix_payload(*, key, receiver_name, city, amount, order_code):
    key = (key or "").strip()
    name = _normalize_text(receiver_name, 25)
    city = _normalize_text(city, 15)
    if not key or not name or not city:
        raise ValueError("Pix não configurado")
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value <= 0:
        raise ValueError("Valor Pix inválido")

    merchant_account = _field("00", "br.gov.bcb.pix") + _field("01", key)
    payload = "".join(
        [
            _field("00", "01"),
            _field("26", merchant_account),
            _field("52", "0000"),
            _field("53", "986"),
            _field("54", f"{value:.2f}"),
            _field("58", "BR"),
            _field("59", name),
            _field("60", city),
            _field("62", _field("05", normalize_txid(order_code))),
            "6304",
        ]
    )
    return payload + crc16_ccitt(payload)


def pix_configured(config):
    return all(
        (config.get(name) or "").strip()
        for name in ("PIX_KEY", "PIX_RECEIVER_NAME", "PIX_CITY")
    )


def qr_svg_data_uri(payload):
    """QR Code em SVG (sem depender de Pillow), pronto para <img src>."""
    import qrcode
    from qrcode.image.svg import SvgPathImage

    image = qrcode.make(payload, image_factory=SvgPathImage, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
