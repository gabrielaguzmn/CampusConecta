from django.urls import path

from multimedia import views

urlpatterns = [
    path("eventos/<int:pk>/video/", views.VideoView.as_view(), name="evento-video"),
]
