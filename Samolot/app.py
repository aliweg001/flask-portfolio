from flask import Flask, request, render_template, redirect, jsonify, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, LoginManager, login_user, login_required, logout_user, current_user
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client.errors import OAuthError
from flasgger import Swagger
from itertools import product

app = Flask(__name__)
swagger = Swagger(app)
app.config['SECRET_KEY'] = 'loty_tajny_klucz_sso_123'

# Połączenie z bazą PostgreSQL o nazwie 'loty'
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:postgres@localhost/loty'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'zaloguj'

# --- KONFIGURACJA KEYCLOAK (Projekt: Loty) ---
oauth = OAuth(app)
keycloak = oauth.register(
    name='keycloak',
    client_id='loty-client',
    server_metadata_url='http://localhost:8080/realms/Loty/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid profile email'}
)


# --- MODELE BAZY DANYCH ---
class Uzytkownik(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(50), unique=True, nullable=False)
    rola = db.Column(db.String(20), nullable=False)


class Lot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    skad = db.Column(db.String(100), nullable=False)
    dokad = db.Column(db.String(100), nullable=False)
    dostepne_miejsca = db.Column(db.Integer, nullable=False)
    cena_bazowa = db.Column(db.Float, nullable=False)
    zdjecie = db.Column(db.String(255))


class Rezerwacja(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    id_lotu = db.Column(db.Integer, db.ForeignKey('lot.id'), nullable=False)
    id_uzytkownika = db.Column(db.Integer, db.ForeignKey('uzytkownik.id'), nullable=False)
    ilosc_miejsc = db.Column(db.Integer, nullable=False)
    miejsca = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), default='OCZEKUJE')  # OCZEKUJE, ZAAKCEPTOWANA


@login_manager.user_loader
def wczytaj_uzytkownika(user_id):
    return db.session.get(Uzytkownik, int(user_id))


# --- DOSKONAŁE METODY ALGORYTMICZNE ---
def znajdz_najtanszy_lot(wszystkie_loty, skad, dokad, wymagane_miejsca):
    if not wszystkie_loty: return None
    pasujace = filter(
        lambda l: l.skad.lower() == skad.lower() and
                  l.dokad.lower() == dokad.lower() and
                  l.dostepne_miejsca >= wymagane_miejsca,
        wszystkie_loty
    )
    pasujace_lista = list(pasujace)
    return min(pasujace_lista, key=lambda l: l.cena_bazowa) if pasujace_lista else None


def znajdz_sasiednie_miejsca(zajete_miejsca, ilosc_osob):
    """
    Funkcyjny algorytm bez pętli dobierający miejsca jak najbliżej siebie.
    Generuje siatkę, odrzuca zajęte, grupuje wolne po rzędach i zwraca najlepszy rząd.
    """
    wszystkie_miejsca = list(map(lambda x: f"{x[0]}{x[1]}", product(range(1, 7), ['A', 'B', 'C', 'D'])))
    wolne = list(filter(lambda m: m not in zajete_miejsca, wszystkie_miejsca))

    if len(wolne) < ilosc_osob: return []

    rzedy_z_miejscami = list(map(lambda r: list(filter(lambda m: m.startswith(str(r)), wolne)), range(1, 7)))
    wystarczajace_rzedy = list(filter(lambda rm: len(rm) >= ilosc_osob, rzedy_z_miejscami))

    # Zwraca miejsca w jednym rzędzie lub bierze najbliższe wolne, gdy nie da się posadzić razem
    return wystarczajace_rzedy[0][:ilosc_osob] if wystarczajace_rzedy else wolne[:ilosc_osob]


def wzbogac_rezerwacje_pasazera(rezerwacje, wszystkie_loty):
    return list(map(
        lambda r: {
            "rezerwacja": r,
            "lot": list(filter(lambda l: l.id == r.id_lotu, wszystkie_loty))[0],
            "koszt_calkowity": r.ilosc_miejsc * list(filter(lambda l: l.id == r.id_lotu, wszystkie_loty))[0].cena_bazowa
        },
        rezerwacje
    ))


def wzbogac_dla_obslugi(rezerwacje, wszystkie_loty, wszyscy_uzytkownicy):
    return list(map(
        lambda r: {
            "rezerwacja": r,
            "lot": list(filter(lambda l: l.id == r.id_lotu, wszystkie_loty))[0],
            "pasazer": list(filter(lambda u: u.id == r.id_uzytkownika, wszyscy_uzytkownicy))[0].login
        },
        rezerwacje
    ))


