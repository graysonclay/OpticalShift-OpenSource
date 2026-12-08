"""CS3 labels read left-to-right with UP pointing away."""
# Top width (mm), vertical mixed-wall layer count. All pitches are 4 mm.
VARIANTS = [(w, n) for n in (24, 36) for w in (.8, 1.2, 1.6, 2.0)]
WARM = (2, 1, 2)
COOL = (0, 1, 1)
STEP = .08


def shaped_ribs(prism,x,y,base,width,shape,cap_recipe,wall_recipe):
    for tooth in range(round(width/shape.pitch)):
        center = x + (tooth+.5)*shape.pitch
        for k in range(shape.layers+3):
            bottom, top = shape.width(k)/2, shape.width(k+1)/2
            poly = [(-bottom,0),(bottom,0),(top,STEP),(-top,STEP)]
            tool = wall_recipe[k%3] if k<shape.layers else cap_recipe[k-shape.layers]
            prism(tool,poly,center,y,base+.24+k*STEP)


def populate(tile, label, box, prism, clip, base, width, length, candidates=None, shapes=None):
    locations = {}
    for i in range(16):
        col, row = i % 4, 3 - i // 4
        x, y = tile(col, row)
        name = f'T{i}'
        locations[name] = [x, y]
        label(col, row, name)

        def stack(start, span, z, recipe, layers):
            for k in range(layers):
                box(recipe[k % len(recipe)], start, y, span, length, z + k * STEP, STEP)

        if i == 8:  # Original CS2 T0 for direct comparison
            for tooth in range(6):
                for recipe, poly in (((2, 2, 1), [(0,0),(2,0),(2,1.92)]),
                                     (COOL, [(2,0),(4,0),(2,1.92)])):
                    for k in range(24):
                        cut = clip(clip(poly, k * STEP, True), (k+1)*STEP, False)
                        if len(cut) >= 3:
                            prism(recipe[k % 3], cut, x+4*tooth, y, base)
        elif i in (9, 10) or i >= 12:
            recipe = WARM if i == 9 else COOL if i == 10 else (i-12,)
            stack(x, width, base, recipe, 3)
        else:
            rib, layers = VARIANTS[i] if i < 8 else (.8, 24)
            pitch = 4
            if candidates and i < 8:
                pitch, rib, layers = candidates[i]
            if shapes and i < 8:
                shape = shapes[i]
                pitch, layers = shape.pitch, shape.layers
                stack(x, width, base, WARM, 3)
                shaped_ribs(prism,x,y,base,width,shape,WARM,COOL)
                continue
            stack(x, width, base, WARM, 3)
            for tooth in range(round(width/pitch)):
                left = x + pitch*tooth + (pitch-rib)/2
                stack(left, rib, base+.24, COOL if i < 8 else WARM, layers)
                stack(left, rib, base+.24+layers*STEP, WARM, 3)
    return locations
