from flask import Flask, request, render_template, redirect, jsonify, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, LoginManager, login_user, login_required, logout_user, current_user
from authlib.integrations.flask_client import OAuth
from datetime import datetime
from flasgger import Swagger

app = Flask(__name__)
swagger = Swagger(app)
app.config['SECRET_KEY'] = 'salki_sekret'

# Połączenie z bazą PostgreSQL
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:postgres@localhost/rezerwacje_sal'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'zaloguj'

# --- KONFIGURACJA KEYCLOAK ---
oauth = OAuth(app)
keycloak = oauth.register(
    name='keycloak',
    client_id='rezerwacje-client',
    server_metadata_url='http://localhost:8080/realms/RezerwacjeSal/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid profile email'}
)


# --- MODELE BAZY DANYCH ---
class Uzytkownik(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(50), unique=True, nullable=False)
    rola = db.Column(db.String(20), nullable=False)  # 'KLIENT' (Pracownik) lub 'ADMIN'


class Salka(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nazwa = db.Column(db.String(100), nullable=False)
    pojemnosc = db.Column(db.Integer, nullable=False)
    # Kolumna 'wyposazenie' usunięta dla zachowania prostoty
    czy_zablokowana = db.Column(db.Boolean, default=False)


class Rezerwacja(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    id_salki = db.Column(db.Integer, nullable=False)
    id_uzytkownika = db.Column(db.Integer, nullable=False)
    data = db.Column(db.String(10), nullable=False)
    poczatek = db.Column(db.DateTime, nullable=False)
    koniec = db.Column(db.DateTime, nullable=False)


@login_manager.user_loader
def wczytaj_uzytkownika(user_id):
    return db.session.get(Uzytkownik, int(user_id))


# --- ALGORYTM (Funkcyjny, Strumieniowy - BEZ PĘTLI) ---
def weryfikuj_i_filtruj_salki(wszystkie_salki, wszystkie_rezerwacje, wymagane_osoby, nowy_start, nowy_koniec):
    # 1. Filtr pojemności oraz stanu technicznego
    salki_wstepne = filter(lambda s: s.pojemnosc >= wymagane_osoby and not s.czy_zablokowana, wszystkie_salki)

    # 2. Filtr kolizji czasowych (warunek nakładania się przedziałów)
    salki_dostepne = filter(
        lambda s: not any(
            r.id_salki == s.id and r.poczatek < nowy_koniec and r.koniec > nowy_start
            for r in wszystkie_rezerwacje
        ),
        salki_wstepne
    )

    return list(salki_dostepne)


# --- LOGOWANIE KEYCLOAK ---
@app.route('/')
def zaloguj():
    redirect_uri = url_for('autoryzacja_callback', _external=True)
    return keycloak.authorize_redirect(redirect_uri, prompt='login')


@app.route('/callback')
def autoryzacja_callback():
    token = keycloak.authorize_access_token()
    userinfo = token.get('userinfo')

    login_z_keycloaka = userinfo.get('preferred_username')
    uzytkownik = Uzytkownik.query.filter_by(login=login_z_keycloaka).first()

    if not uzytkownik:
        uzytkownik = Uzytkownik(login=login_z_keycloaka, rola='KLIENT')
        db.session.add(uzytkownik)
        db.session.commit()

    login_user(uzytkownik)
    return redirect('/harmonogram')


@app.route('/logout')
@login_required
def wyloguj():
    logout_user()
    powrot_url = url_for('zaloguj', _external=True)
    keycloak_logout_url = f"http://localhost:8080/realms/RezerwacjeSal/protocol/openid-connect/logout?client_id=rezerwacje-client&post_logout_redirect_uri={powrot_url}"
    return redirect(keycloak_logout_url)


# --- WIDOKI INTERFEJSU (UI) ---
@app.route('/harmonogram')
@login_required
def harmonogram():
    wybrana_data = request.args.get('data', datetime.now().strftime('%Y-%m-%d'))
    salki = Salka.query.all()
    rezerwacje = Rezerwacja.query.filter_by(data=wybrana_data).all()

    godziny = [f"{h:02d}:00" for h in range(8, 18)]

    harmonogram_dane = {}
    for s in salki:
        harmonogram_dane[s.id] = []
        for g in godziny:
            slot_time = datetime.strptime(f"{wybrana_data} {g}", "%Y-%m-%d %H:%M")
            zajeta = any(r.id_salki == s.id and r.poczatek <= slot_time < r.koniec for r in rezerwacje)
            harmonogram_dane[s.id].append({"godzina": g, "zajeta": zajeta})

    return render_template('harmonogram.html', salki=salki, godziny=godziny, harmonogram=harmonogram_dane,
                           wybrana_data=wybrana_data)


@app.route('/rezerwuj', methods=['GET', 'POST'])
@login_required
def widok_rezerwacji():
    if request.method == 'POST':
        id_salki = int(request.form.get('id_salki'))
        data_str = request.form.get('data')
        start_str = request.form.get('start')
        koniec_str = request.form.get('koniec')
        liczba_osob = int(request.form.get('liczba_osob'))

        nowy_start = datetime.strptime(f"{data_str} {start_str}", "%Y-%m-%d %H:%M")
        nowy_koniec = datetime.strptime(f"{data_str} {koniec_str}", "%Y-%m-%d %H:%M")

        # Zabezpieczenie przed ujemnym czasem (logika z poprzedniej poprawki)
        if nowy_koniec <= nowy_start:
            return render_template('rezerwacja.html', salki=Salka.query.all(),
                                   blad="Błąd: Godzina zakończenia spotkania musi być późniejsza niż godzina rozpoczęcia!")

        salka = db.session.get(Salka, id_salki)
        wszystkie_rezerwacje = Rezerwacja.query.all()

        dostepne = weryfikuj_i_filtruj_salki([salka], wszystkie_rezerwacje, liczba_osob, nowy_start, nowy_koniec)

        if not dostepne:
            return render_template('rezerwacja.html', salki=Salka.query.all(),
                                   blad="Błąd: Salka jest za mała lub termin jest już zajęty!")

        nowa = Rezerwacja(id_salki=id_salki, id_uzytkownika=current_user.id, data=data_str, poczatek=nowy_start,
                          koniec=nowy_koniec)
        db.session.add(nowa)
        db.session.commit()
        return redirect('/moje-rezerwacje')

    return render_template('rezerwacja.html', salki=Salka.query.all())


@app.route('/moje-rezerwacje')
@login_required
def moje_rezerwacje():
    rezerwacje = Rezerwacja.query.filter_by(id_uzytkownika=current_user.id).order_by(Rezerwacja.poczatek.asc()).all()
    salki_slownik = {s.id: s for s in Salka.query.all()}
    return render_template('moje_rezerwacje.html', rezerwacje=rezerwacje, salki_dict=salki_slownik)


@app.route('/anuluj/<int:id_rez>', methods=['POST'])
@login_required
def anuluj_rezerwacje(id_rez):
    rez = db.session.get(Rezerwacja, id_rez)
    if rez and (rez.id_uzytkownika == current_user.id or current_user.rola == 'ADMIN'):
        db.session.delete(rez)
        db.session.commit()
    return redirect('/moje-rezerwacje')


# --- PANEL ADMINISTRATORA ---
@app.route('/admin/panel', methods=['GET', 'POST'])
@login_required
def admin_panel():
    if current_user.rola != 'ADMIN':
        return "Brak uprawnień. HTTP 403 Forbidden", 403

    if request.method == 'POST':
        akcja = request.form.get('akcja')
        if akcja == 'dodaj':
            nowa = Salka(nazwa=request.form.get('nazwa'), pojemnosc=int(request.form.get('pojemnosc')))
            db.session.add(nowa)
        elif akcja == 'blokuj':
            salka = db.session.get(Salka, int(request.form.get('id_salki')))
            if salka: salka.czy_zablokowana = not salka.czy_zablokowana
        db.session.commit()
        return redirect('/admin/panel')

    return render_template('admin.html', salki=Salka.query.all())


# --- REST API (SWAGGER) ---
@app.route('/api/salek/dostepne', methods=['GET'])
def api_dostepne_salki():
    """
    Pobiera listę salek przefiltrowaną przez bezpętlowy algorytm funkcyjny
    ---
    parameters:
      - name: start
        in: query
        type: string
        required: true
        description: Format 'YYYY-MM-DD HH:MM'
      - name: koniec
        in: query
        type: string
        required: true
        description: Format 'YYYY-MM-DD HH:MM'
      - name: pojemnosc
        in: query
        type: integer
        required: true
        description: Minimalna liczba miejsc
    responses:
      200:
        description: Lista w pełni dostępnych salek
    """
    try:
        start = datetime.strptime(request.args.get('start'), "%Y-%m-%d %H:%M")
        koniec = datetime.strptime(request.args.get('koniec'), "%Y-%m-%d %H:%M")
        pojemnosc = int(request.args.get('pojemnosc'))
    except (ValueError, TypeError):
        return jsonify({"error": "Zły format parametrów"}), 400

    dostepne = weryfikuj_i_filtruj_salki(Salka.query.all(), Rezerwacja.query.all(), pojemnosc, start, koniec)
    wynik = [{"id": s.id, "nazwa": s.nazwa, "pojemnosc": s.pojemnosc} for s in dostepne]
    return jsonify(wynik), 200


if __name__ == '__main__':
    with app.app_context():
        # db.drop_all() # Odkomentuj to TYLKO RAZ przy najbliższym odpaleniu!
        db.create_all()
        if not Uzytkownik.query.first():
            db.session.add(Uzytkownik(login='admin', rola='ADMIN'))
            db.session.add(Uzytkownik(login='jan', rola='KLIENT'))
            db.session.add(Salka(nazwa='AULA DIAMENTOWA', pojemnosc=30))
            db.session.add(Salka(nazwa='SALKA SZKLANA', pojemnosc=8))
            db.session.commit()
    app.run(debug=True, port=5000)