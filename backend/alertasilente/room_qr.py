"""Enlace y representación del QR de invitación a una sala."""

from io import BytesIO


def room_qr_svg(origin, code):
    import segno

    target = origin.rstrip("/") + "/#/rooms?code=" + code
    output = BytesIO()
    segno.make(target, micro=False).save(output, kind="svg", scale=5, border=4, light="#fff")
    return output.getvalue()
