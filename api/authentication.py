from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.exceptions import AuthenticationFailed


class LogoutAwareJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        invalidated_at = getattr(user, "jwt_invalidated_at", None)
        if invalidated_at is not None:
            claim = validated_token.get("logout_at")
            if claim is None:
                raise AuthenticationFailed("Your session has ended. Please log in again.")
            try:
                issued_at = float(claim)
            except (TypeError, ValueError):
                raise AuthenticationFailed("Invalid authentication session.")
            if issued_at < invalidated_at.timestamp():
                raise AuthenticationFailed("Your session has ended. Please log in again.")
        return user
