"""Build the A.S.S. VGUI library against the installed L4D2 main menu."""
import argparse
import hashlib
import unicodedata
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from build_clip import WORLD_SPRAY_EDGE, write_vtf
from spray_catalog import Package, installed_catalog, read_catalog


ROOT = Path(__file__).resolve().parent
UI = Path("resource/ui/l4d360ui")
STOCK_MENU = UI / "mainmenu.res"
LIBRARY = UI / "audiovideo.res"
RADIAL_RESOURCE = Path("resource/ui/radialmenu.res")
PRESETS = (
    ("both", "Fija izquierda / video derecha", "Fijo", "Animado"),
    ("swap", "Video izquierda / fija derecha", "Animado", "Fijo"),
    ("still", "Solo imagen fija", "Fijo", None),
    ("video", "Solo video", None, "Animado"),
)
SPRAYS = {
    "Fijo": ("Imagen fija", "!astolfofijo", "imagen_fija"),
    "Animado": ("Ola ola pasa pasa funk", "!astolfoanimado", "ola_ola"),
}
DIRECTIONS = ("North", "NorthEast", "East", "SouthEast", "South", "SouthWest", "West", "NorthWest")
SLOT_POSITIONS = ((0, -95), (102, -68), (144, 0), (102, 68),
                  (0, 95), (-102, 68), (-144, 0), (-102, -68))
RADIAL_POSITIONS = ((0, -70), (67, -40), (74, 0), (67, 40),
                    (0, 70), (-67, 40), (-74, 0), (-67, -40))
RADIAL_ICON_SIZE = 36
CATALOG_COLUMNS = 3
PAGE_SIZE = CATALOG_COLUMNS * 2
MARKER = '    // A.S.S. equipped wheels'
ADDON_VERSION = 24
WHEEL_BIND = "+ass_wheel"
PLACE_BIND = "ass_place"
CONTROL_PANEL = UI / "astolfo_controls.res"
CONTROL_ACTIONS = (
    ("ass_place", "spray", "p"),
    ("ass_place_fijo", "spray", "f"),
    ("ass_place_animado", "spray", "v"),
    ("ass_fijo", "slot", "f"),
    ("ass_animado", "slot", "v"),
    *((f"ass_slot{number}", "slot", str(number)) for number in range(1, 9)),
)
CATALOG_WIDTH = 414
CATALOG_HEIGHT = 300
CATALOG_VIEW_WIDTH = 420
CATALOG_VIEW_HEIGHT = 410
CATALOG_TOP = 92


def panel(name, control, **settings):
    values = dict(ControlName=control, fieldName=name, **settings)
    return '    "' + name + '"\n    {\n' + "".join(
        f'        "{key}" "{value}"\n' for key, value in values.items()
    ) + "    }\n"


def append_controls(resource, controls):
    end = resource.rfind("}")
    if end < 0 or resource[end + 1:].strip():
        raise ValueError("Expected a VGUI resource with a closing brace")
    return resource[:end] + controls + "}\n"


def flyout(name, resource, width, height, initial_focus):
    return panel(name, "FlyoutMenu", visible=0, wide=width, tall=height, zpos=500,
                 usetitlesafe=0, paintbackground=0, paintborder=0,
                 StandalonePositioning=1, InitialFocus=initial_focus,
                 ResourceFile=resource.as_posix())


