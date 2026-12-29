"""Physical stock sizes and display finishes shared by the UI and the worker."""

# Base colour (or tint), perceptual roughness, metal fraction
SURFACES = {
    "sample": ((1., 1., 1.), .4, 0),
    "oak": ((1., .96, .90), .42, 0), "walnut": ((.84, .77, .71), .38, 0),
    "marble": ((1., .99, .95), .24, 0), "planks": ((.93, 1., 1.), .46, 0),
    "parquet": ((1., 1., 1.), .36, 0), "plain": ((.68, .66, .62), .46, 0),
    "white": ((.84, .84, .83), .35, 0), "ivory": ((.765, .706, .613), .39, 0),
    "taupe": ((.38, .303, .246), .50, 0), "sage": ((.215, .286, .222), .41, 0),
    "graphite": ((.043, .041, .039), .36, 0), "blue": ((.126, .234, .34), .38, 0),
    "brass": ((.79, .51, .232), .235, .88), "glass": ((.96, .99, .985), .01, 0),
    "clay": ((.32, .087, .037), .6, 0), "leaf": ((.061, .099, .032), .51, 0),
    "leaf-light": ((.105, .137, .044), .48, 0), "ink": ((.012, .014, .013), .28, .25),
    "ceramic": ((.64, .60, .51), .22, 0), "print": ((1., 1., 1.), .8, 0),
    "plaster": ((.77, .746, .702), .87, 0), "linen": ((.64, .58, .49), .8, 0),
    "garden": ((1., 1., 1.), 1., 0),
    # More finishes from the same bundled images, so they add no download size.
    "ash": ((1.55, 1.62, 1.72), .45, 0), "wenge": ((.24, .20, .19), .40, 0),
    "black-marble": ((.055, .057, .062), .13, 0), "forest": ((.035, .085, .048), .42, 0),
    "navy": ((.022, .040, .098), .36, 0), "terracotta": ((.42, .155, .082), .62, 0),
    "blush": ((.62, .40, .345), .44, 0), "concrete": ((.36, .355, .34), .82, 0),
    "charcoal-fabric": ((.052, .054, .060), .93, 0), "copper": ((.80, .42, .27), .24, .92),
    "chrome": ((.78, .79, .80), .07, 1.), "steel": ((.52, .52, .51), .30, .92),
    "black-metal": ((.025, .025, .027), .38, .55),
    "beam": ((.305, .26, .224), .48, 0),
}
# One UV tile in metres. The stone is laid out as a wide slab.
TEXTURES = {
    "oak": ("oak_veneer_01", 1.83), "walnut": ("walnut_veneer", 1.8),
    "planks": ("wooden_floor_02", 1.942), "parquet": ("herringbone_parquet", 3.4),
    "marble": ("Marble005_1K-JPG", 2.4),
    "beam": ("walnut_veneer", 1.8),
    "ash": ("oak_veneer_01", 1.83), "wenge": ("walnut_veneer", 1.8), "black-marble": ("Marble005_1K-JPG", 2.4),
}
VENEERS = ("oak", "walnut", "ash", "wenge")
# Height of the surface relief in metres. Polished stone has none.
RELIEF = {"oak": .00035, "walnut": .00035, "ash": .00035, "wenge": .00035, "beam": .0008, "planks": .0006,
          "parquet": .0005, "linen": .0006, "charcoal-fabric": .0007, "concrete": .0005, "plaster": .0003}
FABRICS = {"linen": .010, "charcoal-fabric": .012}      # one repeat of the weave, in metres
BY_SKU = {"REF_OAK_18": "oak", "REF_DARK_18": "graphite", "REF_WHITE_18": "ivory",
          "REF_BLUE_18": "blue", "REF_STONE_20": "marble", "REF_GLASS_6": "glass",
          "REF_DRAWER_12": "oak", "REF_DRAWER_BOTTOM_6": "oak", "REF_RAIL": "chrome",
          # The nearest finish in the bundled set, not a scan of the decor.
          "EGGER_W1000_ST9_18": "white", "EGGER_W1200_ST19_18": "white", "EGGER_U250_ST9_18": "blush",
          "EGGER_F187_ST9_18": "concrete", "EGGER_H3303_ST10_18": "oak"}
# The light opening of a built-in lamp, as a fraction of its height from the top.
LAMPS = {"std.floor-lamp": .19, "std.table-lamp": .42, "std.pendant": .97}
# Time of day: strength and tint of the key, the sky and fill, then the view outside, then whether lamps are lit.
# What makes one preset's light different from another. Key and fill are off-camera softboxes, sky fills the shadows.
SETS = {
    "daylight": {"key": 8.3, "warm": (1., .965, .924), "sky": (.29, .32, .36)},
    "loft": {"key": 8.3, "warm": (1., .965, .924), "sky": (.29, .32, .36)},
    "studio": {"key": 8.3, "warm": (1., .965, .924), "sky": (.29, .32, .36)},
    "boutique": {"key": 5.8, "warm": (1., .85, .70), "sky": (.105, .115, .138)},
}
TIMES = {
    "morning": ((.92, (1.04, .95, .84)), (.92, (1., .98, .98)), 1., False),
    "evening": ((.42, (1.14, .80, .52)), (.42, (1.02, .92, 1.02)), .15, True),
    "night": ((.045, (.62, .78, 1.2)), (.13, (.62, .80, 1.35)), .03, True),
}
