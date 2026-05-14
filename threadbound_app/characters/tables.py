from __future__ import annotations

from threadbound_app.models import StatName


NAME_ROOTS = [
    "Ada",
    "Aster",
    "Bryn",
    "Calder",
    "Elian",
    "Ira",
    "Jun",
    "Kest",
    "Lio",
    "Mara",
    "Nix",
    "Orra",
    "Pell",
    "Riven",
    "Sable",
    "Tamsin",
    "Vale",
    "Wren",
]

NAME_ENDINGS = [
    "Ash",
    "Bell",
    "Cairn",
    "Dawn",
    "Fell",
    "Glass",
    "Hearth",
    "Ink",
    "Locke",
    "Moor",
    "Nell",
    "Rain",
    "Rook",
    "Thorn",
    "Vale",
    "Wick",
]

TITLES = [
    "Keeper of Unpaid Promises",
    "Last Listener at the Gate",
    "Cartographer of Lost Roads",
    "Heir to a Borrowed Name",
    "Witness of the Thread Door",
    "Collector of Weathered Keys",
    "Singer for the Silent Bell",
    "Runaway from Tomorrow",
]

PRONOUNS = ["they/them", "she/her", "he/him"]

SIGNATURE_LOOKS = [
    "a long travel coat threaded with dull gold",
    "ink-dark gloves marked by tiny silver cuts",
    "a rain hood stitched with little warding knots",
    "mirror-bright boots that never hold mud",
    "a patched cloak covered in old road badges",
    "a lantern harness worn like ceremonial armor",
    "a black scarf that moves a breath late",
    "a belt of unlabeled keys and river stones",
]

DESIRES = [
    "to find the person erased from their memory",
    "to make one impossible promise come true",
    "to learn why the roads shift when they sleep",
    "to buy back a name sold at Brindlehook Market",
    "to open the silver door without losing another secret",
    "to prove the silent bell can still forgive someone",
]

FLAWS = [
    "trusts omens more than friends",
    "answers fear with jokes until the joke cuts",
    "cannot leave a locked door alone",
    "keeps every secret except their own",
    "mistakes motion for progress",
    "bargains with memories too easily",
]

VOWS = [
    "I will not trade another truth for safety.",
    "I will carry the lantern until it chooses a home.",
    "I will leave every road kinder than I found it.",
    "I will speak the missing name at the Needle Spire.",
    "I will return what the river stole.",
    "I will ring the bell without breaking the world around it.",
]

MEMORIES = [
    "A hand let go of yours beneath a moon-black bridge.",
    "Someone sewed red thread into your sleeve while you slept.",
    "You once heard the bell ring from inside a dream.",
    "A key bit your palm and whispered a street name.",
    "The library catalog called you by a name you never learned.",
    "A silver door opened for one heartbeat, then forgot you.",
]

PALETTES = [
    ["ember", "pine", "old brass"],
    ["moonlight", "blackglass", "river blue"],
    ["ash", "candle gold", "deep green"],
    ["storm gray", "wine red", "bone"],
    ["moss", "salt white", "copper"],
]

STAT_COMMANDS: dict[StatName, list[str]] = {
    "courage": ["challenge the omen", "break the false lock", "stand before the silver door"],
    "wit": ["inspect the map", "question the charm seller", "study the sleeping catalog"],
    "grace": ["slip through the crowd", "climb the bell post", "cross without waking the stones"],
    "focus": ["listen to the river", "ward the red-thread door", "pray beneath the silent bell"],
}

LIFE_PATHS: list[dict[str, str | StatName]] = [
    {
        "label": "Vowbound Survivor",
        "stat": "courage",
        "item": "scarred vow ring",
        "tag": "durable",
    },
    {
        "label": "Understack Apprentice",
        "stat": "wit",
        "item": "annotated prophecy card",
        "tag": "clever",
    },
    {
        "label": "Midnight Courier",
        "stat": "grace",
        "item": "silver transit token",
        "tag": "mobile",
    },
    {
        "label": "Hearthward Medium",
        "stat": "focus",
        "item": "warm salt charm",
        "tag": "attuned",
    },
]
