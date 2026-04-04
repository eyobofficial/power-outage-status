from django.contrib import admin
from django.urls import path
from power import views

urlpatterns = [
    path("", views.home, name="home"),
    path("outages/", views.outage_history, name="outage_history"),
    path("admin/", admin.site.urls),
]