def patch_main_menu(menu):
    # Make a space below Add-ons and preserve keyboard/controller navigation.
    changes = {
        "BtnAddons": {"navDown": ("BtnExtras", "BtnAstolfoLibrary")},
        "BtnExtras": {"ypos": ("315", "335"), "navUp": ("BtnAddons", "BtnAstolfoLibrary")},
        "IconBlogPost": {"ypos": ("335", "355")},
        "BtnBlogPost": {"ypos": ("335", "355")},
        "BtnQuit": {"ypos": ("355", "375")},
    }
    for name, fields in changes.items():
        pattern = rf'(?m)^([ \t]*"{name}"[^\n]*\n[ \t]*\{{.*?^[ \t]*\}})'
        match = re.search(pattern, menu, re.S)
        if match is None:
            raise ValueError(f"Missing main menu control: {name}")
        control = match.group()
        for key, (old, new) in fields.items():
            control, count = re.subn(rf'("{key}"\s+"){old}(")', rf'\g<1>{new}\2', control)
            if count != 1:
                raise ValueError(f"Unexpected main menu value: {name}.{key}")
        menu = menu[:match.start()] + control + menu[match.end():]

    button = panel("BtnAstolfoLibrary", "L4D360HybridButton", xpos=100, ypos=315,
                   wide=180, tall=20, visible=1, enabled=1, ActivationType=1,
                   navUp="BtnAddons", navDown="BtnExtras", labelText="Biblioteca A.S.S.",
                   style="MainMenuButton", allcaps=1, command="AudioVideo")
    return append_controls(menu, button)


def hide_stock_settings(stock):
    # AudioVideo owns a window and keeps references to its built-in controls.
    def hide(match):
        name = match.group(1)
        if name == "AudioVideo":
            return re.sub(r'(?m)^\t\t"tall"[^\n]*\n', '', match.group()).replace(
                '\n\t{\n', '\n\t{\n\t\t"tall" "f0"\n', 1)
        control = re.sub(r'(?m)^\t\t"(?:xpos|ypos|visible|enabled)"[^\n]*\n', "", match.group())
        return control.replace(
            "\n\t{\n", '\n\t{\n\t\t"xpos" "-2000"\n\t\t"ypos" "-2000"\n'
            '\t\t"visible" "0"\n\t\t"enabled" "0"\n', 1)

    return re.sub(r'^\t"([^"]+)"[^\n]*\n\t\{.*?^\t\}', hide, stock, flags=re.M | re.S)


def background_panel(name, x, y, width, height, color, layer=-1):
    return panel(name, "EditablePanel", xpos=x, ypos=y, wide=width, tall=height,
                 zpos=layer, visible=1, mouseinputenabled=0, paintbackground=1,
                 PaintBackgroundType=0, bgcolor_override=color)


def window_label(name, text, x, y, width, font="DefaultMedium", color="240 240 240 255",
                 layer=0, alignment="west"):
    return panel(name, "Label", xpos=x, ypos=y, wide=width, tall=22, zpos=layer, visible=1,
                 labelText=text, Font=font, fgcolor_override=color, textAlignment=alignment,
                 mouseinputenabled=0, usetitlesafe=0)


def window_button(name, label, command, x, y, width, up, down, tab, footer=False,
                  height=21, **settings):
    common = dict(xpos=x, ypos=y, wide=width, tall=height,
                  visible=1, enabled=1, tabPosition=tab, ActivationType=1,
                  labelText=label, navUp=up, navDown=down, command=command,
                  usetitlesafe=0, **settings)
    if footer:
        return panel(name, "L4D360HybridButton", **common, style="MainMenuSmallButton",
                     allcaps=1, tooltiptext="#L4D360UI_Tooltip_Back")
    return panel(name, "L4D360HybridButton", **common, style="DefaultButton")


