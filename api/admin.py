from django.contrib import admin
from rest_framework_simplejwt.token_blacklist.models import (
    OutstandingToken,
    BlacklistedToken,
)


for model in (OutstandingToken, BlacklistedToken):
    if model in admin.site._registry:
        admin.site.unregister(model)


