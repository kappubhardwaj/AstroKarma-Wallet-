from django.urls import path

from . import views

app_name = "wallet"

urlpatterns = [
    path("", views.WalletDetailView.as_view(), name="detail"),
    path("recharge/", views.WalletRechargeView.as_view(), name="recharge"),
    path(
        "recharge/callback/",
        views.RechargeCallbackView.as_view(),
        name="recharge-callback",
    ),
    path(
        "transactions/",
        views.WalletTransactionListView.as_view(),
        name="transactions",
    ),
]
