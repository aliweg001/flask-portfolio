from flask import Flask, render_template, request, redirect, jsonify, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, login_required, logout_user, current_user, UserMixin
from authlib.integrations.flask_client import OAuth
from flasgger import Swagger

app = Flask(__name__)
app.config['SECRET_KEY'] = 'sekret_projektu'

# Połączenie z bazą PostgreSQL (nasza lokalna baza)
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:postgres@localhost/rezerwacje'
db = SQLAlchemy(app)

# Inicjalizacja dokumentacji Swagger dla naszego REST API
swagger = Swagger(app)

# Menedżer logowania Flask - pilnuje, żeby niezalogowani nie weszli na chronione strony
login_manager = LoginManager(app)
login_manager.login_view = 'zaloguj'

# --- KONFIGURACJA KEYCLOAK (SSO - Single Sign-On) ---
# Tutaj łączymy naszą aplikację z zewnętrznym "ochroniarzem"
oauth = OAuth(app)
keycloak = oauth.register(
    name='keycloak',
    client_id='rezerwacja-client',  # Nazwa klienta z panelu Keycloaka
    server_metadata_url='http://localhost:8080/realms/Rezerwacja/.well-known/openid-configuration',
    # Link do Twojego świata
    client_kwargs={'scope': 'openid profile email'}
)


# --- MODELE BAZY DANYCH ---
# Uwaga: Tabela Uzytkownik nie ma już kolumny 'haslo'! Szyfrowaniem zajmuje się Keycloak.
class Uzytkownik(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(50), unique=True)
    rola = db.Column(db.String(20))  # Może być 'ADMIN' (Kasjer) lub 'KLIENT'


