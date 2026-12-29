"""A space a customer can walk through, in one HTML file or one folder.

Three parts that change at different speeds: the *space* (shapes, finishes and stored light, slow to make), the *story*
(places, words and what a customer may change, plain JSON) and the *viewer* (tour.html and tour.js, the same for all).

    space.py    one neutral description, filled from a SketchUp scene or a FormaMill design
    seen.py     where a person can stand, and which surfaces can be seen from there
    charts.py   lays flat surfaces out on one page for stored light
    light.py    works out that light
    story.py    the story's rules, an automatic draft, and its checks (no renderer)
    places.py   finds good places to stand and takes the photo there
    pack.py     writes the file
    make.py     runs the steps
    live.py     shows a finished tour to a phone in the same room (no renderer)
"""
