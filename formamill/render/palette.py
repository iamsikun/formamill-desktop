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
    "beam": ((.305, .26, .224), .48, 0),
}
# One UV tile in metres. The stone is laid out as a wide slab.
TEXTURES = {
    "oak": ("oak_veneer_01", 1.83), "walnut": ("walnut_veneer", 1.8),
    "planks": ("wooden_floor_02", 1.942), "parquet": ("herringbone_parquet", 3.4),
    "marble": ("Marble005_1K-JPG", 2.4),
    "beam": ("walnut_veneer", 1.8),
}
BY_SKU = {"REF_OAK_18": "oak", "REF_DARK_18": "graphite", "REF_WHITE_18": "ivory",
          "REF_BLUE_18": "blue", "REF_STONE_20": "marble", "REF_GLASS_6": "glass",
          "REF_DRAWER_12": "oak", "REF_DRAWER_BOTTOM_6": "oak"}
