"""
The big pet: a 24-pixel animal (the whole body, or only the face) that fills the 32x32 display.

Every animal is built on one mold, the fox approved on the panel: a head 20 pixels wide with 2x3 eyes on rows 9-11,
a V or round jaw, and a small sitting body with a tail. A species only says which ears, face marks, nose, tail and
body marks it has, and a coat gives the colors. Generated pets are a species and a coat picked by a seed, so they
are always a real animal (a ginger cat, a dalmatian, a panda...), never a random creature.
"""
from __future__ import annotations

import random

from PIL import Image

W_, H_ = 24, 17  # the head grid; the head itself spans columns 2-21

# ---------- head shapes ----------

JAWS = {
    "v": {6: (4, 19), 7: (3, 20), 8: (2, 21), 9: (2, 21), 10: (2, 21), 11: (2, 21), 12: (2, 21), 13: (3, 20),
          14: (4, 19), 15: (5, 18), 16: (7, 16)},
    "round": {6: (4, 19), 7: (3, 20), 8: (2, 21), 9: (2, 21), 10: (2, 21), 11: (2, 21), 12: (2, 21), 13: (2, 21),
              14: (3, 20), 15: (4, 19), 16: (6, 17)},
    "wide": {5: (6, 17), 6: (4, 19), 7: (3, 20), 8: (2, 21), 9: (2, 21), 10: (2, 21), 11: (2, 21), 12: (2, 21),
             13: (2, 21), 14: (2, 21), 15: (3, 20), 16: (5, 18)},
}

# Left halves (mirrored for the right), {row: text from column 0}. "." keeps what is under it.
EARS = {
    "fox": {0: "..N", 1: "..NN", 2: "..NCO", 3: "..OCCO", 4: "..OCCCO", 5: "..OCCCCO", 6: "..OCCCCO",
            7: "..OOCCOO"},
    "fennec": {0: ".N", 1: ".NO", 2: ".OCO", 3: ".OCCO", 4: "OCCCCO", 5: "OCCCCCO", 6: "OCCCCCCO",
               7: "OOCCCCCOO"},
    "cat": {2: "..O", 3: "..OO", 4: "..OCO", 5: "..OCCO", 6: "..OCCCO", 7: "..OOOOOO"},
    "tipped": {2: "..N", 3: "..NN", 4: "..OCO", 5: "..OCCO", 6: "..OCCCO", 7: "..OOOOOO"},
    "bunny": {0: "....EE", 1: "...ECCE", 2: "...ECCE", 3: "...ECCE", 4: "...ECCE", 5: "...ECCE", 6: "...ECCE",
              7: "....EE"},
    "lop": {5: "..EEEE", 6: ".EEEEE", 7: "EEEEEE", 8: "EEEEEE", 9: "EEEEE", 10: "EEEEE", 11: "EEEE",
            12: ".EE"},
    "floppy": {5: "..EEEE", 6: ".EEEEEE", 7: "EEEEEE", 8: "EEEEE", 9: "EEEE", 10: "EEE", 11: ".E"},
    "round": {3: "...EEE", 4: "..ECCCE", 5: "..ECCCE", 6: "...EEE"},
    "mouse": {1: "..EEEE", 2: ".ECCCCE", 3: "ECCCCCCE", 4: "ECCCCCCE", 5: "ECCCCCCE", 6: ".ECCCCE", 7: "..EEEE"},
    "koala": {4: "..EEE", 5: ".ECCCE", 6: "ECCCCCE", 7: "ECCCCCE", 8: "ECCCCE", 9: ".ECCE", 10: "..EE"},
    "pig": {3: "..E", 4: "..EE", 5: "..ECE", 6: "..ECCE"},
    "cow": {2: "...H", 3: "...HH", 4: "....HH", 7: "EE", 8: "ECE", 9: ".EE"},
    "deer": {0: "..H.H", 1: "..H.H", 2: "...HH", 3: "....H", 4: "....H", 6: "EE", 7: "ECE", 8: ".EE"},
    "tufts": {3: "..E", 4: "..EE", 5: "..EEE"},
    "side": {8: ".EE", 9: "ECE", 10: "ECE", 11: ".EE"},
    "wool": {3: "....WWW", 4: "..WWWWWW", 5: ".WWWWWWWWWWW", 6: "WWWWWWWWWWWW", 7: "WW..........",
             8: "EE", 9: "EEE", 10: ".EE"},
    "none": {},
}

