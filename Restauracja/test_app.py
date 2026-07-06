import unittest

# Importujemy TYLKO same funkcje algorytmu z głównego pliku app.py
from app import sprawdz_czy_wolny, znajdz_optymalne_stoliki


class TestAlgorytmu(unittest.TestCase):
    # ----------------------------------------------------
    # PROSTE OBIEKTY UDAJĄCE BAZĘ DANYCH
    # (Dzięki nim nie musimy uruchamiać całej bazy i serwera do testów logiki)
    # ----------------------------------------------------
    class MockRezerwacja:
        def __init__(self, id_stolika, data_rezerwacji, czas_od, czas_do, status):
            self.id_stolika = id_stolika
            self.data_rezerwacji = data_rezerwacji
            self.czas_od = czas_od
            self.czas_do = czas_do
            self.status = status

    class MockStolik:
        def __init__(self, id, pojemnosc, czy_zajety=False):
            self.id = id
            self.pojemnosc = pojemnosc
            self.czy_zajety = czy_zajety

    # ----------------------------------------------------
    # WŁAŚCIWE TESTY
    # ----------------------------------------------------

    def test_sprawdz_czy_wolny_bez_kolizji(self):
        # Mamy w systemie jedną zatwierdzoną rezerwację w godzinach 18:00 - 20:00
        rezerwacje = [self.MockRezerwacja(1, "2026-07-01", "18:00", "20:00", "ZATWIERDZONA")]

        # Pytamy o czas od 20:30 do 22:00 - wynik powinien wynosić True (wolne)
        wynik = sprawdz_czy_wolny(1, "2026-07-01", "20:30", "22:00", rezerwacje)
        self.assertTrue(wynik)

    def test_sprawdz_czy_wolny_z_kolizja(self):
        # Ta sama rezerwacja w godzinach 18:00 - 20:00
        rezerwacje = [self.MockRezerwacja(1, "2026-07-01", "18:00", "20:00", "ZATWIERDZONA")]

        # Pytamy o czas 19:00 - 21:00 (środek innej rezerwacji) - wynik powinien wynosić False (zajęte)
        wynik = sprawdz_czy_wolny(1, "2026-07-01", "19:00", "21:00", rezerwacje)
        self.assertFalse(wynik)

    def test_znajdz_optymalne_stoliki(self):
        # Symulujemy dostępne stoliki
        stoliki = [
            self.MockStolik(id=1, pojemnosc=2),  # Za mały dla 4 osób
            self.MockStolik(id=2, pojemnosc=4),  # Idealnie dopasowany
            self.MockStolik(id=3, pojemnosc=6)  # Zmieści, ale jest za duży
        ]
        rezerwacje = []  # Brak istniejących rezerwacji, cały lokal wolny

        # Wywołujemy główny algorytm prosząc o miejsce dla 4 osób
        najlepsze = znajdz_optymalne_stoliki(stoliki, rezerwacje, 4, "2026-07-01", "18:00", "20:00")

        # Oczekujemy, że wybierze nam dokładnie 1 stolik i będzie to stolik nr 2
        self.assertEqual(len(najlepsze), 1)
        self.assertEqual(najlepsze[0].id, 2)


if __name__ == '__main__':
    unittest.main()