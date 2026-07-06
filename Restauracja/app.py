from flask import Flask, request, render_template, redirect, url_for, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, LoginManager, login_user, login_required, logout_user, current_user
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client.errors import OAuthError
from datetime import datetime, date
from flasgger import Swagger

# ==========================================
# --- KONFIGURACJA APLIKACJI I BAZY DANYCH ---
# ==========================================

app = Flask(__name__)
swagger = Swagger(app)
app.config['SECRET_KEY'] = 'kaczka_sekret_sso_123'

app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:postgres@localhost/restauracja'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'zaloguj'

oauth = OAuth(app)
keycloak = oauth.register(
    name='keycloak',
    client_id='restauracja-client',
    server_metadata_url='http://localhost:8080/realms/Restauracja/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid profile email'}
)


# ==========================================
# --- MODELE BAZY DANYCH (TABELE) ---
# ==========================================

class Uzytkownik(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(50), unique=True, nullable=False)
    rola = db.Column(db.String(20), nullable=False)


class Stolik(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    numer = db.Column(db.Integer, unique=True, nullable=False)
    pojemnosc = db.Column(db.Integer, nullable=False)
    czy_zajety = db.Column(db.Boolean, default=False)
    is_vip = db.Column(db.Boolean, default=False)


class Rezerwacja(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    id_uzytkownika = db.Column(db.Integer, db.ForeignKey('uzytkownik.id'), nullable=False)
    id_stolika = db.Column(db.Integer, db.ForeignKey('stolik.id'), nullable=False)
    data_utworzenia = db.Column(db.DateTime, default=datetime.now)
    data_rezerwacji = db.Column(db.String(10), nullable=False)
    czas_od = db.Column(db.String(5), nullable=False)
    czas_do = db.Column(db.String(5), nullable=False)
    status = db.Column(db.String(20), default='OCZEKUJACA')


# ==========================================
# --- FUNKCJE POMOCNICZE ---
# ==========================================

@login_manager.user_loader
def wczytaj_uzytkownika(user_id):
    return db.session.get(Uzytkownik, int(user_id))


# ==========================================
# ##########################################
# #      TUTAJ ZACZYNA SIĘ ALGORYTM        #
# ##########################################
# ==========================================

def sprawdz_czy_wolny(stolik_id, data_rez, czas_od, czas_do, wszystkie_rezerwacje):
    """Sprawdza kolizje czasowe dla konkretnego stolika."""
    rezerwacje_dnia = filter(
        lambda r: r.id_stolika == stolik_id and r.data_rezerwacji == data_rez and r.status in ['OCZEKUJACA',
                                                                                               'ZATWIERDZONA'],
        wszystkie_rezerwacje
    )
    kolizje = list(filter(lambda r: czas_od < r.czas_do and czas_do > r.czas_od, rezerwacje_dnia))
    return len(kolizje) == 0


def znajdz_optymalne_stoliki(wszystkie_stoliki, wszystkie_rezerwacje, liczba_gosci, data_rez, czas_od, czas_do):
    """Wyszukuje najmniejsze wolne stoliki, które pomieszczą gości."""
    odpowiednie = list(filter(
        lambda s: not s.czy_zajety and s.pojemnosc >= liczba_gosci and sprawdz_czy_wolny(s.id, data_rez, czas_od,
                                                                                         czas_do, wszystkie_rezerwacje),
        wszystkie_stoliki
    ))

    if not odpowiednie:
        return []

    optymalna_pojemnosc = min(map(lambda s: s.pojemnosc, odpowiednie))
    najlepsze_stoliki = list(filter(lambda s: s.pojemnosc == optymalna_pojemnosc, odpowiednie))
    return najlepsze_stoliki


# ==========================================
# ##########################################
# #         TUTAJ KOŃCZY SIĘ ALGORYTM      #
# ##########################################
# ==========================================


# ==========================================
# --- WIDOKI I ROUTING (STRONY WWW) ---
# ==========================================

@app.route('/')
def zaloguj():
    redirect_uri = url_for('autoryzacja_callback', _external=True)
    return keycloak.authorize_redirect(redirect_uri, prompt='login')


@app.route('/callback')
def autoryzacja_callback():
    try:
        token = keycloak.authorize_access_token()
    except OAuthError:
        return redirect('/')

    session['id_token'] = token.get('id_token')
    userinfo = token.get('userinfo')
    login_z_keycloaka = userinfo.get('preferred_username')
    uzytkownik = Uzytkownik.query.filter_by(login=login_z_keycloaka).first()

    if not uzytkownik:
        rola_poczatkowa = 'ROLE_ADMIN' if login_z_keycloaka.lower() in ['manager', 'admin'] else 'ROLE_USER'
        uzytkownik = Uzytkownik(login=login_z_keycloaka, rola=rola_poczatkowa)
        db.session.add(uzytkownik)
        db.session.commit()
    else:
        if login_z_keycloaka.lower() in ['manager', 'admin'] and uzytkownik.rola != 'ROLE_ADMIN':
            uzytkownik.rola = 'ROLE_ADMIN'
            db.session.commit()

    login_user(uzytkownik)
    return redirect('/rezerwacja')


@app.route('/logout')
@login_required
def wyloguj():
    id_token = session.get('id_token')
    logout_user()
    session.clear()
    powrot_url = url_for('zaloguj', _external=True)
    if id_token:
        logout_url = f"http://localhost:8080/realms/Restauracja/protocol/openid-connect/logout?id_token_hint={id_token}&post_logout_redirect_uri={powrot_url}"
    else:
        logout_url = f"http://localhost:8080/realms/Restauracja/protocol/openid-connect/logout?client_id=kaczka-client&post_logout_redirect_uri={powrot_url}"
    return redirect(logout_url)


@app.route('/rezerwacja', methods=['GET', 'POST'])
@login_required
def widok_klienta():
    wszystkie_stoliki = Stolik.query.order_by(Stolik.numer).all()
    wszystkie_rezerwacje = Rezerwacja.query.all()

    proponowane_ids = []
    zajete_ids = []
    blad_formularza = None

    dzisiaj = date.today().strftime("%Y-%m-%d")
    dane_formularza = {'goscie': 2, 'data': dzisiaj, 'czas_od': '18:00', 'czas_do': '20:00'}

    if request.method == 'POST':
        dane_formularza['goscie'] = int(request.form.get('goscie'))
        dane_formularza['data'] = request.form.get('data')
        dane_formularza['czas_od'] = request.form.get('czas_od')
        dane_formularza['czas_do'] = request.form.get('czas_do')

        if dane_formularza['czas_od'] >= dane_formularza['czas_do']:
            blad_formularza = "Godzina zakończenia musi być późniejsza niż godzina rozpoczęcia!"

    for s in wszystkie_stoliki:
        wolny = sprawdz_czy_wolny(s.id, dane_formularza['data'], dane_formularza['czas_od'], dane_formularza['czas_do'],
                                  wszystkie_rezerwacje)
        if s.czy_zajety or not wolny:
            zajete_ids.append(s.id)

    if request.method == 'POST' and not blad_formularza:
        optymalne = znajdz_optymalne_stoliki(
            wszystkie_stoliki, wszystkie_rezerwacje,
            dane_formularza['goscie'], dane_formularza['data'], dane_formularza['czas_od'], dane_formularza['czas_do']
        )
        proponowane_ids = list(map(lambda s: s.id, optymalne))

    is_post = request.method == 'POST'
    return render_template('klient.html', stoliki=wszystkie_stoliki, proponowane=proponowane_ids, zajete=zajete_ids,
                           form=dane_formularza, is_post=is_post, blad_formularza=blad_formularza)


@app.route('/moje-rezerwacje')
@login_required
def moje_rezerwacje():
    moje_rezerwacje_db = Rezerwacja.query.filter_by(id_uzytkownika=current_user.id).order_by(Rezerwacja.id.desc()).all()
    stoliki = Stolik.query.all()

    rezerwacje_z_danymi = list(map(lambda r: {
        "id": r.id,
        "termin": f"{r.data_rezerwacji} ({r.czas_od} - {r.czas_do})",
        "status": r.status,
        "numer_stolika": list(filter(lambda s: s.id == r.id_stolika, stoliki))[0].numer,
        "is_vip": list(filter(lambda s: s.id == r.id_stolika, stoliki))[0].is_vip
    }, moje_rezerwacje_db))
    return render_template('moje_rezerwacje.html', rezerwacje=rezerwacje_z_danymi)


@app.route('/manager')
@login_required
def widok_managera():
    if current_user.rola != 'ROLE_ADMIN':
        return "Brak dostępu. Tylko Manager Sali.", 403

    stoliki = Stolik.query.all()
    uzytkownicy = Uzytkownik.query.all()
    aktywne_rezerwacje = Rezerwacja.query.filter(Rezerwacja.status.in_(['OCZEKUJACA', 'ZATWIERDZONA'])).order_by(
        Rezerwacja.data_rezerwacji, Rezerwacja.czas_od).all()

    lista_zadan = list(map(lambda r: {
        "id": r.id,
        "termin": f"{r.data_rezerwacji} | {r.czas_od} - {r.czas_do}",
        "status": r.status,
        "klient": list(filter(lambda u: u.id == r.id_uzytkownika, uzytkownicy))[0].login,
        "numer_stolika": list(filter(lambda s: s.id == r.id_stolika, stoliki))[0].numer,
        "pojemnosc": list(filter(lambda s: s.id == r.id_stolika, stoliki))[0].pojemnosc,
        "is_vip": list(filter(lambda s: s.id == r.id_stolika, stoliki))[0].is_vip,
        "stolik_id": r.id_stolika
    }, aktywne_rezerwacje))
    return render_template('manager.html', zadania=lista_zadan)


# ==========================================
# --- AKCJE SYSTEMU (HYBRYDA JSON / PRZEKIEROWANIA) ---
# ==========================================

@app.route('/api/reservations', methods=['POST'])
@login_required
def api_stworz_rezerwacje():
    """
    Tworzy nową prośbę o rezerwację stolika.
    ---
    tags:
      - Klient
    parameters:
      - name: id_stolika
        in: formData
        type: integer
        required: true
      - name: data
        in: formData
        type: string
        required: true
      - name: czas_od
        in: formData
        type: string
        required: true
      - name: czas_do
        in: formData
        type: string
        required: true
    responses:
      200:
        description: Zwraca JSON (w Swagger) lub przekierowuje (w przeglądarce).
    """
    id_stolika = int(request.form.get('id_stolika'))
    data_rez = request.form.get('data')
    czas_od = request.form.get('czas_od')
    czas_do = request.form.get('czas_do')

    stolik = db.session.get(Stolik, id_stolika)
    if stolik and czas_od < czas_do:
        nowa_rezerwacja = Rezerwacja(
            id_uzytkownika=current_user.id, id_stolika=stolik.id,
            data_rezerwacji=data_rez, czas_od=czas_od, czas_do=czas_do, status='OCZEKUJACA'
        )
        db.session.add(nowa_rezerwacja)
        db.session.commit()

    # Magiczny warunek: Jeśli klient poprosił o JSON (np. Swagger), dajemy mu JSON
    if 'application/json' in request.headers.get('Accept', ''):
        return jsonify({"status": "sukces", "wiadomosc": "Zarezerwowano"}), 201

    # W przeciwnym razie to przeglądarka internetowa - wracamy na stronę
    return redirect('/moje-rezerwacje')


@app.route('/api/reservations/<int:id>/cancel', methods=['POST'])
@login_required
def api_anuluj_rezerwacje(id):
    """
    Anuluje aktywną rezerwację przez klienta.
    ---
    tags:
      - Klient
    parameters:
      - name: id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Zwraca JSON lub przekierowuje.
    """
    rezerwacja = db.session.get(Rezerwacja, id)
    if rezerwacja and rezerwacja.id_uzytkownika == current_user.id and rezerwacja.status in ['OCZEKUJACA',
                                                                                             'ZATWIERDZONA']:
        rezerwacja.status = 'ANULOWANA'
        db.session.commit()

    if 'application/json' in request.headers.get('Accept', ''):
        return jsonify({"status": "sukces", "wiadomosc": "Anulowano pomyślnie"}), 200

    return redirect('/moje-rezerwacje')


@app.route('/api/admin/reservations/<int:id>/approve', methods=['POST'])
@login_required
def api_zatwierdz_rezerwacje(id):
    """
    Zatwierdza oczekującą rezerwację (Tylko Admin).
    ---
    tags:
      - Administracja
    parameters:
      - name: id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Zwraca JSON lub przekierowuje.
    """
    if current_user.rola != 'ROLE_ADMIN':
        return "Brak uprawnień", 403

    rezerwacja = db.session.get(Rezerwacja, id)
    if rezerwacja and rezerwacja.status == 'OCZEKUJACA':
        rezerwacja.status = 'ZATWIERDZONA'
        db.session.commit()

    if 'application/json' in request.headers.get('Accept', ''):
        return jsonify({"status": "sukces", "wiadomosc": f"Rezerwacja nr {id} zatwierdzona."}), 200

    return redirect('/manager')


@app.route('/api/admin/reservations/<int:id>/cancel', methods=['POST'])
@login_required
def api_admin_anuluj_rezerwacje(id):
    """
    Awaryjne anulowanie rezerwacji przez Admina.
    ---
    tags:
      - Administracja
    parameters:
      - name: id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Zwraca JSON lub przekierowuje.
    """
    if current_user.rola != 'ROLE_ADMIN':
        return "Brak uprawnień", 403

    rezerwacja = db.session.get(Rezerwacja, id)
    if rezerwacja and rezerwacja.status in ['OCZEKUJACA', 'ZATWIERDZONA']:
        rezerwacja.status = 'ANULOWANA'
        db.session.commit()

    if 'application/json' in request.headers.get('Accept', ''):
        return jsonify({"status": "sukces", "wiadomosc": f"Rezerwacja nr {id} anulowana."}), 200

    return redirect('/manager')


@app.route('/api/admin/reservations/<int:id>/finish', methods=['POST'])
@login_required
def api_zakoncz_rezerwacje(id):
    """
    Oznacza rezerwację jako zakończoną (Klienci wyszli).
    ---
    tags:
      - Administracja
    parameters:
      - name: id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Zwraca JSON lub przekierowuje.
    """
    if current_user.rola != 'ROLE_ADMIN':
        return "Brak uprawnień", 403

    rezerwacja = db.session.get(Rezerwacja, id)
    if rezerwacja:
        rezerwacja.status = 'ZAKONCZONA'
        db.session.commit()

    if 'application/json' in request.headers.get('Accept', ''):
        return jsonify({"status": "sukces", "wiadomosc": f"Zwolniono stolik z rezerwacji {id}."}), 200

    return redirect('/manager')


# ==========================================
# --- URUCHOMIENIE APLIKACJI ---
# ==========================================
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)