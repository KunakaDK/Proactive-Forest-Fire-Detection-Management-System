import os
from urllib.parse import urlparse

import requests
from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for

# --- Configuration ---
# L'URL de base de l'API distante fournie dans la documentation
API_BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:5000/api")

app = Flask(__name__)
# Clé secrète pour la gestion des sessions Flask (doit être changée en production)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32)
# Le token JWT sera stocké dans la session Flask
TOKEN_SESSION_KEY = "jwt_token"
USER_SESSION_KEY = "user_info"

# --- Fonctions Utilitaires ---


def get_auth_headers():
    """Retourne les headers d'autorisation avec le token JWT de la session."""
    token = session.get(TOKEN_SESSION_KEY)
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


REQUEST_TIMEOUT_S = 10


def proxy_request(method, path, data=None, params=None):
    """Forward a request to the remote API with the session's JWT.

    Always returns ``(json_body, status_code)``. A 401 from the API clears the
    session so the frontend can redirect to the login page.
    """
    if method not in {"GET", "POST", "PUT", "DELETE"}:
        return {"error": "Method not allowed"}, 405

    url = f"{API_BASE_URL}{path}"
    try:
        response = requests.request(
            method,
            url,
            headers=get_auth_headers(),
            json=data if method != "GET" else None,
            params=params,
            timeout=REQUEST_TIMEOUT_S,
        )
    except requests.exceptions.RequestException as exc:
        # Remote API unreachable (VM stopped, network down, ...)
        app.logger.warning("Remote API unreachable: %s", exc)
        return {"error": "Impossible de se connecter à l'API distante."}, 503

    if response.status_code == 401:
        session.pop(TOKEN_SESSION_KEY, None)
        session.pop(USER_SESSION_KEY, None)
        return {"error": "Session expired or unauthorized"}, 401

    try:
        body = response.json()
    except ValueError:
        body = {"error": "Invalid response from remote API"}
    return body, response.status_code


def is_safe_next_url(target):
    """Allow only same-site relative redirects after login (no open redirect)."""
    if not target:
        return False
    parts = urlparse(target)
    return not parts.scheme and not parts.netloc and target.startswith("/")


# --- Middlewares et Décorateurs ---


def login_required(f):
    """Décorateur pour s'assurer que l'utilisateur est connecté."""

    def decorated_function(*args, **kwargs):
        if TOKEN_SESSION_KEY not in session:
            return redirect(url_for("login", next=request.full_path))
        return f(*args, **kwargs)

    decorated_function.__name__ = f.__name__  # Nécessaire pour Flask
    return decorated_function


def role_required(role):
    """Décorateur pour s'assurer que l'utilisateur a le rôle requis."""

    def decorator(f):
        @login_required
        def decorated_function(*args, **kwargs):
            user_info = session.get(USER_SESSION_KEY, {})
            user_role = user_info.get("role")

            # Simple vérification de rôle (peut être améliorée pour gérer la hiérarchie)
            if user_role != role:
                # Si l'utilisateur n'a pas le rôle, on lui interdit l'accès
                abort(403)
            return f(*args, **kwargs)

        decorated_function.__name__ = f.__name__  # Nécessaire pour Flask
        return decorated_function

    return decorator


# --- Routes d'Authentification ---


@app.route("/login", methods=["GET", "POST"])
def login():
    """Gère la page de connexion et l'appel à /api/auth/login."""
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        login_data = {"username": username, "password": password}

        # Appel direct à l'API pour le login (pas de proxy pour cette route)
        try:
            response = requests.post(
                f"{API_BASE_URL}/auth/login", json=login_data, timeout=REQUEST_TIMEOUT_S
            )

            if response.status_code == 200:
                data = response.json()
                # Stocker le token et les infos utilisateur dans la session
                session[TOKEN_SESSION_KEY] = data.get("token")
                session[USER_SESSION_KEY] = data.get("user")

                # Redirection vers la page d'accueil
                next_url = request.args.get("next")
                return redirect(next_url if is_safe_next_url(next_url) else url_for("index"))
            else:
                # Gérer les erreurs de l'API (401, 400, etc.)
                error_message = response.json().get("message", "Erreur de connexion inconnue.")
                return render_template("login.html", error=error_message), 401

        except requests.exceptions.RequestException:
            return render_template("login.html", error="Erreur de connexion au serveur API."), 503

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Déconnecte l'utilisateur en effaçant la session."""
    session.pop(TOKEN_SESSION_KEY, None)
    session.pop(USER_SESSION_KEY, None)
    return redirect(url_for("login"))


# --- Routes de l'Application ---


@app.route("/")
@login_required
def index():
    """Route pour le tableau de bord (Dashboard)."""
    user_role = session.get(USER_SESSION_KEY, {}).get("role", "readonly")
    return render_template("index.html", user_role=user_role)


@app.route("/admin")
@role_required("admin")
def admin():
    """Route pour la page d'administration (réservée aux admins)."""
    return render_template("admin.html")


# --- Routes Proxy API (Pour les appels AJAX du Frontend) ---


@app.route("/api/proxy/<path:api_path>", methods=["GET", "POST", "PUT", "DELETE"])
@login_required
def api_proxy(api_path):
    """
    Route générique pour proxifier les requêtes du frontend vers l'API distante.
    Le frontend appellera /api/proxy/noeuds ou /api/proxy/mesures/statistiques, etc.
    """
    # Le chemin complet de l'API est reconstruit
    full_path = f"/{api_path}"

    # Récupérer les données (JSON pour POST/PUT, params pour GET)
    # Récupérer les données (JSON pour POST/PUT). Éviter request.get_json() pour GET
    data = None
    if request.method in ["POST", "PUT", "DELETE"] and request.is_json:
        # Utiliser silent=True pour éviter l'erreur 400 si le corps est vide ou invalide
        data = request.get_json(silent=True)
    params = request.args.to_dict() if request.method == "GET" else None

    # Exécuter la requête via la fonction proxy
    response_data, status_code = proxy_request(request.method, full_path, data=data, params=params)

    # Renvoyer la réponse au frontend
    return jsonify(response_data), status_code


# --- Démarrage de l'Application ---

if __name__ == "__main__":
    # Pour le développement, on peut utiliser un port différent si besoin
    app.run(
        host="127.0.0.1", debug=os.environ.get("FLASK_DEBUG") == "1", port=5001
    )  # Utilisation du port 5001 pour éviter un conflit avec l'API distante sur 5000