# --- LOGOWANIE KEYCLOAK ---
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

    userinfo = token.get('userinfo')
    login_z_keycloaka = userinfo.get('preferred_username')
    uzytkownik = Uzytkownik.query.filter_by(login=login_z_keycloaka).first()

    if not uzytkownik:
        rola_poczatkowa = 'ROLE_ADMIN' if login_z_keycloaka.lower() in ['admin', 'obsluga'] else 'ROLE_USER'
        uzytkownik = Uzytkownik(login=login_z_keycloaka, rola=rola_poczatkowa)
        db.session.add(uzytkownik)
        db.session.commit()
    else:
        if login_z_keycloaka.lower() in ['admin', 'obsluga'] and uzytkownik.rola != 'ROLE_ADMIN':
            uzytkownik.rola = 'ROLE_ADMIN'
            db.session.commit()

    login_user(uzytkownik)
    return redirect('/wyszukiwarka')


@app.route('/logout')
@login_required
def wyloguj():
    logout_user()
    powrot_url = url_for('zaloguj', _external=True)
    keycloak_logout_url = f"http://localhost:8080/realms/Loty/protocol/openid-connect/logout?client_id=loty-client&post_logout_redirect_uri={powrot_url}"
    return redirect(keycloak_logout_url)


# --- WIDOKI UI ---
@app.route('/wyszukiwarka', methods=['GET', 'POST'])
@login_required
def wyszukiwarka():
    najtanszy = None
    szukana_ilosc = 1
    zajete_miejsca = []
    proponowane = []

    if request.method == 'POST':
        skad = request.form.get('skad')
        dokad = request.form.get('dokad')
        szukana_ilosc = int(request.form.get('pasazerowie'))

        wszystkie_loty = Lot.query.all()
        najtanszy = znajdz_najtanszy_lot(wszystkie_loty, skad, dokad, szukana_ilosc)

        if najtanszy:
            rezerwacje_lotu = Rezerwacja.query.filter_by(id_lotu=najtanszy.id).all()
            zajete_miejsca = sum(map(lambda r: r.miejsca.split(','), rezerwacje_lotu), [])
            # Odpalamy nasz nowy algorytm!
            proponowane = znajdz_sasiednie_miejsca(zajete_miejsca, szukana_ilosc)

    return render_template('wyszukiwarka.html', wynik=najtanszy, pasazerowie=szukana_ilosc,
                           zajete=zajete_miejsca, proponowane=proponowane)


@app.route('/panel-pasazera')
@login_required
def panel_pasazera():
    moje_rezerwacje_db = Rezerwacja.query.filter_by(id_uzytkownika=current_user.id).all()
    wszystkie_loty = Lot.query.all()
    dane_widoku = wzbogac_rezerwacje_pasazera(moje_rezerwacje_db, wszystkie_loty)

    # Sortujemy by najpierw pokazywać te oczekujące
    dane_widoku = sorted(dane_widoku, key=lambda d: 0 if d['rezerwacja'].status == 'OCZEKUJE' else 1)

    return render_template('pasazer.html', rezerwacje=dane_widoku)


