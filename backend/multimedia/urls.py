from django.urls import path

from multimedia import views

urlpatterns = [
    path("videos/", views.VideosPreviosView.as_view(), name="videos-previos"),
    path("videos/<int:pk>/", views.VideoPrevioView.as_view(), name="video-previo"),
    path("eventos/<int:pk>/video/", views.VideoView.as_view(), name="evento-video"),
]