class Zasob(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nazwa = db.Column(db.String(100))  # np. Tytuł filmu
    informacja = db.Column(db.String(100))  # np. Godzina seansu
    zdjecie = db.Column(db.String(255))  # Link do plakatu


class Rezerwacja(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    id_uzytkownika = db.Column(db.Integer)
    id_zasobu = db.Column(db.Integer)
    rzad = db.Column(db.Integer)
    miejsce = db.Column(db.Integer)
    status = db.Column(db.String(20), default='OCZEKUJE')  # Inne opcje to: ZAPŁACONE, ANULOWANE
    cena = db.Column(db.Float)


# Funkcja pomocnicza dla Flaska - tłumaczy ID z sesji na konkretnego użytkownika w bazie
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Uzytkownik, int(user_id))


# --- ALGORYTM ---
# Znakomita metoda do obliczania tego typu zadań - dynamicznie szuka podanej liczby miejsc obok siebie
def znajdz_obok(zajete, ile_potrzeba):
    for r in range(1, 4):  # Przeszukujemy rzędy od 1 do 3
        for m in range(1, 6 - ile_potrzeba + 1):  # Dopasowujemy do szerokości rzędu (5 miejsc)
            czy_wolne = True
            propozycja = []

            # Sprawdzamy wycinek miejsc, czy żadne z nich nie jest zajęte
            for i in range(ile_potrzeba):
                id_sprawdzane = f"{r}-{m + i}"
                if id_sprawdzane in zajete:
                    czy_wolne = False
                    break
                propozycja.append(id_sprawdzane)

            # Jeśli cała grupa miejsc jest wolna, od razu ją zwracamy
            if czy_wolne:
                return propozycja
    # Zwraca pustą listę, jeśli brakuje tylu miejsc obok siebie
    return []


# --- ENDPOINTY LOGOWANIA (ZINTEGROWANE Z KEYCLOAK) ---
@app.route('/')
def zaloguj():
    # Usunęliśmy stąd automatyczne sprawdzanie sesji.
    # Teraz każde uruchomienie strony głównej natychmiast przekieruje do okna logowania.
    redirect_uri = url_for('autoryzacja_callback', _external=True)
    return keycloak.authorize_redirect(redirect_uri, prompt='login')


@app.route('/callback')
def autoryzacja_callback():
    # To jest punkt zwrotny. Keycloak odsyła użytkownika tutaj po wpisaniu poprawnego hasła.
    token = keycloak.authorize_access_token()
    userinfo = token.get('userinfo')

    # Pobieramy nazwę użytkownika (login) wprost z bezpiecznego tokena Keycloaka
    login_z_keycloaka = userinfo.get('preferred_username')

    # Szukamy, czy ten login istnieje już w naszej bazie danych we Flasku
    user = Uzytkownik.query.filter_by(login=login_z_keycloaka).first()

    # Jeśli to całkiem nowa osoba (np. z rejestracji), tworzymy jej profil z bezpieczną rolą KLIENT
    if not user:
        user = Uzytkownik(login=login_z_keycloaka, rola='KLIENT')
        db.session.add(user)
        db.session.commit()

    # Zapisujemy informację o zalogowaniu w przeglądarce użytkownika
    login_user(user)

    # Rozdzielamy ruch: szef idzie do panelu, a klient do wyboru biletów
    if user.rola == 'ADMIN':
        return redirect('/panel_admina')
    return redirect('/zasoby')


@app.route('/wyloguj')
@login_required
def wyloguj():
    # 1. Zabijamy sesję w naszej lokalnej aplikacji Flask
    logout_user()

    # 2. Tworzymy link, pod który Keycloak ma nas odesłać po wylogowaniu (na stronę główną)
    powrot_url = url_for('zaloguj', _external=True)

    # 3. Odsyłamy do Keycloaka. Brak parametru id_token_hint sprawia, że
    # Keycloak wyświetli bezpieczny ekran z pytaniem "Czy na pewno chcesz się wylogować?"
    keycloak_logout_url = f"http://localhost:8080/realms/Rezerwacja/protocol/openid-connect/logout?client_id=rezerwacja-client&post_logout_redirect_uri={powrot_url}"

    return redirect(keycloak_logout_url)


# --- ENDPOINTY KLIENTA ---
@app.route('/zasoby')
@login_required
def zasoby():
    # Pobieramy wszystkie filmy z bazy i wysyłamy do HTML
    wszystkie_zasoby = Zasob.query.all()
    return render_template('zasoby.html', zasoby=wszystkie_zasoby)


@app.route('/rezerwacja/<int:id_zasobu>', methods=['GET', 'POST'])
@login_required
def rezerwacja(id_zasobu):
    wybrany_zasob = db.session.get(Zasob, id_zasobu)

    # BLOK 1: Obsługa formularza (Kiedy klient klika "Kup bilety")
    if request.method == 'POST':
        wybrane_miejsca = request.form.getlist('miejsca')
        ulga_zaznaczona = request.form.get('ulga')

        for wybor in wybrane_miejsca:
            rzad, miejsce = wybor.split('-')
            rzad_int = int(rzad)

            # Algorytm wyliczający cenę biletu
            cena_wyjsciowa = 20.0
            if rzad_int == 3:  # Miejsca VIP w 3. rzędzie są droższe o 20%
                cena_wyjsciowa = cena_wyjsciowa * 1.20

            if ulga_zaznaczona == 'tak':  # Opcjonalna zniżka studencka/szkolna -15%
                cena_koncowa = cena_wyjsciowa * 0.85
            else:
                cena_koncowa = cena_wyjsciowa

            # Zapisujemy każdy bilet osobno do bazy i powiązujemy z ID zalogowanego klienta
            nowa = Rezerwacja(
                id_uzytkownika=current_user.id,
                id_zasobu=wybrany_zasob.id,
                rzad=rzad_int,
                miejsce=int(miejsce),
                cena=round(cena_koncowa, 2)
            )
            db.session.add(nowa)
        db.session.commit()
        return redirect('/moje_rezerwacje')

    # BLOK 2: Przygotowanie danych do wyświetlenia układu sali
    # Szukamy wszystkich biletów oprócz anulowanych
    wszystkie_rezerwacje = Rezerwacja.query.filter(Rezerwacja.id_zasobu == wybrany_zasob.id,
                                                   Rezerwacja.status != 'ANULOWANE').all()
    zajete_miejsca = [f"{rez.rzad}-{rez.miejsce}" for rez in wszystkie_rezerwacje]

    # BLOK 3: Uruchomienie algorytmu szukającego miejsc obok siebie
    ile_obok = request.args.get('ile_obok', type=int)
    proponowane_miejsca = []
    if ile_obok and ile_obok > 0:
        proponowane_miejsca = znajdz_obok(zajete_miejsca, ile_obok)

    return render_template('rezerwacja.html', zasob=wybrany_zasob, zajete=zajete_miejsca,
                           proponowane=proponowane_miejsca, ile=ile_obok)


@app.route('/moje_rezerwacje')
@login_required
def moje_rezerwacje():
    # Klient widzi tylko swoje własne bilety (filtrowanie po current_user.id)
    rezerwacje = Rezerwacja.query.filter_by(id_uzytkownika=current_user.id).all()
    zasoby_slownik = {z.id: z.nazwa for z in Zasob.query.all()}
    return render_template('moje_rezerwacje.html', rezerwacje=rezerwacje, zasoby=zasoby_slownik)


# --- ENDPOINTY ADMINA (KASJERA) ---
@app.route('/panel_admina')
@login_required
def panel_admina():
    # RBAC - Role Based Access Control. Jeśli klient spróbuje tu wejść, zostanie wyrzucony!
    if current_user.rola != 'ADMIN':
        return redirect('/zasoby')

    # Szef widzi pełną historię wszystkich operacji
    rezerwacje = Rezerwacja.query.all()
    zasoby_slownik = {z.id: z.nazwa for z in Zasob.query.all()}
    uzytkownicy_slownik = {u.id: u.login for u in Uzytkownik.query.all()}
    return render_template('panel_admina.html', rezerwacje=rezerwacje, zasoby=zasoby_slownik,
                           uzytkownicy=uzytkownicy_slownik)


@app.route('/zmien_status/<int:id_rez>/<nowy_status>')
@login_required
def zmien_status(id_rez, nowy_status):
    # Kolejne zabezpieczenie - tylko admin może zmieniać statusy biletów
    if current_user.rola != 'ADMIN':
        return redirect('/zasoby')

    rez = db.session.get(Rezerwacja, id_rez)
    if rez:
        rez.status = nowy_status
        db.session.commit()
    return redirect('/panel_admina')


# --- REST ENDPOINT (SWAGGER) ---
@app.route('/api/sala/<int:id_zasobu>', methods=['GET'])
def api_stan_sali(id_zasobu):
    """
    Pobiera schemat zajętych miejsc oraz informację o wybranej opcji dla danego zasobu
    ---
    parameters:
      - name: id_zasobu
        in: path
        type: integer
        required: true
        description: ID zasobu, dla którego chcemy sprawdzić miejsca
    responses:
      200:
        description: Zwraca nazwę zasobu i listę zajętych miejsc w formacie JSON
      404:
        description: Nie znaleziono zasobu
    """
    wybrany_zasob = db.session.get(Zasob, id_zasobu)
    if not wybrany_zasob:
        return jsonify({"blad": "Nie znaleziono zasobu o takim ID"}), 404

    zajete = Rezerwacja.query.filter(Rezerwacja.id_zasobu == id_zasobu, Rezerwacja.status != 'ANULOWANE').all()
    zajete_lista = [f"{rez.rzad}-{rez.miejsce}" for rez in zajete]

    return jsonify({
        "seans_id": id_zasobu,
        "nazwa": wybrany_zasob.nazwa,
        "informacja": wybrany_zasob.informacja,
        "zajete_miejsca": zajete_lista
    })


if __name__ == '__main__':
    with app.app_context():
        # USUWANIE STAREJ BAZY: Wykonaj to tylko przy pierwszym restarcie,
        # żeby wyczyścić starą tabelę z hasłami, potem możesz to zakomentować
        # db.drop_all()
        db.create_all()

        # Konfiguracja początkowa systemu (jeśli baza jest pusta)
        if not Uzytkownik.query.filter_by(login='admin').first():
            # Dodajemy podstawowych użytkowników startowych (Keycloak sam sprawdzi ich hasła)
            db.session.add(Uzytkownik(login='admin', rola='ADMIN'))
            db.session.add(Uzytkownik(login='jan', rola='KLIENT'))

            # Przygotowanie repertuaru kina
            lista_zasobow = [
                Zasob(nazwa='Inside Out 2', informacja='film zaczyna się o 18:00',
                      zdjecie='https://m.media-amazon.com/images/I/81lp8t41vxL._AC_UF894,1000_QL80_.jpg'),
                Zasob(nazwa='The Wild Robot', informacja='film zaczyna się o 19:00',
                      zdjecie='https://waxworkrecords.com/cdn/shop/files/TWR-front-cover_1800x1800.jpg?v=1727374879'),
                Zasob(nazwa='Coco', informacja='film zaczyna się o 20:00',
                      zdjecie='https://cdn.swiatksiazki.pl/media/catalog/product/9/5/9599906671795.jpg?width=650&height=650&store=default&image-type=small_image')
            ]
            db.session.add_all(lista_zasobow)
            db.session.commit()

    app.run(debug=True, port=5000)