@app.route('/panel-obslugi', methods=['GET', 'POST'])
@login_required
def panel_obslugi():
    if current_user.rola != 'ROLE_ADMIN':
        flash("Brak uprawnień. Dostęp zabroniony.", "error")  # Komunikat dla użytkownika
        return redirect('/wyszukiwarka')  # Przekieruj do wyszukiwarki zamiast 403

    if request.method == 'POST':
        akcja = request.form.get('akcja')

        if akcja == 'dodaj_lot':
            skad = request.form.get('skad')
            dokad = request.form.get('dokad')
            miejsca_str = request.form.get('miejsca')
            cena_str = request.form.get('cena')
            zdjecie = request.form.get('zdjecie')

            try:
                dostepne_miejsca = int(miejsca_str)
                cena_bazowa = float(cena_str)

                if dostepne_miejsca <= 0:
                    flash("Liczba miejsc musi być większa od zera.", "error")
                    return redirect('/panel-obslugi')

                if cena_bazowa < 0:
                    flash("Cena bazowa nie może być ujemna.", "error")
                    return redirect('/panel-obslugi')

                nowy_lot = Lot(
                    skad=skad,
                    dokad=dokad,
                    dostepne_miejsca=dostepne_miejsca,
                    cena_bazowa=cena_bazowa,
                    zdjecie=zdjecie
                )
                db.session.add(nowy_lot)
                db.session.commit()
                flash("Lot został pomyślnie dodany.", "success")
            except ValueError:
                flash("Nieprawidłowy format danych (miejsca/cena). Upewnij się, że wprowadzasz liczby.", "error")
            except Exception as e:
                db.session.rollback()  # Wycofaj zmiany w razie innego błędu
                flash(f"Wystąpił błąd podczas dodawania lotu: {e}", "error")

            return redirect('/panel-obslugi')

        elif akcja == 'akceptuj':
            id_rez = int(request.form.get('id_rezerwacji'))
            rezerwacja = db.session.get(Rezerwacja, id_rez)

            if rezerwacja and rezerwacja.status == 'OCZEKUJE':
                lot = db.session.get(Lot, rezerwacja.id_lotu)
                if lot and lot.dostepne_miejsca >= rezerwacja.ilosc_miejsc:
                    lot.dostepne_miejsca -= rezerwacja.ilosc_miejsc
                    rezerwacja.status = 'ZAAKCEPTOWANA'
                    db.session.commit()
                    flash(f"Rezerwacja {id_rez} została zaakceptowana.", "success")
                else:
                    flash(f"Brak wystarczającej liczby miejsc na lot {lot.id} lub rezerwacja już nie oczekuje.",
                          "error")
            else:
                flash(f"Rezerwacja {id_rez} nie znaleziona lub już nie oczekuje na akceptację.", "error")

            return redirect('/panel-obslugi')

        # Obsługa anulowania/odrzucania rezerwacji przez admina (przycisk w panelu)
        elif akcja == 'anuluj_rezerwacje_admin':
            id_rez = int(request.form.get('id_rezerwacji'))
            rezerwacja = db.session.get(Rezerwacja, id_rez)

            if rezerwacja and rezerwacja.status in ['OCZEKUJE', 'ZAAKCEPTOWANA']:
                # Jeśli była zaakceptowana, zwolnij miejsca
                if rezerwacja.status == 'ZAAKCEPTOWANA':
                    lot = db.session.get(Lot, rezerwacja.id_lotu)
                    if lot:
                        lot.dostepne_miejsca += rezerwacja.ilosc_miejsc
                rezerwacja.status = 'ANULOWANA'
                db.session.commit()
                flash(f"Rezerwacja {id_rez} została anulowana przez obsługę.", "success")
            else:
                flash(f"Nie można anulować rezerwacji {id_rez} w obecnym statusie.", "error")

            return redirect('/panel-obslugi')

    wszystkie_loty = Lot.query.order_by(Lot.id.desc()).all()
    wszystkie_rezerwacje = Rezerwacja.query.all()
    wszyscy_uzytkownicy = Uzytkownik.query.all()

    manifesty = wzbogac_dla_obslugi(wszystkie_rezerwacje, wszystkie_loty, wszyscy_uzytkownicy)
    manifesty = sorted(manifesty, key=lambda m: 0 if m['rezerwacja'].status == 'OCZEKUJE' else 1)

    return render_template('obsluga.html', loty=wszystkie_loty, manifesty=manifesty)


# --- REST API ---
@app.route('/api/bookings', methods=['POST'])
@login_required
def api_rezerwuj():
    id_lotu = int(request.form.get('id_lotu'))
    ilosc_miejsc = int(request.form.get('ilosc_miejsc'))
    wybrane_miejsca = request.form.get('wybrane_miejsca')

    lot = db.session.get(Lot, id_lotu)

    if lot and lot.dostepne_miejsca >= ilosc_miejsc and wybrane_miejsca:
        lot.dostepne_miejsca -= ilosc_miejsc
        nowa_rezerwacja = Rezerwacja(
            id_lotu=lot.id,
            id_uzytkownika=current_user.id,
            ilosc_miejsc=ilosc_miejsc,
            miejsca=wybrane_miejsca,
            status='OCZEKUJE'
        )
        db.session.add(nowa_rezerwacja)
        db.session.commit()

    return redirect('/panel-pasazera')


if __name__ == '__main__':
    with app.app_context():
        db.drop_all()  # Reset by dodać nową strukturę z kolumną status
        db.create_all()

        if not Lot.query.first():
            db.session.add(Lot(skad='Warszawa', dokad='Paryż', dostepne_miejsca=24, cena_bazowa=450.0,
                               zdjecie='https://images.unsplash.com/photo-1502602898657-3e907600e572?w=500&q=60'))
            db.session.commit()

    app.run(debug=True, port=5000)