"""Sheet-wall plate: does a wall built from upright side-by-side sheets mix colours like
the 0.08 mm layer bands do? Every tile has the same ribs, floor and cap; only the wall
construction changes. Labels read left to right with UP pointing away; -X is the left face."""
C, M, Y, K = 0, 1, 2, 3
PITCH = 3.0
SHEET = .42            # one 0.4 nozzle bead per sheet
RIB = 3 * SHEET        # 1.26 mm, the same for banded and sheet walls
WALL_LAYERS = 36       # 2.88 mm, as CS3 T5, the strongest printed shift
WARM = (Y, M, Y)
STEP = .08
# (kind, materials). band: bottom-to-top repeat per layer. sheet: left-to-right, every layer.
WALLS = [('band', (C, M, M)), ('sheet', (M, C, M)), ('sheet', (C, M, C)),
         ('band', (C, C, M)), ('sheet', (C, M, M)), ('sheet', (C, K, M)),
         ('band', (M,)), ('band', (C,)), ('sheet', (M, M, C))]


def populate(tile, label, box, base, width, length):
    locations = {}
    for i, (kind, mats) in enumerate(WALLS):
        col, row = i % 3, 2 - i // 3
        x, y = tile(col, row)
        name = f'T{i}'
        locations[name] = [x, y]
        label(col, row, name)
        for k, tool in enumerate(WARM):
            box(tool, x, y, width, length, base + k * STEP, STEP)
        for tooth in range(round(width / PITCH)):
            left = x + PITCH * tooth + (PITCH - RIB) / 2
            z0 = base + len(WARM) * STEP
            if kind == 'band':
                for k in range(WALL_LAYERS):
                    box(mats[k % len(mats)], left, y, RIB, length, z0 + k * STEP, STEP)
            else:
                for s, tool in enumerate(mats):
                    box(tool, left + s * SHEET, y, SHEET, length, z0, WALL_LAYERS * STEP)
            for k, tool in enumerate(WARM):
                box(tool, left, y, RIB, length, z0 + (WALL_LAYERS + k) * STEP, STEP)
    return locations