FACES = {
    "fox": {11: "..........WW", 12: "..W......WWW", 13: "...WWW..WW", 14: "....WWWWWWW", 15: ".....WWWWWWW",
            16: ".......WWWWW"},
    "muzzle": {12: "..........WW", 13: ".........WWW", 14: "........WWWW", 15: ".........WWW", 16: "..........WW"},
    "dog": {12: "........LLLL", 13: ".......LLLLL", 14: ".......LLLLL", 15: "........LLLL", 16: ".........LLL"},
    "blaze": {6: "..........WW", 7: "..........WW", 8: "..........WW", 9: ".........WWW", 10: ".........WWW",
              11: "........WWWW", 12: ".......WWWWW", 13: ".......WWWWW", 14: ".......WWWWW", 15: "........WWWW",
              16: ".........WWW"},
    "panda": {8: "....NN", 9: "...NNNN", 10: "...NNNN", 11: "...NNNN", 12: "....NN",
              13: "........LLLL", 14: "........LLLL", 15: ".........LLL"},
    "mask": {7: "....WWWW", 8: "...NNNNNN", 9: "..NNNNNNN", 10: "..NNNNNNN", 11: "...NNNNNN", 12: "..W......WWW",
             13: "...WWW..WW", 14: "....WWWWWWW", 15: ".....WWWWWWW", 16: ".......WWWWW"},
    "husky": {8: ".....WW", 11: "..........WW", 12: "..WW.....WWW", 13: "..WWWW..WWWW", 14: "...WWWWWWWWW",
              15: ".....WWWWWWW", 16: ".......WWWWW"},
    "penguin": {8: "...WWWWW", 9: "..WWWWWWWW", 10: "..WWWWWWWWW", 11: "..WWWWWWWWWW", 12: "..WWWWWWWWWW",
                13: "...WWWWWWWWW", 14: "...WWWWWWWWW", 15: "....WWWWWWWW", 16: "......WWWWWW"},
    "monkey": {7: "....LLLL", 8: "...LLLLLL.LL", 9: "...LLLLLLLLL", 10: "...LLLLLLLLL", 11: "...LLLLLLLLL",
               12: "...LLLLLLLLL", 13: "....LLLLLLLL", 14: "....LLLLLLLL", 15: ".....LLLLLLL", 16: ".......LLLLL"},
    "owl": {7: "...LLLLL", 8: "..LLLLLLL", 9: "..LLLLLLLL", 10: "..LLLLLLLL", 11: "..LLLLLLLL", 12: "...LLLLLL",
            13: "....LLLL"},
    "cheeks": {11: "..WWW", 12: "..WWWW", 13: "..WWWWW...WW", 14: "...WWWWWWWWW", 15: "....WWWWWWWW",
               16: ".....WWWWWWW"},
    "chin": {14: "......WWWWWW", 15: ".....WWWWWWW", 16: ".......WWWWW"},
    "siamese": {11: ".........NNN", 12: "........NNNN", 13: ".......NNNNN", 14: "........NNNN", 15: ".........NNN"},
    "plain": {},
}

NOSES = {  # left-half pixels (column, row, color key); mirrored
    "fox": [(10, 13, "K"), (11, 13, "K"), (11, 14, "K")],
    "dog": [(10, 12, "K"), (11, 12, "K"), (11, 13, "K")],
    "small": [(11, 13, "P")],
    "beak": [(10, 12, "Y"), (11, 12, "Y"), (11, 13, "Y")],
    "owl": [(11, 12, "Y"), (11, 13, "Y")],
    "pig": [(9, 12, "P"), (10, 12, "P"), (11, 12, "P"), (9, 13, "P"), (10, 13, "K"), (11, 13, "P"),
            (10, 14, "P"), (11, 14, "P")],
    "koala": [(10, 11, "K"), (11, 11, "K"), (10, 12, "K"), (11, 12, "K"), (10, 13, "K"), (11, 13, "K"),
              (11, 14, "K")],
    "smile": [(8, 13, "K"), (9, 14, "K"), (10, 14, "K"), (11, 14, "K")],
    "cow": [(9, 13, "P"), (10, 13, "P"), (11, 13, "P"), (9, 14, "P"), (10, 14, "K"), (11, 14, "P"),
            (10, 15, "P"), (11, 15, "P")],
}
EYES = ((6, 9), (16, 9))  # each eye is 2 wide and 3 tall


# ---------- species and coats ----------

def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def coat(main, white=(255, 240, 222), dark=None, inner=(255, 205, 190), ear=None, muzzle=None, tip=None, extra=None):
    """A full palette from a few colors."""
    dark = dark or _mix(main, (20, 10, 10), 0.6)
    pal = {"O": main, "S": _mix(main, (0, 0, 0), 0.18), "N": dark, "C": inner, "W": white, "K": (25, 15, 20),
           "E": ear or main, "L": muzzle or white, "T": tip or white, "P": (255, 150, 170), "Y": (255, 165, 40),
           "H": (235, 220, 190), "B": (255, 130, 155)}
    pal.update(extra or {})
    return pal


