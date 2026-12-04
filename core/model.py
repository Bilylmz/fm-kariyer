"""Bir oyuncunun uygulamada tutulan bilgisi. Özellikler ve mevkiler bayt dizisidir: sırası aşağıdadır."""

import unicodedata

ATTRIBUTES = (
    "crossing", "dribbling", "finishing", "heading", "long_shots", "marking", "off_the_ball", "passing", "penalty_taking", "tackling", "vision",
    "handling", "aerial_reach", "command_of_area", "communication", "kicking", "throwing", "anticipation", "decisions", "one_on_ones", "positioning",
    "reflexes", "first_touch", "technique", "flair", "corners", "teamwork", "work_rate", "long_throws", "eccentricity", "rushing_out", "punching",
    "acceleration", "free_kick_taking", "strength", "stamina", "pace", "jumping_reach", "leadership", "dirtiness", "balance", "bravery", "consistency",
    "aggression", "agility", "important_matches", "injury_proneness", "versatility", "natural_fitness", "determination", "composure", "concentration")
ATTRIBUTE_INDEX = {name: i for i, name in enumerate(ATTRIBUTES)}
POSITIONS = ("gk", "sw", "dl", "dc", "dr", "dm", "ml", "mc", "mr", "aml", "amc", "amr", "stc", "wbl", "wbr")
POSITION_INDEX = {name: i for i, name in enumerate(POSITIONS)}

# NFKD bu harfleri ayrıştırmaz; aramada klavyedeki karşılıklarıyla eşleşsinler.
LETTERS = str.maketrans({"ı": "i", "ø": "o", "ł": "l", "æ": "ae", "ə": "e", "đ": "d", "ð": "d", "þ": "th"})

ACCOMPLISHED, COMPETENT = 15, 12  # Mevki notu eşikleri (1-20)


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold().translate(LETTERS)) if not unicodedata.combining(c))


class Player:
    __slots__ = ("id", "unique_id", "name", "search", "born", "age", "nations", "height", "ca", "pa", "reputation", "club", "free", "slot",
                 "loan", "loan_from", "loan_end", "positions", "raw", "shown", "left", "right", "value", "wage", "end", "release", "best")

    def __init__(self, best=None, **values):
        self.best = best  # (mevki, rol, puan): oyuncunun en iyi mevkisindeki en iyi rolü
        for key, value in values.items():
            setattr(self, key, value)

    def __reduce__(self):
        return _restore, tuple(getattr(self, key) for key in self.__slots__)

    @property
    def fee(self):
        """Bilinen en düşük bedel: piyasa değeri ya da daha düşükse koşulsuz serbest kalma bedeli. Kulübün isteyeceği fiyat değildir."""
        if self.release is not None and (self.value is None or self.release < self.value):
            return self.release
        return self.value

    @property
    def foot(self):
        return "both" if min(self.left, self.right) >= 15 else "left" if self.left > self.right else "right"

    def rating(self, position):
        return self.positions[POSITION_INDEX[position]]

    def codes(self, least=ACCOMPLISHED, most=20):
        """Mevki kodları, en iyi oynadığından başlayarak."""
        found = [(-rating, i) for i, rating in enumerate(self.positions) if least <= rating <= most]
        return [POSITIONS[i] for _, i in sorted(found)]


def _restore(*values):
    player = Player.__new__(Player)
    for key, value in zip(Player.__slots__, values):
        setattr(player, key, value)
    return player
