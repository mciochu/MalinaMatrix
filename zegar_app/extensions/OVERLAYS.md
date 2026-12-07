# Dynamiczne nakładki matrycy / hot reload

Po jednorazowym uruchomieniu nowej wersji zegar.service, nowe nakładki można dodawać i aktualizować bez restartu usługi. Nie dotyczy to sterowników SPI/I2C, konfiguracji sprzętu, usług sieciowych ani starych modułów tła.

1. Umieść zaufany lokalny plik Python w extensions/modules/<nazwa>.py (małe litery, cyfry, podkreślenia; pierwsza litera).
2. Dopisz nazwę, etykietę i tryby do extensions/overlays.json. Zapisuj plik atomowo. Nie dodawaj kodu niezaufanego.
3. Panel WWW sam wykrywa wpis. Odtwórz ładuje kod na żądanie; przy ponownym starcie zmieniony kod jest automatycznie ładowany. Przeładuj moduł wykonuje jawne przeładowanie bez odtwarzania.
4. Jeżeli moduł ma być opcjonalnie wyłączany, ustaw [modules] <nazwa> = false w zegar.conf. Bad Apple ma flagę live.
5. Kontrakt: create(settings) zwraca obiekt start(mode), stop(), status() -> dict, frame() -> PIL.Image w trybie 1, 64x8 lub None po zakończeniu. Metody muszą być szybkie, bez własnego sterownika SPI i bez blokującego I/O w frame(). Współbieżne status/frame/stop muszą być bezpieczne. Własne zależności importowane zwykłym importem pozostają w cache Pythona.
6. Zegar jest jedynym właścicielem matrycy. Lampka, aktywna wiadomość, test wyświetlacza i aktywny wizualizator mają pierwszeństwo i przerywają nakładkę. Przy błędnej klatce następuje powrót do zwykłego zegara. Tylko jedna nakładka jednocześnie.
7. GET /modules/overlays (katalog), GET /modules/overlays/<nazwa>, POST z JSON {"action":"start","mode":"dynamic"}, {"action":"stop"} lub {"action":"reload"}. Zachowany alias /bad-apple. Nie ma funkcji wgrywania ani wykonywania dowolnego kodu przez WWW. Rejestr i pliki modyfikuje administrator lokalnie.

Testy: ./scripts/check.sh.
