# Portrait orientation

Physical rotation clockwise 90° (right end of landscape matrix becomes bottom). Logical canvas 8×64; pre-rotate by 90° counterclockwise before the existing MAX7219 display call. No SPI or wiring change. Set [display] orientation = landscape (default), portrait_left or portrait_right through the WWW panel. Once the new core has been restarted, orientation changes are live. No accelerometer is used.

Landscape Bad Apple modes are independent of clock orientation. Select the portrait mode when the physical clock is vertical. It uses the left-oriented asset in portrait_left and the original right-oriented asset otherwise. The 6572 frames are precomputed in native 64×8 memory layout, rotated for the physical position. The logical image is an exact 7.5:60 crop mapped to 8:64 without stretching; source width necessarily cropped. The manual horizontal-animation Y priorities guide the new horizontal camera motion. All existing binary landscape assets are unchanged.

Portrait renderer: stacked HH/MM/optional SS, day/night, sensor readings, history bars, weather and precipitation, Wi-Fi, lamp, message effects, audio, legacy custom-screen tiles. Dedicated fixed portrait layout; landscape coordinate editor and landscape fonts/flip/info transition layout are unchanged. Vertical clock uses a compact fixed digit font; message fonts are honored within 8 px width. Custom screens preserve individual 8×8 tile orientation, but are not independently redesigned. No automatic physical rotation detection.


Tryb portrait_left stosuje obrót przeciwny do portrait_right. Panel pozwala wybrać obie strony. Pionowy Bad Apple automatycznie wybiera wstępnie obrócony plik portrait_left.bin w trybie obrotu w lewo. Wykres czujnika pokazuje przebieg na dole matrycy.

The normal boot configuration uses landscape. The optional portrait renderer is loaded only when selected and supports both directions on an eight-panel matrix.
