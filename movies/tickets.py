from io import BytesIO

import qrcode
from django.conf import settings
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def build_ticket(payment):
    bookings = list(payment.bookings.filter(status="confirmed")
                    .select_related("seat", "movie", "theater"))
    show = bookings[0].theater
    rows = [
        ("Booking ID", ", ".join(f"#{b.id}" for b in bookings)),
        ("Movie", bookings[0].movie.name),
        ("Theater", show.name),
        ("Screen", show.screen),
        ("Show time", timezone.localtime(show.time).strftime("%d %b %Y, %I:%M %p")),
        ("Seats", ", ".join(b.seat.seat_number for b in bookings)),
        ("Amount paid", f"Rs. {payment.amount}"),
        ("Payment reference", str(payment.reference)),
        ("Transaction ID", payment.transaction_id),
    ]

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica-Bold", 22)
    pdf.drawString(60, 780, "BookMySeat - Movie Ticket")
    y = 730
    for label, value in rows:
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(60, y, label)
        pdf.setFont("Helvetica", 11)
        pdf.drawString(200, y, str(value))
        y -= 26

    qr = qrcode.make(f"{settings.SITE_URL}/movies/ticket/{payment.reference}/verify/")
    image = BytesIO()
    qr.save(image, format="PNG")
    image.seek(0)
    pdf.drawImage(ImageReader(image), 60, y - 170, width=150, height=150)
    pdf.drawString(60, y - 190, "Show this QR code at the entrance.")
    pdf.save()
    return buffer.getvalue()
