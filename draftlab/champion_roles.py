"""Hand-written primary pro-play roles per champion (first role = most common).

This is original reference data written for this project; it is only used to
infer which role a picked champion fills when the feed does not say so.
Champions missing from the table are treated as able to play any role.
"""

ROLES = ("top", "jungle", "mid", "bot", "support")

_T, _J, _M, _B, _S = ROLES

CHAMPION_ROLES: dict[str, tuple[str, ...]] = {
    "Aatrox": (_T,), "Ahri": (_M,), "Akali": (_M, _T), "Akshan": (_M, _T),
    "Alistar": (_S,), "Ambessa": (_T, _J), "Amumu": (_J, _S), "Anivia": (_M,),
    "Annie": (_M, _S), "Aphelios": (_B,), "Ashe": (_B, _S), "Aurelion Sol": (_M,),
    "Aurora": (_M, _T), "Azir": (_M,), "Bard": (_S,), "Bel'Veth": (_J,),
    "Blitzcrank": (_S,), "Brand": (_S, _J), "Braum": (_S,), "Briar": (_J,),
    "Caitlyn": (_B,), "Camille": (_T, _S), "Cassiopeia": (_M, _T), "Cho'Gath": (_T, _M),
    "Corki": (_M, _B), "Darius": (_T,), "Diana": (_J, _M), "Dr. Mundo": (_T,),
    "Draven": (_B,), "Ekko": (_J, _M), "Elise": (_J,), "Evelynn": (_J,),
    "Ezreal": (_B,), "Fiddlesticks": (_J,), "Fiora": (_T,), "Fizz": (_M,),
    "Galio": (_M, _S), "Gangplank": (_T,), "Garen": (_T,), "Gnar": (_T,),
    "Gragas": (_T, _J, _S), "Graves": (_J,), "Gwen": (_T,), "Hecarim": (_J,),
    "Heimerdinger": (_M, _S), "Hwei": (_M, _S), "Illaoi": (_T,), "Irelia": (_T, _M),
    "Ivern": (_J,), "Janna": (_S,), "Jarvan IV": (_J,), "Jax": (_T, _J),
    "Jayce": (_T, _M), "Jhin": (_B,), "Jinx": (_B,), "K'Sante": (_T,),
    "Kai'Sa": (_B,), "Kalista": (_B,), "Karma": (_S, _M), "Karthus": (_J,),
    "Kassadin": (_M,), "Katarina": (_M,), "Kayle": (_T,), "Kayn": (_J,),
    "Kennen": (_T,), "Kha'Zix": (_J,), "Kindred": (_J,), "Kled": (_T,),
    "Kog'Maw": (_B,), "LeBlanc": (_M,), "Lee Sin": (_J,), "Leona": (_S,),
    "Lillia": (_J,), "Lissandra": (_M,), "Lucian": (_B, _M), "Lulu": (_S,),
    "Lux": (_S, _M), "Malphite": (_T,), "Malzahar": (_M,), "Maokai": (_J, _S),
    "Master Yi": (_J,), "Mel": (_M, _S), "Milio": (_S,), "Miss Fortune": (_B,),
    "Mordekaiser": (_T,), "Morgana": (_S,), "Naafiri": (_M,), "Nami": (_S,),
    "Nasus": (_T,), "Nautilus": (_S,), "Neeko": (_M, _S), "Nidalee": (_J,),
    "Nilah": (_B,), "Nocturne": (_J,), "Nunu & Willump": (_J,), "Olaf": (_T, _J),
    "Orianna": (_M,), "Ornn": (_T,), "Pantheon": (_J, _S, _T), "Poppy": (_J, _S, _T),
    "Pyke": (_S,), "Qiyana": (_M, _J), "Quinn": (_T,), "Rakan": (_S,),
    "Rammus": (_J,), "Rek'Sai": (_J,), "Rell": (_S,), "Renata Glasc": (_S,),
    "Renekton": (_T,), "Rengar": (_J, _T), "Riven": (_T,), "Rumble": (_T, _J),
    "Ryze": (_M, _T), "Samira": (_B,), "Sejuani": (_J,), "Senna": (_S, _B),
    "Seraphine": (_S, _B), "Sett": (_T, _S), "Shaco": (_J,), "Shen": (_T, _S),
    "Shyvana": (_J,), "Singed": (_T,), "Sion": (_T,), "Sivir": (_B,),
    "Skarner": (_J, _T), "Smolder": (_B,), "Sona": (_S,), "Soraka": (_S,),
    "Swain": (_S, _M), "Sylas": (_M, _J), "Syndra": (_M,), "Tahm Kench": (_S, _T),
    "Taliyah": (_M, _J), "Talon": (_M, _J), "Taric": (_S,), "Teemo": (_T,),
    "Thresh": (_S,), "Tristana": (_M, _B), "Trundle": (_J, _T), "Tryndamere": (_T,),
    "Twisted Fate": (_M,), "Twitch": (_B,), "Udyr": (_J,), "Urgot": (_T,),
    "Varus": (_B,), "Vayne": (_B, _T), "Veigar": (_M,), "Vel'Koz": (_S, _M),
    "Vex": (_M,), "Vi": (_J,), "Viego": (_J,), "Viktor": (_M,),
    "Vladimir": (_M, _T), "Volibear": (_J, _T), "Warwick": (_J,), "Wukong": (_J, _T),
    "Xayah": (_B,), "Xerath": (_M, _S), "Xin Zhao": (_J,), "Yasuo": (_M, _T, _B),
    "Yone": (_M, _T), "Yorick": (_T,), "Yuumi": (_S,), "Yunara": (_B,),
    "Zac": (_J,), "Zed": (_M,), "Zeri": (_B,), "Ziggs": (_B, _M),
    "Zilean": (_S,), "Zoe": (_M,), "Zyra": (_S, _J), "Zaahen": (_T,),
}


def roles_for(name: str) -> tuple[str, ...]:
    return CHAMPION_ROLES.get(name, ROLES)


def assign_roles(champions: list[str]) -> dict[str, str]:
    """Assign each of up to five picks to a distinct role.

    Tries every role permutation and keeps the one where champions sit in their
    most natural role (lower index in their role tuple = better). Champions
    whose role cannot be placed fall back to their primary role.
    """
    from itertools import permutations

    champs = list(champions)[:5]
    best: tuple[int, tuple[str, ...]] | None = None
    for perm in permutations(ROLES, len(champs)):
        cost = 0
        for champ, role in zip(champs, perm):
            options = roles_for(champ)
            cost += options.index(role) if role in options else 10
        if best is None or cost < best[0]:
            best = (cost, perm)
    if best is None:
        return {}
    return dict(zip(champs, best[1]))
