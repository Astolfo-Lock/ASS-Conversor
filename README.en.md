# A.S.S. Converter v31.1 bilingual

[Documentación en español](README.md) | [Download the latest release](https://github.com/Astolfo-Lock/ASS-Conversor/releases/latest)

Convert videos into spray packages for Left 4 Dead 2. The bilingual A.S.S. base supports all compatible spray packages.

## Using the converter

1. Install Python 3.10 or later if necessary. Extract the converter ZIP into a writable folder.
2. Open `Crear_spray_A.S.S.cmd`. On first launch it creates a `.venv` folder inside the converter directory and automatically downloads PyQt6 and Pillow there. Later launches reuse those dependencies. Choose a video. The converter detects FFmpeg on your PATH or in the project folder. You can also select it under **Paths**, or allow the download when exporting.
3. Under **Preview**, select a start and end time in seconds or use **Mark start** and **Mark end** at the current playback position. Choose **End of video** to use the source duration.
4. Select the thumbnail using **Use current frame** or enter a time manually. **First frame** uses the beginning of the selected clip.
5. Choose **Export without audio** to omit WAV and sound cache data. External audio is trimmed to the same interval as the video and padded with silence when necessary.
6. Choose the default playback mode and click **Create VPK**. The files are saved in **Sprays exportados**. The converter estimates the package size based on the clip, resolution, FPS and audio.

## Texture compression

**Compress VTF** uses DXT1 for opaque animations and DXT5 for transparent animations at supported resolutions. Turn it off for RGBA8888. Compression preserves resolution, frame rate, audio and world size. Menu thumbnails use RGBA8888.

## Playback modes

- **Play once and remove spray** removes the video at the end.
- **Loop** restarts the video and its audio.
- **Play once and keep last frame** leaves the final image on the surface.

Each new spray includes the final frame regardless of its default mode. Players can change the mode afterwards in the library. Each player can replace their spray by placing another. Sprays are removed when the map or round changes or their owner leaves.

## Installing and using sprays

**Create VPK** exports the spray. **Create and install** also copies that same VPK to `left4dead2/addons` with the game closed. You can install the spray manually or subscribe to a compatible spray in Workshop.

Install the bilingual A.S.S. v31 or later base from Workshop. The converter creates only the spray VPK. Install the base separately. Let Workshop finish loading subscriptions before starting a local campaign. The library and controls initialize automatically on entering the campaign.

Return to the main menu, open **A.S.S. Library**, select a wheel slot and click a spray. The library supports up to 48 sprays in pages of four. Older packages without a VGUI thumbnail display a check mark in their wheel slot.

Click **Playback mode** on a spray card to choose how that individual spray plays. Choices are saved per spray and player when you return to a local campaign. In campaign, you can also enter these chat commands:

- `!assmenu` lists the active sprays. Use `!assmenu 2` for the second page.
- `!assselect 3` selects spray number 3.
- `!assassign 2 3` assigns spray 3 to wheel slot 2. Use `!assassign 2 0` for automatic assignment.
- `!assmode 1 loop`, `!assmode 1 once` or `!assmode 1 keep` changes the playback of spray 1.
- `!assspray` places the selected spray on the surface you are aiming at.
- `!reloadsprays` refreshes the library.
- `!reloadsprays keys` assigns F6 to place a spray and F7 to open the wheel, saving these bindings to the standard game configuration.

You can choose your own bindings under **Options → Keyboard/Mouse → Edit keys/buttons → A.S.S. Library**. The Spanish chat commands also work. A.S.S. does not require a custom startup CFG.

If a spray assigned to the wheel is removed, that slot falls back to automatic assignment while the spray is absent. Existing mode and wheel settings remain compatible with either language edition.

## Converter language

Use the language selector at the top of the converter. The program remembers your choice.

## Mod language in L4D2

The bilingual mod detects the client language when entering a campaign. Use `!asslang en`, `!asslang es` or `!asslang auto` to override or restore automatic language detection. Return to the library to see the changes.

With the v32 base, open **A.S.S. Library > Spray text** to show or hide selection and placement notifications. Run `!reloadsprays keys` once to update shortcuts from earlier versions.
