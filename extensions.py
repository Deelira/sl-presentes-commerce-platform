"""Extensões Flask para evitar importações circulares."""
from urllib.parse import urlparse

from flask import current_app, request
from flask_wtf.csrf import CSRFProtect, validate_csrf
from wtforms import ValidationError


class _CSRFProtectDominiosProprios(CSRFProtect):
    """CSRFProtect aceitando os domínios oficiais da loja no referrer.

    Atrás do proxy do Render, o Host que chega ao Flask é o interno
    (sl-presentes.onrender.com) mesmo quando o visitante está no domínio
    customizado (sl-presentes.alissonlira.com.br). A checagem padrão do
    Flask-WTF compara o Referer com esse Host interno e rejeita todo
    POST legítimo do domínio customizado ("referrer does not match").
    Aqui o token CSRF continua obrigatório; só o referrer pode ser de
    qualquer um dos domínios oficiais da loja.
    """

    HOSTS_OFICIAIS = {
        "sl-presentes.alissonlira.com.br",
        "sl-presentes.onrender.com",
    }

    def protect(self):
        try:
            validate_csrf(self._get_csrf_token())
        except ValidationError as e:
            self._error_response(e.args[0])

        if request.is_secure and current_app.config["WTF_CSRF_SSL_STRICT"]:
            if not request.referrer:
                self._error_response("The referrer header is missing.")

            referrer = urlparse(request.referrer)
            hosts_ok = self.HOSTS_OFICIAIS | {request.host}
            if referrer.scheme != "https" or referrer.netloc not in hosts_ok:
                self._error_response("The referrer does not match the host.")


# Inicializar CSRF
csrf = _CSRFProtectDominiosProprios()