# body: tail, chest, socks/paws, body marks; head: ears, face, nose, jaw, head marks
SPECIES = {
    "fox": {"label": "Raposa", "ears": "fox", "face": "fox", "nose": "fox", "jaw": "v", "tail": "fox", "chest": "W",
            "socks": "N",
            "coats": [coat((255, 110, 20), dark=(110, 50, 30), inner=(255, 215, 180), extra={"S": (215, 75, 10), "Y": (255, 190, 40)}),
                      coat((225, 233, 248), white=(255, 255, 255), dark=(110, 130, 175), inner=(255, 200, 220),
                           extra={"K": (20, 30, 60), "Y": (90, 160, 240)}),
                      coat((150, 150, 165), white=(240, 240, 245), dark=(55, 55, 65), inner=(230, 200, 200))]},
    "fennec": {"label": "Feneco", "ears": "fennec", "face": "fox", "nose": "fox", "jaw": "v", "tail": "fox",
               "chest": "W", "socks": None,
               "coats": [coat((235, 185, 110), dark=(120, 80, 45), inner=(255, 205, 185), tip=(120, 80, 45))]},
    "cat": {"label": "Gato", "ears": "cat", "face": "muzzle", "nose": "small", "jaw": "v", "tail": "cat",
            "chest": "W", "socks": "W",
            "coats": [coat((250, 150, 60), dark=(200, 95, 25), extra={"marks": "stripes"}),
                      coat((140, 140, 155), dark=(85, 85, 100), extra={"marks": "stripes"}),
                      coat((80, 80, 95), white=(235, 235, 240), dark=(45, 45, 55), inner=(170, 120, 130), extra={"K": (240, 210, 60)}),
                      coat((245, 245, 250), white=(255, 255, 255), dark=(200, 200, 215)),
                      coat((245, 240, 230), white=(255, 255, 255), dark=(45, 40, 40),
                           extra={"marks": "calico", "M1": (245, 140, 50), "M2": (45, 40, 40)}),
                      coat((240, 225, 200), white=(250, 240, 225), dark=(95, 65, 50), ear=(95, 65, 50),
                           extra={"face": "siamese", "tail_color": (95, 65, 50), "socks": "N"})]},
    "dog": {"label": "Cachorro", "ears": "floppy", "face": "dog", "nose": "dog", "jaw": "round", "tail": "short",
            "chest": "W", "socks": None,
            "coats": [coat((215, 150, 80), ear=(150, 90, 45), muzzle=(250, 225, 190)),
                      coat((240, 195, 110), ear=(215, 160, 80), muzzle=(255, 235, 200)),
                      coat((250, 250, 252), ear=(35, 35, 40), muzzle=(255, 255, 255),
                           extra={"marks": "spots", "M1": (35, 35, 40)}),
                      coat((150, 95, 55), ear=(90, 55, 30), muzzle=(255, 240, 225),
                           extra={"face": "blaze", "marks": "beagle", "M1": (45, 35, 30)})]},
    "shiba": {"label": "Shiba", "ears": "cat", "face": "fox", "nose": "fox", "jaw": "round", "tail": "curl",
              "chest": "W", "socks": "W",
              "coats": [coat((235, 140, 60), white=(255, 240, 220)), coat((100, 85, 80), white=(245, 225, 200),
                                                                             inner=(200, 150, 140))]},
    "husky": {"label": "Husky", "ears": "tipped", "face": "husky", "nose": "dog", "jaw": "v", "tail": "fox",
              "chest": "W", "socks": "W",
              "coats": [coat((120, 125, 140), white=(250, 250, 255), dark=(55, 58, 70), inner=(240, 220, 225),
                             extra={"E2": (150, 200, 255)}),
                        coat((150, 95, 60), white=(255, 245, 235), dark=(80, 50, 30))]},
    "wolf": {"label": "Lobo", "ears": "fox", "face": "husky", "nose": "dog", "jaw": "v", "tail": "fox",
             "chest": "W", "socks": None,
             "coats": [coat((128, 132, 146), white=(222, 224, 232), dark=(70, 72, 85), inner=(90, 88, 100),
                            tip=(70, 72, 85))]},
    "bunny": {"label": "Coelho", "ears": "bunny", "face": "plain", "nose": "small", "jaw": "round", "tail": "puff",
              "chest": None, "socks": None,
              "coats": [coat((245, 245, 252), white=(255, 255, 255), inner=(255, 170, 200), ear=(245, 245, 252)),
                        coat((190, 150, 115), white=(245, 230, 215), inner=(250, 190, 180), ear=(190, 150, 115)),
                        coat((160, 160, 170), white=(240, 240, 245), inner=(240, 190, 200), ear=(160, 160, 170))]},
    "lop": {"label": "Coelho", "ears": "lop", "face": "plain", "nose": "small", "jaw": "round", "tail": "puff",
            "chest": "W", "socks": None,
            "coats": [coat((230, 200, 165), ear=(200, 160, 120)), coat((245, 245, 250), ear=(170, 170, 180))]},
    "bear": {"label": "Urso", "ears": "round", "face": "dog", "nose": "dog", "jaw": "wide", "tail": "none",
             "chest": None, "socks": None,
             "coats": [coat((140, 90, 55), muzzle=(215, 180, 140), inner=(190, 140, 100)),
                       coat((95, 75, 70), muzzle=(200, 170, 135), inner=(140, 115, 105)),
                       coat((245, 245, 240), muzzle=(255, 255, 255), inner=(225, 215, 205))]},
    "panda": {"label": "Panda", "ears": "round", "face": "panda", "nose": "dog", "jaw": "wide", "tail": "none",
              "chest": None, "socks": "N",
              "coats": [coat((245, 245, 245), white=(255, 255, 255), dark=(45, 45, 55), ear=(45, 45, 55),
                             inner=(45, 45, 55), muzzle=(255, 255, 255))]},
    "redpanda": {"label": "Panda-vermelho", "ears": "round", "face": "fox", "nose": "dog", "jaw": "wide",
                 "tail": "ringed", "chest": None, "socks": "N",
                 "coats": [coat((200, 85, 35), white=(255, 245, 235), dark=(70, 35, 25), inner=(255, 245, 235),
                                tip=(120, 50, 25))]},
    "raccoon": {"label": "Guaxinim", "ears": "round", "face": "mask", "nose": "dog", "jaw": "v", "tail": "ringed",
                "chest": "W", "socks": "N",
                "coats": [coat((145, 145, 155), white=(245, 245, 245), dark=(40, 40, 48), inner=(230, 230, 235),
                               tip=(40, 40, 48))]},
    "hamster": {"label": "Hamster", "ears": "round", "face": "cheeks", "nose": "small", "jaw": "wide",
                "tail": "none", "chest": "W", "socks": None,
                "coats": [coat((240, 175, 90), inner=(255, 180, 170)), coat((200, 200, 205), inner=(255, 180, 190))]},
    "mouse": {"label": "Ratinho", "ears": "mouse", "face": "muzzle", "nose": "small", "jaw": "v", "tail": "thin",
              "chest": "W", "socks": None,
              "coats": [coat((165, 165, 175), inner=(255, 170, 185)), coat((190, 150, 115), inner=(255, 175, 175))]},
    "koala": {"label": "Coala", "ears": "koala", "face": "plain", "nose": "koala", "jaw": "wide", "tail": "none",
              "chest": "W", "socks": None,
              "coats": [coat((150, 155, 165), white=(240, 240, 245), inner=(240, 240, 245))]},
    "pig": {"label": "Porquinho", "ears": "pig", "face": "plain", "nose": "pig", "jaw": "wide", "tail": "curly",
            "chest": None, "socks": None,
            "coats": [coat((255, 175, 185), inner=(255, 130, 150), extra={"P": (255, 130, 150)})]},
    "cow": {"label": "Vaquinha", "ears": "cow", "face": "plain", "nose": "cow", "jaw": "round", "tail": "thin",
            "chest": None, "socks": "N",
            "coats": [coat((250, 250, 250), white=(255, 255, 255), dark=(40, 40, 45), inner=(255, 170, 185),
                           extra={"marks": "spots", "M1": (40, 40, 45), "P": (255, 170, 185)}),
                      coat((250, 250, 250), white=(255, 255, 255), dark=(130, 75, 45), inner=(255, 170, 185),
                           extra={"marks": "spots", "M1": (130, 75, 45), "P": (255, 170, 185)})]},
    "lion": {"label": "Leão", "ears": "round", "face": "dog", "nose": "dog", "jaw": "round", "tail": "tuft",
             "chest": None, "socks": None, "mane": True,
             "coats": [coat((240, 180, 80), muzzle=(255, 235, 190), inner=(200, 130, 60), tip=(150, 85, 35),
                            extra={"M": (175, 95, 35)})]},
    "tiger": {"label": "Tigre", "ears": "round", "face": "fox", "nose": "small", "jaw": "wide", "tail": "ringed",
              "chest": "W", "socks": None,
              "coats": [coat((255, 135, 30), white=(255, 245, 230), dark=(35, 25, 25), inner=(255, 245, 230),
                             tip=(35, 25, 25), extra={"marks": "stripes"})]},
    "monkey": {"label": "Macaquinho", "ears": "side", "face": "monkey", "nose": "small", "jaw": "round",
               "tail": "thin", "chest": "L", "socks": None,
               "coats": [coat((130, 85, 55), muzzle=(240, 200, 160), inner=(240, 200, 160),
                              extra={"P": (200, 120, 100)})]},
    "squirrel": {"label": "Esquilo", "ears": "tipped", "face": "muzzle", "nose": "small", "jaw": "v",
                 "tail": "bushy", "chest": "W", "socks": None,
                 "coats": [coat((205, 110, 50), dark=(150, 70, 30)), coat((150, 140, 135), dark=(90, 85, 85))]},
    "deer": {"label": "Cervinho", "ears": "deer", "face": "muzzle", "nose": "dog", "jaw": "v", "tail": "puff",
             "chest": "W", "socks": None,
             "coats": [coat((190, 120, 70), inner=(250, 200, 180), extra={"H": (120, 80, 50), "marks": "fawn"})]},
    "sheep": {"label": "Ovelhinha", "ears": "wool", "face": "plain", "nose": "small", "jaw": "round",
              "tail": "puff", "chest": None, "socks": "N",
              "coats": [coat((245, 225, 205), white=(255, 255, 255), dark=(70, 55, 50), ear=(70, 55, 50))]},
    "owl": {"label": "Corujinha", "ears": "tufts", "face": "owl", "nose": "owl", "jaw": "wide", "tail": "none",
            "chest": "L", "socks": None, "feet": "Y",
            "coats": [coat((150, 105, 70), muzzle=(235, 210, 175), ear=(110, 75, 50)),
                      coat((180, 180, 190), muzzle=(250, 250, 255), ear=(120, 120, 135))]},
    "penguin": {"label": "Pinguim", "ears": "none", "face": "penguin", "nose": "beak", "jaw": "round",
                "tail": "none", "chest": "W", "socks": None, "feet": "Y",
                "coats": [coat((45, 60, 110), white=(240, 245, 255), extra={"K": (10, 10, 25)})]},
    "frog": {"label": "Sapinho", "ears": "none", "face": "chin", "nose": "smile", "jaw": "round", "tail": "none",
             "chest": "W", "socks": None, "bumps": True,
             "coats": [coat((80, 200, 90), white=(190, 240, 150), extra={"K": (15, 25, 15)})]},
}
GENERATOR = [s for s in SPECIES if s not in ()]
NAMES = ("Pipoca", "Biscoito", "Mel", "Paçoca", "Tofu", "Luna", "Nina", "Bolinha", "Fubá", "Café", "Mochi", "Kiwi",
         "Amora", "Pudim", "Chico", "Bento", "Tico", "Frida", "Lola", "Pingo", "Cookie", "Jujuba", "Bambi", "Nescau",
         "Canela", "Brigadeiro", "Mingau", "Pandora", "Banzé", "Floquinho", "Sushi", "Cacau", "Moranguinho",
         "Feijão", "Tapioca", "Quindim", "Bolota", "Dengo", "Gaia", "Theo")

