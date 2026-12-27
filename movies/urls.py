from django.urls import path

from . import views

urlpatterns = [
    path('', views.movie_list, name='movie_list'),
    path('<int:movie_id>/theaters', views.theater_list, name='theater_list'),
    path('theater/<int:theater_id>/seats/book/', views.book_seats, name='book_seats'),
    path('theater/<int:theater_id>/seats/status/', views.seat_status, name='seat_status'),
    path('theater/<int:theater_id>/checkout/', views.checkout, name='checkout'),
    path('payment/<int:payment_id>/success/', views.payment_success, name='payment_success'),
    path('payment/<int:payment_id>/closed/', views.payment_closed, name='payment_closed'),
    path('payment/webhook/', views.razorpay_webhook, name='razorpay_webhook'),
    path('tickets/', views.my_tickets, name='my_tickets'),
    path('tickets/<int:payment_id>/download/', views.download_ticket, name='download_ticket'),
    path('ticket/<uuid:reference>/verify/', views.verify_ticket, name='verify_ticket'),
]
