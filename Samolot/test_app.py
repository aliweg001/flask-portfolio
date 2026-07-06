import unittest
from app import znajdz_najtanszy_lot


class MockLot:
    def __init__(self, uid, skad, dokad, miejsca, cena):
        self.id = uid
        self.skad = skad
        self.dokad = dokad
        self.dostepne_miejsca = miejsca
        self.cena_bazowa = cena


class TestAlgorytmuLotniczego(unittest.TestCase):
    def test_wyszukiwania_najtanszego_lotu(self):
        """
        Zgodnie z wymaganiem, strumień musi przetworzyć 4 loty.
        Oczekujemy lotu do Paryża dla 2 osób.
        """
        baza_lotow = [
            MockLot(1, "Warszawa", "Londyn", 100, 150.0),  # Złe miasto docelowe
            MockLot(2, "Kraków", "Paryż", 50, 200.0),  # Złe miasto startowe
            MockLot(3, "Warszawa", "Paryż", 1, 100.0),  # Dobra trasa, ale tylko 1 miejsce (odrzucone)
            MockLot(4, "Warszawa", "Paryż", 5, 250.0)  # Dobra trasa, starczy miejsc (TEN POWINIEN WYGRAĆ)
        ]

        # Wywołanie bezpętlowego potoku dla 2 pasażerów na trasie Warszawa -> Paryż
        najlepszy_lot = znajdz_najtanszy_lot(baza_lotow, "Warszawa", "Paryż", 2)

        # Asercja sprawdzająca id odpowiedniego lotu
        self.assertIsNotNone(najlepszy_lot)
        self.assertEqual(najlepszy_lot.id, 4)
        self.assertEqual(najlepszy_lot.cena_bazowa, 250.0)


if __name__ == '__main__':
    unittest.main()