# The built-in characters on the same mold
BUILTIN = {"fox": ("fox", 0), "arctic": ("fox", 1), "violet": ("fox", None), "fennec": ("fennec", 0),
           "cat": ("cat", 1), "bunny": ("bunny", 0), "frog": ("frog", 0), "penguin": ("penguin", 0),
           "wolf": ("wolf", 0)}
VIOLET = coat((150, 80, 235), white=(235, 215, 255), dark=(60, 25, 110), inner=(255, 150, 220),
              extra={"K": (25, 8, 40), "Y": (255, 200, 90)})


def animal(seed: int) -> dict:
    """The species, coat and name a seed picks (the same seed always gives the same animal)."""
    rnd = random.Random(int(seed) * 7919 + 17)
    kind = rnd.choice(GENERATOR)
    spec = SPECIES[kind]
    pal = rnd.choice(spec["coats"])
    return {"species": kind, "label": spec["label"], "palette": pal, "name": rnd.choice(NAMES), "seed": int(seed)}


def spec_for(name: str) -> dict | None:
    """The big drawing of a character id (built-in or "g<seed>"), or None for the user's own mascot."""
    if name in BUILTIN:
        kind, index = BUILTIN[name]
        pal = VIOLET if index is None else SPECIES[kind]["coats"][index]
        return {**SPECIES[kind], "kind": kind, "palette": pal, "seed": 1}
    if name and name[0] == "g" and name[1:].isdigit():
        a = animal(int(name[1:]))
        return {**SPECIES[a["species"]], "kind": a["species"], "palette": a["palette"], "seed": a["seed"]}
    return None


