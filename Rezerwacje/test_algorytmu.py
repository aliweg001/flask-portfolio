import unittest
# Importujemy funkcję wyszukiwania miejsc z naszego pliku app.py
from app import znajdz_obok

class TestAlgorytmuMiejsc(unittest.TestCase):

    def test_sukces_pusta_sala(self):
        """Test sprawdza, czy w pustej sali algorytm poprawnie znajdzie 3 miejsca obok siebie"""
        zajete_miejsca = []
        wynik = znajdz_obok(zajete_miejsca, 3)
        # Oczekujemy pierwszych trzech miejsc w pierwszym rzędzie
        self.assertEqual(wynik, ['1-1', '1-2', '1-3'])

    def test_sukces_gdy_poczatek_rzedu_zajety(self):
        """Test sprawdza, czy algorytm ominie zajęte fotele i znajdzie wolne dalej w tym samym rzędzie"""
        zajete_miejsca = ['1-1', '1-2']
        wynik = znajdz_obok(zajete_miejsca, 3)
        # Powinno znaleźć miejsca od 3 do 5 w rzędzie 1
        self.assertEqual(wynik, ['1-3', '1-4', '1-5'])

    def test_brak_miejsc_obok_siebie(self):
        """Test sprawdza, czy algorytm poprawnie zwróci pustą listę, gdy nie ma tylu miejsc obok siebie"""
        # "Szatkujemy" salę tak, żeby nigdzie nie było 3 wolnych foteli obok siebie
        zajete_miejsca = ['1-2', '1-4', '2-2', '2-4', '3-2', '3-4']
        wynik = znajdz_obok(zajete_miejsca, 3)
        # Oczekujemy pustej listy, bo nie ma wolnej trójki
        self.assertEqual(wynik, [])

if __name__ == '__main__':
    unittest.main()