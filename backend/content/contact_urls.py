"""URL patterns for Contact Us & Admin Inquiry Management APIs (FE-1D)."""

from django.urls import path

from content.contact_views import (
    AdminContactDetailView,
    AdminContactListView,
    AdminContactStatsView,
    AdminContactStatusUpdateView,
    PublicContactSubmitView,
)

public_contact_urlpatterns = [
    path("", PublicContactSubmitView.as_view(), name="public-contact-submit"),
]

admin_contact_urlpatterns = [
    path("", AdminContactListView.as_view(), name="admin-contact-list"),
    path("stats/", AdminContactStatsView.as_view(), name="admin-contact-stats"),
    path("<uuid:message_id>/", AdminContactDetailView.as_view(), name="admin-contact-detail"),
    path("<uuid:message_id>/status/", AdminContactStatusUpdateView.as_view(), name="admin-contact-status"),
]