# ---------- drawing ----------

def _put(img, x, y, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height and color is not None:
        img.putpixel((x, y), tuple(color[:3]))


def _overlay(grid, half: dict) -> None:
    for y, text in half.items():
        if not 0 <= y < H_:
            continue
        for x, ch in enumerate(text):
            if ch != ".":
                grid[y][x] = ch
                grid[y][W_ - 1 - x] = ch


def head_grid(spec: dict) -> list[list[str]]:
    grid = [["."] * W_ for _ in range(H_)]
    for y, (left, right) in JAWS[spec["jaw"]].items():
        for x in range(left, right + 1):
            grid[y][x] = "O"
    pal = spec["palette"]
    face = pal.get("face", spec["face"])
    _overlay(grid, FACES[face])
    marks = pal.get("marks")
    if marks in ("stripes",):
        for x, y in ((9, 6), (9, 7), (11, 6), (11, 7), (11, 8), (2, 10), (3, 10), (2, 12), (3, 12)):
            if grid[y][x] == "O":
                grid[y][x] = grid[y][W_ - 1 - x] = "N"
    _overlay(grid, EARS[spec["ears"]])
    if spec.get("bumps"):
        _overlay(grid, {5: "....OOOO", 6: "...OOOOOO", 7: "...OOOOOO"})
    for x, y, ch in NOSES.get(spec["nose"], []):
        grid[y][x] = grid[y][W_ - 1 - x] = ch
    rnd = random.Random(spec.get("seed", 1))
    if marks in ("spots", "calico"):
        colors = ["1"] if marks == "spots" else ["1", "2"]
        cells = [(x, y) for y in range(6, 16) for x in range(2, 22) if grid[y][x] == "O"
                 and (y <= 7 and not 8 <= x <= 15 or y >= 13 and (x <= 5 or x >= 18))]
        for i in range(3 if marks == "spots" else 2):
            cx, cy = rnd.choice(cells)
            for dx in range(-1, 2 + (marks == "calico")):
                for dy in range(-1, 1 + (marks == "calico")):
                    if (cx + dx, cy + dy) in cells and rnd.random() < 0.85:
                        grid[cy + dy][cx + dx] = colors[i % len(colors)]
    if marks == "beagle":
        for y in range(6, 9):
            for x in range(4, 20):
                if grid[y][x] == "O" and not 9 <= x <= 14:
                    grid[y][x] = "1"
    return grid


def _color(pal, ch):
    if ch == "1":
        return pal.get("M1", pal["N"])
    if ch == "2":
        return pal.get("M2", pal["N"])
    if ch == "E":
        return pal["E"]
    return pal.get(ch)


def _ellipse(img, cx, cy, rx, ry, color, keep=None):
    for y in range(max(0, int(cy - ry) - 1), min(img.height, int(cy + ry) + 2)):
        for x in range(max(0, int(cx - rx) - 1), min(img.width, int(cx + rx) + 2)):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1 and (keep is None or keep(x, y)):
                _put(img, x, y, color)


def _tail(img, spec, pal, sway, dy):
    kind = spec["tail"]
    main = pal.get("tail_color", pal["O"])
    tip = pal["T"]
    if kind in ("fox", "ringed"):
        _ellipse(img, 26 + sway, 23 + dy, 4.2, 7.5, main)
        if kind == "ringed":
            for ring in (19, 22, 25, 28):
                _ellipse(img, 26 + sway, 23 + dy, 4.2, 7.5, pal["N"], keep=lambda x, y, r=ring: y - dy in (r,))
        _ellipse(img, 26 + sway, 23 + dy, 4.2, 7.5, tip if kind == "fox" else pal["N"],
                 keep=lambda x, y: y - dy <= 17)
        _ellipse(img, 26 + sway, 23 + dy, 4.2, 7.5, pal["S"], keep=lambda x, y: y - dy >= 27 and x <= 24 + sway)
    elif kind == "bushy":
        _ellipse(img, 26 + sway, 19 + dy, 4.6, 10.5, main)
        _ellipse(img, 26 + sway, 19 + dy, 4.6, 10.5, pal["S"], keep=lambda x, y: x <= 23 + sway)
        _ellipse(img, 27 + sway, 11 + dy, 2.5, 2.5, pal["S"])
    elif kind == "cat":
        for i, (x, y) in enumerate(((22, 29), (23, 28), (24, 27), (25, 26), (26, 25), (26, 24), (27, 23), (27, 22),
                                    (27, 21), (27, 20), (26, 19))):
            s = sway if y < 24 else 0
            _put(img, x + s, y + dy, main)
            _put(img, x + 1 + s, y + dy, main)
    elif kind == "thin":
        for x, y in ((22, 30), (23, 29), (24, 29), (25, 28), (26, 27), (27, 26), (27, 25), (28, 24)):
            _put(img, x + (sway if y < 27 else 0), y + dy, pal["N"] if spec.get("ears") == "cow" else main)
        if spec.get("ears") == "cow":
            _ellipse(img, 28.5 + sway, 23 + dy, 1.2, 1.4, pal["N"])
    elif kind == "tuft":
        for x, y in ((22, 30), (23, 29), (24, 28), (25, 27), (26, 26), (27, 25), (27, 24)):
            _put(img, x + (sway if y < 27 else 0), y + dy, main)
        _ellipse(img, 27.5 + sway, 22.5 + dy, 1.5, 1.8, pal["T"])
    elif kind == "puff":
        _ellipse(img, 23.5, 28 + dy, 2.6, 2.4, pal["W"])
    elif kind == "short":
        for x, y in ((22, 27), (23, 26), (24, 25), (24, 24), (25, 23)):
            _put(img, x + (sway if y < 25 else 0), y + dy, main)
            _put(img, x + 1 + (sway if y < 25 else 0), y + dy, main)
    elif kind == "curl":
        _ellipse(img, 24.5 + sway, 23 + dy, 3.2, 3.2, main)
        _ellipse(img, 24.5 + sway, 23 + dy, 1.4, 1.4, pal["W"])
    elif kind == "curly":
        for x, y in ((22, 27), (23, 26), (24, 26), (25, 25), (25, 24), (24, 23), (23, 24)):
            _put(img, x, y + dy, pal["P"])


def draw_body(img, spec, breath: int, sway: int, dy: int = 0) -> None:
    pal = spec["palette"]
    _tail(img, spec, pal, sway, dy)
    b = breath
    _ellipse(img, 15.5, 26 + dy + b * 0.5, 7.2, 7.0, pal["O"])
    _ellipse(img, 15.5, 26 + dy + b * 0.5, 7.2, 7.0, pal["S"], keep=lambda x, y: x <= 9 or x >= 22)
    marks = pal.get("marks")
    if marks == "stripes":
        for y in (22, 25, 28):
            for x in (9, 10, 21, 22):
                _put(img, x, y + dy, pal["N"])
    elif marks in ("spots", "calico"):
        rnd = random.Random(spec.get("seed", 1) + 5)
        for i in range(3):
            cx, cy = rnd.randrange(10, 21), rnd.randrange(23, 30)
            color = pal.get("M1", pal["N"]) if marks == "spots" or i % 2 else pal.get("M2", pal["N"])
            _ellipse(img, cx, cy + dy, 1.3, 1.1, color)
    elif marks == "beagle":
        _ellipse(img, 15.5, 23 + dy, 6.5, 3.0, pal.get("M1", pal["N"]), keep=lambda x, y: x <= 11 or x >= 20)
    elif marks == "fawn":
        for x, y in ((10, 23), (21, 23), (9, 26), (22, 26)):
            _put(img, x, y + dy, pal["W"])
    chest = spec.get("chest")
    _ellipse(img, 15.5, 20 + dy + b, 3.4, 3.8, pal["O"])  # the neck, under the chin
    if chest:
        _ellipse(img, 15.5, 20 + dy + b, 3.4, 3.8, pal[chest])
        if spec.get("face") == "penguin":
            _ellipse(img, 15.5, 25 + dy, 5.0, 6.0, pal["W"])
    socks = pal.get("socks", spec.get("socks"))
    feet = spec.get("feet")
    for x0 in (11, 18):
        for y in range(24 + dy + b, 32):
            for dx in range(3):
                color = pal["O"]
                if socks and y >= 28 + dy:
                    color = pal[socks]
                if feet and y >= 30 + dy:
                    color = pal[feet]
                _put(img, x0 + dx, y, color)
        _put(img, x0 - 1 if x0 < 15 else x0 + 3, 26 + dy, pal["S"])
    for y in range(25 + dy + b, 32):
        for x in (14, 17):
            _put(img, x, y, pal["S"])


def draw_head(img, spec, hx: int, hy: int) -> None:
    pal = spec["palette"]
    grid = head_grid(spec)
    if spec.get("mane"):
        mane = pal.get("M", pal["N"])
        filled = {(x, y) for y in range(H_) for x in range(W_) if grid[y][x] != "."}
        for y in range(-2, H_ + 2):
            for x in range(-1, W_ + 1):
                if (x, y) in filled:
                    continue
                if any((x + dx, y + dy) in filled for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)
                       if abs(dx) + abs(dy) <= 3) and y >= 2:
                    _put(img, hx + x, hy + y, mane)
    for y in range(H_):
        for x in range(W_):
            ch = grid[y][x]
            if ch != ".":
                _put(img, hx + x, hy + y, _color(pal, ch))
    for ex, ey in EYES:  # the eyes, open, with a shine
        for dx in range(2):
            for dy in range(3):
                _put(img, hx + ex + dx, hy + ey + dy, pal["K"])
        _put(img, hx + ex + 1, hy + ey, (255, 255, 255))


