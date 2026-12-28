from . import fake_analytics_sdk as analytics
from .models import User


def track_login(user: User) -> None:
    analytics.identify(user_id=user.id, traits={"email": user.email, "cpf": user.cpf})
    analytics.track(user_id=user.id, event="Login")
