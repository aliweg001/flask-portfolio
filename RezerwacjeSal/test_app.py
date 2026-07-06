import unittest
from datetime import datetime
from app import Salka, Rezerwacja, weryfikuj_i_filtruj_salki


class TestAlgorytmuRezerwacjiSal(unittest.TestCase):

    def test_weryfikacji_i_filtrowania_salek(self):
        """Test funkcyjnego sprawdzania zajętości przedziałów czasowych i pojemności sali"""

        # 1. Mockowanie danych wejściowych
        salka_testowa = Salka(id=1, nazwa='Salka Kameralna', pojemnosc=10, czy_zablokowana=False)
        lista_salek = [salka_testowa]

        # Salka ma zajęty slot w godzinach 12:00 - 14:00
        istniejaca_rezerwacja = Rezerwacja(
            id_salki=1,
            data='2026-07-01',
            poczatek=datetime.strptime('2026-07-01 12:00', '%Y-%m-%d %H:%M'),
            koniec=datetime.strptime('2026-07-01 14:00', '%Y-%m-%d %H:%M')
        )
        lista_rezerwacji = [istniejaca_rezerwacja]

        # SCENARIUSZ 1: Próba zapisu 12 osób (Sala mieści tylko 10 osób)
        t1_start = datetime.strptime('2026-07-01 09:00', '%Y-%m-%d %H:%M')
        t1_koniec = datetime.strptime('2026-07-01 11:00', '%Y-%m-%d %H:%M')

        wynik_pojemnosc = weryfikuj_i_filtruj_salki(lista_salek, lista_rezerwacji, 12, t1_start, t1_koniec)
        # Oczekujemy, że salka zostanie odrzucona (lista pusta)
        self.assertEqual(len(wynik_pojemnosc), 0, "Błąd: Algorytm przepuścił zbyt dużą liczbę osób!")

        # SCENARIUSZ 2: Próba rezerwacji w godzinach 13:00 - 15:00 dla 5 osób (Kolizja ze slotem 12:00-14:00)
        t2_start = datetime.strptime('2026-07-01 13:00', '%Y-%m-%d %H:%M')
        t2_koniec = datetime.strptime('2026-07-01 15:00', '%Y-%m-%d %H:%M')

        wynik_kolizja = weryfikuj_i_filtruj_salki(lista_salek, lista_rezerwacji, 5, t2_start, t2_koniec)
        # Oczekujemy, że salka zostanie odrzucona z powodu nakładania się przedziałów (lista pusta)
        self.assertEqual(len(wynik_kolizja), 0, "Błąd: Algorytm nie wykrył kolizji czasowej!")

        # SCENARIUSZ 3 (Dodatkowy "Happy Path"): Wolny termin, odpowiednia wielkość
        t3_start = datetime.strptime('2026-07-01 15:00', '%Y-%m-%d %H:%M')
        t3_koniec = datetime.strptime('2026-07-01 16:00', '%Y-%m-%d %H:%M')

        wynik_poprawny = weryfikuj_i_filtruj_salki(lista_salek, lista_rezerwacji, 5, t3_start, t3_koniec)
        self.assertEqual(len(wynik_poprawny), 1)
        self.assertEqual(wynik_poprawny[0].nazwa, 'Salka Kameralna')


if __name__ == '__main__':
    unittest.main()