def eye_skin(img, hx, hy):
    """The color around the eyes (what a closed eye is painted over)."""
    return img.getpixel((hx + EYES[0][0] - 1, hy + EYES[0][1] + 1))


def draw_eyes(img, spec, hx, hy, mode: str) -> None:
    """open (already drawn), blink, happy, sleep, half, heart, wide, angry, sad."""
    if mode == "open":
        return
    pal = spec["palette"]
    skin = eye_skin(img, hx, hy)
    k = pal["K"]
    for side, (ex, ey) in enumerate(EYES):
        x0, y0 = hx + ex, hy + ey
        inner = x0 + 1 if side == 0 else x0       # the column nearer the nose
        outer = x0 if side == 0 else x0 + 1
        if mode == "wide":
            _put(img, x0, y0, (255, 255, 255))
            _put(img, x0 + 1, y0, (255, 255, 255))
            continue
        for dx in range(2):
            for dy in range(3):
                _put(img, x0 + dx, y0 + dy, skin)
        if mode == "blink":
            for dx in range(-1, 3):
                _put(img, x0 + dx, y0 + 2, k)
        elif mode == "happy":
            _put(img, x0 - 1, y0 + 2, k)
            _put(img, x0 + 2, y0 + 2, k)
            _put(img, x0, y0 + 1, k)
            _put(img, x0 + 1, y0 + 1, k)
        elif mode == "sleep":
            _put(img, x0 - 1, y0 + 1, k)
            _put(img, x0 + 2, y0 + 1, k)
            _put(img, x0, y0 + 2, k)
            _put(img, x0 + 1, y0 + 2, k)
        elif mode in ("half", "angry", "sad"):
            for dx in range(2):
                _put(img, x0 + dx, y0 + 1, k)
                _put(img, x0 + dx, y0 + 2, k)
            _put(img, inner if mode != "half" else -1, y0 + 1, (255, 255, 255) if mode == "half" else k)
            if mode == "angry":  # brows down toward the nose
                _put(img, inner, y0 - 1 + 1, k)
                _put(img, outer, y0 - 1, k)
                _put(img, inner, y0 - 1, skin)
                _put(img, inner, y0, k)
            elif mode == "sad":  # brows up toward the nose
                _put(img, inner, y0 - 1, k)
                _put(img, outer, y0, k)
        elif mode == "heart":
            for ry, row in enumerate(("1001", "1111", "0110")):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        _put(img, x0 - 1 + rx, y0 + ry, (255, 50, 120))


