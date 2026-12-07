# Bad Apple!! on Malina Matrix

The player and offline converters are included. Provide your own copy of the source and generated frames. The original black-and-white animation is by あにら (Anira), based on Touhou Project.

Enable `bad_apple = true` under `[modules]` in `zegar.conf` after installing the assets in this directory.

| File | Display mode |
| --- | --- |
| `dynamic.bin` | Landscape 64×8 with directed framing |
| `classic.bin` | 8×8 classic region |
| `portrait.bin` | 8×64 with physical rotation to the right |
| `portrait_left.bin` | 8×64 with physical rotation to the left |

Each animation stores 64 bytes per frame, row-major, most significant bit first, at 30 frames per second. Portrait assets are already oriented for the 64×8 device buffer. Existing installations can reuse their local assets.

To render the directed landscape variant from the matching 6572-frame 4:3 video, install FFmpeg, Pillow, NumPy and SciPy on your workstation. Run this from the checkout root and copy the resulting `dynamic.bin` to this directory.

```sh
python3 zegar_app/scripts/convert_bad_apple_directed.py /path/to/source.mp4 \
  zegar_app/assets/bad_apple/direction.json /path/to/output
```

The remaining converters in `zegar_app/scripts/` are the original offline tools for the previous landscape, classic and portrait variants. Keep the conversions and any local source material outside the Raspberry Pi playback loop.
