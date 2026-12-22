import json
from pathlib import Path
import requests
from sqlalchemy import (CheckConstraint, Column, ForeignKey, Integer, MetaData, String,
                        Table, UniqueConstraint, create_engine, delete, event, func,
                        insert, select)
from sqlalchemy.dialects.sqlite import insert as upsert

engine = create_engine("sqlite:///pokedex.db")

@event.listens_for(engine, "connect")
def activer_fk(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")

metadata = MetaData()
pokemon = Table("pokemon", metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("nom", String, nullable=False, unique=True),
    Column("taille", Integer, nullable=False),
    Column("poids", Integer, nullable=False))
types = Table("types", metadata,
    Column("id", Integer, primary_key=True),
    Column("nom", String, nullable=False, unique=True))
pokemon_types = Table("pokemon_types", metadata,
    Column("pokemon_id", ForeignKey("pokemon.id", ondelete="CASCADE"), primary_key=True),
    Column("slot", Integer, primary_key=True),
    Column("type_id", ForeignKey("types.id"), nullable=False))
stats = Table("stats", metadata,
    Column("pokemon_id", ForeignKey("pokemon.id", ondelete="CASCADE"), primary_key=True),
    Column("nom", String, primary_key=True),
    Column("valeur", Integer, nullable=False))
equipes = Table("equipes", metadata,
    Column("id", Integer, primary_key=True),
    Column("nom", String, nullable=False, unique=True))
membres = Table("membres", metadata,
    Column("equipe_id", ForeignKey("equipes.id", ondelete="CASCADE"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("pokemon_id", ForeignKey("pokemon.id"), nullable=False),
    UniqueConstraint("equipe_id", "pokemon_id"),
    CheckConstraint("position BETWEEN 1 AND 6"))

CACHE = Path("cache")
session = requests.Session()

def telecharger(numero):
    fichier = CACHE / f"{numero}.json"
    if fichier.exists():
        return json.loads(fichier.read_text(encoding="utf-8"))
    r = session.get(f"https://pokeapi.co/api/v2/pokemon/{numero}", timeout=10)
    r.raise_for_status()
    data = r.json()
    CACHE.mkdir(exist_ok=True)
    fichier.write_text(json.dumps(data), encoding="utf-8")
    return data

def enregistrer(conn, d):
    stmt = upsert(pokemon).values(id=d["id"], nom=d["name"],
                                  taille=d["height"], poids=d["weight"])
    conn.execute(stmt.on_conflict_do_update(
        index_elements=["id"],
        set_={c: stmt.excluded[c] for c in ("nom", "taille", "poids")}))
    conn.execute(delete(pokemon_types).where(pokemon_types.c.pokemon_id == d["id"]))
    for t in d["types"]:
        nom = t["type"]["name"]
        conn.execute(upsert(types).values(nom=nom).on_conflict_do_nothing())
        type_id = conn.execute(select(types.c.id).where(types.c.nom == nom)).scalar_one()
        conn.execute(insert(pokemon_types).values(
            pokemon_id=d["id"], slot=t["slot"], type_id=type_id))
    conn.execute(delete(stats).where(stats.c.pokemon_id == d["id"]))
    conn.execute(insert(stats), [
        {"pokemon_id": d["id"], "nom": s["stat"]["name"], "valeur": s["base_stat"]}
        for s in d["stats"]])

def importer(debut=1, fin=151):
    echecs = []
    for n in range(debut, fin + 1):
        try:
            data = telecharger(n)
            with engine.begin() as conn:
                enregistrer(conn, data)
        except requests.RequestException as e:
            echecs.append((n, str(e)))
    print(f"{fin - debut + 1 - len(echecs)} importés, {len(echecs)} échecs {echecs}")

def requetes():
    total = func.sum(stats.c.valeur).label("total")
    moyenne = func.round(func.avg(stats.c.valeur), 1).label("moyenne")
    nb = func.count().label("nb")
    q = {
        "1. nombre": select(func.count()).select_from(pokemon),
        "2. les plus lourds": select(pokemon.c.nom, pokemon.c.poids)
            .order_by(pokemon.c.poids.desc()).limit(10),
        "3. type feu": select(pokemon.c.nom).join_from(pokemon, pokemon_types)
            .join(types).where(types.c.nom == "fire").order_by(pokemon.c.id),
        "4. nombre par type": select(types.c.nom, nb).join_from(types, pokemon_types)
            .group_by(types.c.id).order_by(nb.desc()),
        "5. top total stats": select(pokemon.c.nom, total).join_from(pokemon, stats)
            .group_by(pokemon.c.id).order_by(total.desc()).limit(10),
        "6. attaque moyenne par type": select(types.c.nom, moyenne)
            .select_from(types.join(pokemon_types).join(pokemon).join(stats))
            .where(stats.c.nom == "attack").group_by(types.c.id).order_by(moyenne.desc()),
        "7. double type": select(pokemon.c.nom).join_from(pokemon, pokemon_types)
            .group_by(pokemon.c.id).having(func.count() == 2),
    }
    moy = select(func.avg(stats.c.valeur)).where(stats.c.nom == "speed").scalar_subquery()
    q["8. plus rapides que la moyenne"] = (select(pokemon.c.nom, stats.c.valeur)
        .join_from(pokemon, stats)
        .where(stats.c.nom == "speed", stats.c.valeur > moy)
        .order_by(stats.c.valeur.desc()))
    with engine.connect() as conn:
        for titre, stmt in q.items():
            print(titre, conn.execute(stmt).all()[:10])

def creer_equipe(nom, noms_pokemon):
    if not 1 <= len(noms_pokemon) <= 6:
        raise ValueError("Une équipe compte 1 à 6 Pokémon")
    with engine.begin() as conn:   # tout ou rien
        equipe_id = conn.execute(insert(equipes).values(nom=nom)).inserted_primary_key[0]
        for position, p in enumerate(noms_pokemon, 1):
            pid = conn.execute(
                select(pokemon.c.id).where(pokemon.c.nom == p)).scalar_one_or_none()
            if pid is None:
                raise ValueError(f"Pokémon inconnu : {p}")
            conn.execute(insert(membres).values(
                equipe_id=equipe_id, position=position, pokemon_id=pid))

def afficher_equipe(nom):
    stmt = (select(membres.c.position, pokemon.c.nom)
            .select_from(equipes.join(membres).join(pokemon))
            .where(equipes.c.nom == nom).order_by(membres.c.position))
    with engine.connect() as conn:
        print(nom, conn.execute(stmt).all())

if __name__ == "__main__":
    metadata.create_all(engine)
    importer()
    requetes()
    with engine.begin() as conn:
        conn.execute(delete(equipes).where(equipes.c.nom == "Sacha"))
    creer_equipe("Sacha", ["pikachu", "bulbasaur", "charmander", "squirtle"])
    afficher_equipe("Sacha")