def blush(img, spec, hx, hy) -> None:
    for x in (4, 5, 18, 19):
        _put(img, hx + x, hy + 12, spec["palette"]["B"])


def standing(name: str, look: str) -> bool:
    """The fox and the wolf stand (standfox, standwolf); every other animal, and the face look, use the big sitting
    mold."""
    spec = spec_for(name)
    return look == "body" and bool(spec) and spec.get("kind") in ("fox", "wolf")


def draw(img, name: str, look: str, eyes: str, breath: int, sway: int, dy: int = 0, rosy: bool = False,
         mark: bool = True) -> tuple:
    """Draws the pet; returns where its head is (hx, hy). look: "body" or "face". The standing fox returns (0, dy),
    the origin of its own head box (see standfox). mark off leaves the forehead of the canine face plain."""
    spec = spec_for(name)
    if standing(name, look):
        from . import standfox, standwolf
        (standwolf if spec.get("kind") == "wolf" else standfox).draw(img, spec["palette"], eyes, breath, sway, dy,
                                                                      rosy)
        return 0, dy + breath
    if look == "face" and spec.get("kind") in ("fox", "wolf"):  # the canine diamond face (standfox, standwolf)
        from . import standfox, standwolf
        if spec.get("kind") == "wolf":
            standwolf.draw_face(img, dy + breath, mark)
        else:
            standfox.draw_face(img, spec["palette"], dy + breath, mark)
        hx, hy = 4, 7 + dy + breath
        draw_eyes(img, spec, hx, hy, eyes)
        if rosy:
            blush(img, spec, hx, hy)
        return hx, hy
    if look == "face":
        hx, hy = 4, 8 + dy + breath
    else:
        draw_body(img, spec, breath, sway, dy)
        hx, hy = 4, 0 + dy + breath
    draw_head(img, spec, hx, hy)
    draw_eyes(img, spec, hx, hy, eyes)
    if rosy:
        blush(img, spec, hx, hy)
    return hx, hy


def thumbnail(name: str) -> Image.Image:
    """The face, 24x17 on black, for the pages' pickers."""
    img = Image.new("RGB", (24, 24), (0, 0, 0))
    spec = spec_for(name)
    draw_head(img, spec, 0, 4)
    return img