def ui_text(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", errors="ignore").decode()
    text = "".join(char for char in text if 32 <= ord(char) < 127 and char not in '"\\')
    return text.strip().lstrip("#")[:48] or "Spray"


def preview_key(spray_id):
    return hashlib.sha256(spray_id.encode()).hexdigest()[:20]


def catalog_path(slot, page):
    return UI / f"astolfo_catalog_{slot}_{page}.res"


def catalog_name(slot, page):
    return f"FlmASS_{slot}_{page}"


def page_position(x, y):
    return f"c{x - CATALOG_WIDTH // 2:+}", f"c{y - CATALOG_HEIGHT // 2 + 32:+}"


def catalog_position(x, y):
    return x + (CATALOG_VIEW_WIDTH - CATALOG_WIDTH) // 2, y + CATALOG_TOP


def page_backdrop():
    # The native flyout paints an accent at its own edges when it opens.
    # Cover its bounds as well as the wheel underneath with the page surface.
    return background_panel("PageBackdrop", 0, 0, "f0", "f0", "20 21 18 255", -4)


def choice_control(name, slot, frame, upper, x, y, width, height, tab):
    # The native slider writes a ConVar directly. Its progress bar is wider
    # than the clickable panel, so each panel exposes just one integer band.
    card = panel(name, "EditablePanel", xpos=x, ypos=y, wide=width, tall=height,
                 zpos=3, visible=1, enabled=1, usetitlesafe=0, tabPosition=tab)
    # SliderControl right-aligns PrgValue on load. Clipping its leftmost band
    # at the card boundary gives each card its own value range.
    control = panel("SprayChoice", "SliderControl", xpos=0, ypos=0,
                    wide=(upper - frame) * width, tall=height, visible=1, enabled=1, usetitlesafe=0,
                    minValue=0, maxValue=upper, stepSize=1, conCommand=f"ass_icon_{slot}")
    progress = panel("PrgValue", "ContinuousProgressBar", xpos=-frame * width, ypos=0,
                     wide=upper * width, tall=height, visible=1, paintbackground=0,
                     paintborder=0, mouseinputenabled=0, alpha=0, bgcolor_override="0 0 0 0",
                     fgcolor_override="0 0 0 0", proportionalToParent=1)
    hidden = panel("BtnDropButton", "L4D360HybridButton", xpos=0, ypos=0, wide=width,
                   tall=height, visible=0, enabled=0, labelText="", command="",
                   proportionalToParent=1)
    hidden += panel("LblSliderText", "Label", visible=0, labelText="")
    hidden += panel("PnlDefaultMark", "Panel", wide=0, tall=0, visible=0, paintbackground=0)
    return append_controls(card, append_controls(control, progress + hidden))


def catalog_page(slot, page, catalog):
    entries = catalog[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    page_count = max(1, (len(catalog) + PAGE_SIZE - 1) // PAGE_SIZE)
    controls = page_backdrop()
    controls += window_label("CatalogTitle", "SPRAYS", *catalog_position(21, 6), 240,
                             font="DefaultLarge", layer=1)
    controls += window_label("CatalogSlot", f"ESPACIO {slot}", *catalog_position(289, 6), 104,
                             font="DefaultMedium", color="199 194 177 255", layer=1,
                             alignment="east")
    controls += background_panel("HeadingRule", *catalog_position(21, 35), 372, 1,
                                 "111 106 91 255", 1)
    if page_count > 1:
        controls += window_label("Page", f"{page + 1}/{page_count}", *catalog_position(181, 260), 52,
                                 font="DefaultVerySmall", color="MediumGray", layer=1,
                                 alignment="center")
    columns = min(len(entries), CATALOG_COLUMNS)
    single_row = len(entries) <= CATALOG_COLUMNS
    card_width = 150 if single_row and columns <= 2 else 118
    card_height = 148 if single_row else 96
    thumbnail_size = 108 if single_row else 68
    gap = 12
    grid_left = (CATALOG_WIDTH - (columns * card_width + (columns - 1) * gap)) // 2
    for index, (spray_id, (label, thumbnail, _)) in enumerate(entries):
        x = grid_left + index % CATALOG_COLUMNS * (card_width + gap)
        y = 64 if single_row else 44 + index // CATALOG_COLUMNS * 103
        controls += background_panel(f"CardSurface_{index}", *catalog_position(x, y),
                                     card_width, card_height, "39 40 34 255", -3)
        controls += background_panel(f"CardEdge_{index}", *catalog_position(x + 1, y + 1),
                                     card_width - 2, 1, "107 102 87 255", -2)
        inset = (card_width - thumbnail_size) // 2
        if thumbnail is not None:
            art_x, art_y = catalog_position(x + inset, y + 8)
            controls += panel(f"Art_{index}", "ImagePanel", xpos=art_x, ypos=art_y,
                              wide=thumbnail_size, tall=thumbnail_size, zpos=2,
                              visible=1, mouseinputenabled=0,
                              scaleImage=1, usetitlesafe=0,
                              image="astolfo_library/" + preview_key(spray_id))
        controls += window_label(f"CardLabel_{index}", ui_text(label),
                                 *catalog_position(x + 4, y + card_height - 23), card_width - 8,
                                 "DefaultVerySmall", layer=2, alignment="center")
        frame = page * PAGE_SIZE + index + 2
        controls += choice_control(f"Pick_{index}", slot, frame, len(catalog) + 2,
                                   *catalog_position(x, y), card_width, card_height, index + 1)
    if not entries:
        controls += window_label("Empty", "No hay paquetes A.S.S. activos.",
                                 *catalog_position(21, 64), 350, layer=1)
    controls += background_panel("FooterRule", *catalog_position(21, 249), 372, 1,
                                 "111 106 91 255", 1)
    controls += window_label("ClearLabel", "DEJAR VACIO", *catalog_position(21, 258), 105, layer=1)
    controls += choice_control("Clear", slot, 1, len(catalog) + 2,
                               *catalog_position(21, 258), 105, 21, 13)
    # DropDownMenu copies the chosen button label onto the wheel slot.
    # Paint navigation labels separately so returning keeps the slot image clean.
    controls += window_label("ReturnLabel", "VOLVER", *catalog_position(337, 258), 56, layer=1)
    controls += window_button("Return", "", "ASSReturn",
                              *catalog_position(337, 258), 56, "Clear", "Clear", 14,
                              footer=True, zpos=2)
    if page > 0:
        controls += window_label("PreviousLabel", "ANTERIOR", *catalog_position(124, 258),
                                 72, layer=1)
        controls += window_button("Previous", "", catalog_name(slot, page - 1),
                                  *catalog_position(124, 258), 72, "Clear", "Clear", 15, zpos=2)
    if page + 1 < page_count:
        controls += window_label("NextLabel", "SIGUIENTE", *catalog_position(223, 258),
                                 72, layer=1)
        controls += window_button("Next", "", catalog_name(slot, page + 1),
                                  *catalog_position(223, 258), 72, "Clear", "Clear", 16, zpos=2)
    return f'"{catalog_path(slot, page).as_posix()}"\n{{\n{controls}}}\n'


def read_wheel(path):
    # The game terminates VScript save files with a NUL byte.
    values = path.read_text(encoding="utf-8-sig").removesuffix("\0").splitlines()
    if len(values) != len(DIRECTIONS):
        raise ValueError(f"{path.name} must contain one spray ID per slot")
    return values


def library_resource(stock, catalog):
    center_x = CATALOG_WIDTH // 2
    center_y = 150
    controls = background_panel("HeaderEdge", 0, 32, "f0", 38, "12 12 12 255", 3)
    controls += window_label("LibraryTitle", "BIBLIOTECA A.S.S.", *page_position(14, 9), 350,
                             font="DefaultLarge")
    controls += window_label("Center", "A.S.S.", *page_position(center_x - 36, center_y - 11), 72, font="DefaultLarge",
                             alignment="center")
    for slot, (dx, dy) in enumerate(SLOT_POSITIONS, start=1):
        x, y = center_x + dx, center_y + dy
        name = f"Slot_{slot}"
        up, down = f"Slot_{(slot - 2) % 8 + 1}", f"Slot_{slot % 8 + 1}"
        art_x, art_y = page_position(x - 24, y - 24)
        controls += panel(f"SlotArt_{slot}", "ImagePanel",
                          xpos=art_x, ypos=art_y, wide=48, tall=48, zpos=1,
                          visible=1, mouseinputenabled=0, scaleImage=1, usetitlesafe=0,
                          image=f"astolfo_library/slot_{slot}")
        left, top = page_position(x - 29, y - 29)
        dropdown = panel(name, "DropDownMenu", xpos=left, ypos=top, wide=58, tall=58,
                         zpos=2, visible=1, enabled=1, command=catalog_name(slot, 0),
                         navUp=up, navDown=down, tabPosition=slot, noblindnavigation=1)
        # Require the press to start on the slot. A release from the open
        # catalog may reach the wheel when the flyout loses mouse capture.
        button = panel("BtnDropButton", "L4D360HybridButton", xpos=0, ypos=0,
                       wide=58, tall=58, wideatopen=216, style="DropDownButton",
                       labelText="", visible=1, enabled=1, ActivationType=0,
                       proportionalToParent=1, command=catalog_name(slot, 0))
        button = button.replace('"wideatopen" "216"',
                                '"wideatopen" "216" [$WIN32WIDE]\n        "wideatopen" "110" [!$WIN32WIDE]')
        controls += append_controls(dropdown, button)
        page_count = max(1, (len(catalog) + PAGE_SIZE - 1) // PAGE_SIZE)
        for page in range(page_count):
            controls += flyout(catalog_name(slot, page), catalog_path(slot, page),
                               CATALOG_VIEW_WIDTH, CATALOG_VIEW_HEIGHT, "Return")
    back_x, back_y = page_position(14, 270)
    controls += panel("LibraryBackArrow", "ImagePanel", xpos=back_x, ypos=back_y,
                      wide=15, tall=15, visible=1, mouseinputenabled=0,
                      scaleImage=1, image="icon_button_arrow_left")
    # AudioVideo restores the previous frame through its Back key handler.
    # The generic Close command leaves the main menu hidden.
    controls += window_label("LibraryBackHint", "Esc para volver",
                             *page_position(31, 270), 135)
    controls_x, controls_y = page_position(276, 267)
    menu = panel("Controls", "DropDownMenu", xpos=controls_x, ypos=controls_y, wide=132,
                 tall=21, visible=1, enabled=1, command="FlmASS_Controls",
                 navUp="Slot_8", navDown="Slot_1", tabPosition=9, noblindnavigation=1)
    trigger = panel("BtnDropButton", "L4D360HybridButton", xpos=0, ypos=0, wide=132,
                    tall=21, wideatopen=132, style="DropDownButton", labelText="Configurar teclas",
                    visible=1, enabled=1, ActivationType=0, proportionalToParent=1,
                    command="FlmASS_Controls")
    controls += append_controls(menu, trigger)
    controls += flyout("FlmASS_Controls", CONTROL_PANEL, CATALOG_VIEW_WIDTH,
                       CATALOG_VIEW_HEIGHT, "Return")
    return append_controls(hide_stock_settings(stock), controls)


def control_page():
    controls = page_backdrop()
    controls += window_label("Title", "CONFIGURAR TECLAS", *catalog_position(21, 7), 370,
                             font="DefaultLarge", layer=1)
    controls += background_panel("Rule", *catalog_position(21, 35), 372, 1, "80 80 74 255", 1)
    for name, text, y in (
        ("Path", "Opciones > Teclado/raton > Editar teclas/botones", 52),
        ("Section", "Busca BIBLIOTECA A.S.S. en la lista.", 81),
        ("Wheel", "A.S.S. - Abrir rueda", 114),
        ("Place", "A.S.S. - Colocar spray", 136),
        ("Apply", "Selecciona una accion, pulsa Editar y elige la tecla.", 176),
        ("Hint", "Colocar el spray no publica el comando en el chat.", 200),
    ):
        controls += window_label(name, text, *catalog_position(21, y), 370, layer=1)
    controls += window_label("ReturnLabel", "VOLVER", *catalog_position(337, 258), 56, layer=1)
    controls += window_button("Return", "", "ASSReturn",
                              *catalog_position(337, 258), 56, "Return", "Return", 1, zpos=2,
                              defaultBgColor_override="0 0 0 0")
    return f'"{CONTROL_PANEL.as_posix()}"\n{{\n{controls}}}\n'


def slot_wheel():
    controls = """    "AstolfoSlots,Survivor,Alive"
    {
        "Center"
        {
            "command" "ass_place"
            "text" "Colocar spray"
        }
"""
    for slot, direction in enumerate(DIRECTIONS, start=1):
        # A nonempty label keeps the native wedge selectable. Its visible
        # caption comes from the numbered tile or spray thumbnail.
        controls += (f'        "{direction}"\n        {{\n'
                     f'            "command" "ass_slot{slot}"\n'
                     '            "text" " "\n        }\n')
    return controls + "    }\n"


def radial_resource(game):
    stock = None
    for folder in ("update", "left4dead2"):
        archive = Package(game / folder / "pak01_dir.vpk")
        key = RADIAL_RESOURCE.as_posix()
        if key in archive.entries:
            stock = archive.read(key, 128 * 1024).decode("utf-8-sig").replace("\r", "")
            break
    if stock is None:
        raise ValueError("No se encontró el recurso original de la rueda de Left 4 Dead 2.")

    half = RADIAL_ICON_SIZE // 2
    controls = "".join(
        panel(f"AstolfoRadialSlot{slot}", "ImagePanel", xpos=f"c{x - half:+d}",
              ypos=f"c{y - half:+d}", wide=RADIAL_ICON_SIZE, tall=RADIAL_ICON_SIZE,
              zpos=10, visible=1, enabled=1, mouseinputenabled=0, scaleImage=1,
              image=f"astolfo_library/radial_{slot}")
        for slot, (x, y) in enumerate(RADIAL_POSITIONS, 1)
    )
    return append_controls(stock, controls)


def write_radial_icon(previews, slot, frames):
    # Frame 0 is transparent for the stock wheels. Other frames mirror the Library.
    texture = f"radial_{slot}"
    write_vtf(previews / f"{texture}.vtf", [bytes(len(frames[0])), *frames], 64, alpha=True)
    (previews / f"{texture}.vmt").write_text(
        f'''"UnlitGeneric"
{{
    "$basetexture" "vgui/astolfo_library/{texture}"
    "$frame" "0"
    "$ignorez" "1"
    "$translucent" "1"
    "$alpha" "0"
    "$vertexcolor" "1"
    "$vertexalpha" "1"
    "$ass_slot" "0"
    "$ass_shifted" "0"
    "$ass_hold" "0"
    "$ass_one" "1"
    "Proxies"
    {{
        "ConVar" {{ "convar" "ass_icon_{slot}" "resultVar" "$ass_slot" }}
        "ConVar" {{ "convar" "ass_wheel_peek" "resultVar" "$ass_hold" }}
        "ConVar" {{ "convar" "ass_wheel_peek" "resultVar" "$alpha" }}
        "Add" {{ "srcVar1" "$ass_slot" "srcVar2" "$ass_one" "resultVar" "$ass_shifted" }}
        "Multiply" {{ "srcVar1" "$ass_shifted" "srcVar2" "$ass_hold" "resultVar" "$frame" }}
    }}
}}
''', encoding="ascii")


def wheel(key, left, right):
    place = {"still": "ass_place_fijo", "video": "ass_place_animado"}
    entries = [("Center", "Colocar spray", place.get(key, "ass_place"))]
    for direction, spray in (("West", left), ("East", right)):
        if spray:
            label, _, _ = SPRAYS[spray]
            entries.append((direction, label, "ass_fijo" if spray == "Fijo" else "ass_animado"))
    contents = "".join(
        f'        "{direction}"\n        {{\n            "command" "{command}"\n'
        f'            "text" "{label}"\n        }}\n'
        for direction, label, command in entries
    )
    return f'    "AstolfoWheel_{key},Survivor,Alive"\n    {{\n{contents}    }}\n'


def build_library(game, packages=(), wheel_file=None, *, root=ROOT, include_unlisted=False,
                  standalone=False):
    game = game.resolve()
    vpk = game / "bin/vpk.exe"
    output = root / "AstolfoSpraysSystem"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with TemporaryDirectory(dir=root) as work:
        work = Path(work)
        (work / UI).mkdir(parents=True)
        subprocess.run([str(vpk), "x", str(game / "update/pak01_dir.vpk"), STOCK_MENU.as_posix()],
                       cwd=work, check=True, stdout=subprocess.DEVNULL, creationflags=flags)
        subprocess.run([str(vpk), "x", str(game / "left4dead2/pak01_dir.vpk"), LIBRARY.as_posix()],
                       cwd=work, check=True, stdout=subprocess.DEVNULL, creationflags=flags)
        stock = (work / STOCK_MENU).read_text(encoding="utf-8-sig")
        stock_frame = (work / LIBRARY).read_text(encoding="utf-8-sig")
    catalog = (read_catalog(packages) if standalone else
               installed_catalog(game, packages, include_unlisted=include_unlisted))
    menu = patch_main_menu(stock)
    wheel_files = [] if standalone else list((game / "left4dead2/ems").glob("astolfo_wheel_*.txt"))
    if wheel_file is None and len(wheel_files) == 1:
        wheel_file = wheel_files[0]
    if wheel_file is None and len(wheel_files) > 1:
        print("Multiple saved wheels found. Use --wheel to select the profile to display.")
    equipped = read_wheel(wheel_file) if wheel_file else None
    library = library_resource(stock_frame, catalog)
    page_count = max(1, (len(catalog) + PAGE_SIZE - 1) // PAGE_SIZE)
    (output / UI).mkdir(parents=True, exist_ok=True)
    (output / STOCK_MENU).write_text(menu, encoding="utf-8")
    (output / LIBRARY).write_text(library, encoding="utf-8")
    (output / CONTROL_PANEL).write_text(control_page(), encoding="ascii")
    (output / RADIAL_RESOURCE).write_text(radial_resource(game), encoding="ascii")
    keyboard = output / "scripts/kb_act.lst"
    stock_keyboard = game / "left4dead2/scripts/kb_act.lst"
    original = (stock_keyboard if stock_keyboard.is_file() else keyboard).read_bytes()
    marker = b"// Fin BIBLIOTECA A.S.S.\n"
    bindings = (
        b'// BIBLIOTECA A.S.S.\n"blank" "=========================="\n'
        b'"blank" "BIBLIOTECA A.S.S."\n"blank" "=========================="\n'
        + f'"{WHEEL_BIND}" "A.S.S. - Abrir rueda"\n'
          f'"{PLACE_BIND}" "A.S.S. - Colocar spray"\n'.encode("ascii")
    )
    if original.startswith(b"// BIBLIOTECA A.S.S.\n") and marker in original:
        original = original.split(marker, 1)[1]
    keyboard.write_bytes(bindings + marker + original)

    for name in ("astolfo_library.res", *(f"astolfo_library_{key}.res" for key, _, _, _ in PRESETS)):
        (output / UI / name).unlink(missing_ok=True)

    previews = output / "materials/vgui/astolfo_library"
    previews.mkdir(parents=True, exist_ok=True)
    for stale in previews.glob("*.*"):
        if stale.suffix in (".vtf", ".vmt"):
            stale.unlink()
    for spray_id, (_, thumbnail, _) in catalog:
        if thumbnail is None:
            continue
        key = preview_key(spray_id)
        image = thumbnail.resize((128, 128), Image.Resampling.LANCZOS)
        write_vtf(previews / (key + ".vtf"), [image.tobytes()], 128)
        (previews / (key + ".vmt")).write_text(
            f'"UnlitGeneric"\n{{\n    "$basetexture" "vgui/astolfo_library/{key}"\n'
            '    "$ignorez" "1"\n    "$nofog" "1"\n    "$vertexcolor" "1"\n'
            '    "$vertexalpha" "1"\n}\n', encoding="ascii")

    for stale in (output / UI).glob("astolfo_catalog_*_*.res"):
        stale.unlink()
    for stale in (output / "cfg/astolfo_slots").glob("s[1-8]_*.cfg"):
        stale.unlink()
    preview_frames = {spray_id: index for index, (spray_id, _) in enumerate(catalog, 2)}
    frames = [thumbnail.resize((64, 64), Image.Resampling.LANCZOS).tobytes()
              if thumbnail is not None else None for _, (_, thumbnail, _) in catalog]
    defaults = equipped if equipped is not None else ["-"] * len(DIRECTIONS)
    init_commands = [
        'setinfo ass_wheel_peek 0',
        'alias "+ass_wheel" "setinfo ass_wheel_peek 1; +mouse_menu AstolfoSlots"',
        'alias "-ass_wheel" "-mouse_menu AstolfoSlots; setinfo ass_wheel_peek 0"',
        'setinfo ass_req_spray 0',
        'setinfo ass_req_slot 0',
    ]
    # Change the userinfo value even when the player repeats the same action.
    for name, channel, code in CONTROL_ACTIONS:
        init_commands.extend((
            f'alias "{name}" "{name}_a"',
            f'alias "{name}_a" "setinfo ass_req_{channel} {code}a; alias {name} {name}_b"',
            f'alias "{name}_b" "setinfo ass_req_{channel} {code}b; alias {name} {name}_a"',
        ))
    for slot in range(1, 9):
        icon = Image.new("RGBA", (64, 64), "#272824")
        draw = ImageDraw.Draw(icon)
        draw.rectangle((1, 1, 62, 62), outline="#676355", width=2)
        draw.text((32, 32), str(slot), fill="#e7e5dc", anchor="mm", font_size=34)
        texture = f"slot_{slot}"
        number = icon.tobytes()
        slot_frames = [number, number, *(image or number for image in frames)]
        write_vtf(previews / (texture + ".vtf"), slot_frames, 64)
        write_radial_icon(previews, slot, slot_frames)
        default_frame = preview_frames.get(defaults[slot - 1], 0)
        init_commands.append(f"setinfo ass_icon_{slot} {default_frame}")
        (previews / (texture + ".vmt")).write_text(
            f'"UnlitGeneric"\n{{\n    "$basetexture" "vgui/astolfo_library/{texture}"\n'
            f'    "$frame" "{default_frame}"\n    "$ignorez" "1"\n'
            '    "$vertexcolor" "1"\n    "$vertexalpha" "1"\n'
            '    "Proxies"\n    {\n        "ConVar"\n        {\n'
            f'            "convar" "ass_icon_{slot}"\n'
            '            "resultVar" "$frame"\n        }\n    }\n}\n',
            encoding="ascii")
        for page in range(page_count):
            (output / catalog_path(slot, page)).write_text(catalog_page(slot, page, catalog),
                                                          encoding="ascii")

    # Source exec did not resolve these files inside the addon archive.
    # This bootstrap is installed loose so it runs before VGUI loads the previews.
    (root / "astolfo_preview_init.cfg").write_text(
        "// Run at game startup before opening Biblioteca A.S.S.\n"
        + "\n".join((*init_commands, f'echo "[A.S.S.] Inicio v{ADDON_VERSION}"'))
        + "\n", encoding="ascii")

    index = ", ".join(f'"{spray_id}"' for spray_id in ("-", "-", *(spray_id for spray_id, _ in catalog)))
    scales = ", ".join(f'["{spray_id}"] = {WORLD_SPRAY_EDGE / edge:.9f}'
                       for spray_id, (_, _, edge) in catalog if edge)
    (output / "scripts/vscripts/astolfo_catalog_index.nut").write_text(
        f"::AstolfoCatalogIndex <- [{index}]\n::AstolfoCatalogScales <- {{ {scales} }}\n",
        encoding="ascii")

    radial = output / "scripts/radialmenu.txt"
    existing = radial.read_text(encoding="ascii")
    if MARKER in existing:
        existing = existing.split(MARKER, 1)[0] + "}\n"
    controls = MARKER + "\n" + "".join(wheel(key, left, right) for key, _, left, right in PRESETS)
    radial.write_text(append_controls(existing, controls + slot_wheel()), encoding="ascii")

    configs = output / "cfg/astolfo_library"
    configs.mkdir(parents=True, exist_ok=True)
    for key, label, _, _ in PRESETS:
        (configs / (key + ".cfg")).write_text(
            f'bind "F7" "+mouse_menu AstolfoWheel_{key}"\n'
            f'host_writeconfig\necho "[A.S.S.] {label}"\n', encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Left 4 Dead 2 install directory")
    parser.add_argument("--package", type=Path, action="append", default=[],
                        help="include an additional VPK when building the catalog")
    parser.add_argument("--wheel", type=Path, help="saved astolfo_wheel file to display in the menu")
    args = parser.parse_args()
    build_library(args.game, args.package, args.wheel)


if __name__ == "__main__":
    main()
