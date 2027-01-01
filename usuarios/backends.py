from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOrUsernameBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        UserModel = get_user_model()
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if username is None or password is None:
            return None

        username = str(username).strip()
        candidates = UserModel._default_manager.filter(
            Q(**{f"{UserModel.USERNAME_FIELD}__iexact": username}) | Q(email__iexact=username)
        )
        # Evitar ambigüedad si varios usuarios comparten el mismo email.
        users = list(candidates[:2])
        if len(users) != 1:
            # Si hay más de uno, intentar coincidencia exacta por username.
            user = UserModel._default_manager.filter(**{UserModel.USERNAME_FIELD: username}).first()
            if not user:
                return None
            users = [user]

        user = users[0]
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
