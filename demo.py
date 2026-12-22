import requests
from sqlalchemy import (create_engine, text,MetaData, Table, Column, Integer, String, Float, ForeignKey, UniqueConstraint, insert, select, update, delete, func)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

# Crée l'engine + activer foreing key
engine = create_engine("sqlite:///meteo.db", echo = True)

def activer_fk(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")

with engine.connect() as conn:
    print(conn.execute(text("SELECT sqlite_version()")).scalar_one())

# Crée des tables

metadata = MetaData()

villes = Table(
    'villes', metadata, 
    Column("id", Integer, primary_key=True),
    Column("nom", String(163), nullable = False, unique = True),
    Column("latitude", Float, nullable = False),
    Column("longitude", Float, nullable= False)
)

prevision = Table(
    "previsions", metadata,
    Column("id", Integer, primary_key=True),
    Column("ville_id", ForeignKey("villes.id", ondelete="CASCADE"), nullable = False),
    Column("jour", String(10), nullable = False),
    Column("t_min", Float),
    Column("t_max", Float),
    Column("pluie_mm", Float),
    UniqueConstraint("ville_id", "jour"),
)
# Attention, uniquement pour la démo.
metadata.drop_all(engine)
# Create all crée toutes mes tables directement
metadata.create_all(engine)

# Inserer des données

with engine.begin() as conn:
    res = conn.execute(insert(villes).values(nom="Testville", latitude= 0, longitude = 0))
    print("id crée :", res.inserted_primary_key[0])
    conn.execute(insert(villes),
                 [
                     {"nom": "UneAutreVille", "latitude": 1, "longitude" : 1},
                     {"nom": "EncoreAilleur", "latitude" : 2, "longitude" : 2} 
                 ]
                 )
    
# Lire des données

stmt = select(villes.c["nom"], villes.c.latitude).where(villes.columns.latitude>0).order_by(villes.c.nom)
print(stmt)
with engine.connect() as conn:
    for ligne in conn.execute(stmt):
        print(ligne.nom, ligne.latitude)

# Modifier / supprimer des données

with engine.begin() as conn:
    r = conn.execute(update(villes).where(villes.c["nom"] == "UneAutreVille").values(latitude = 10))
    print("modifiées :", r.rowcount)

    r = conn.execute(delete(villes))
    print("supprimées :", r.rowcount)


# Call API 

def chercher_ville(nom):
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": nom, "count":1, "language": "fr"}, timeout = 10)
    r.raise_for_status()

    resultats = r.json().get("results")

    if not resultats:
        raise ValueError(f"Ville introuvable : {nom}")
    res = resultats[0]
    return {"nom": res["name"], "latitude": res["latitude"], "longitude": res["longitude"]}

def chercher_previsions(latitude, longitude):
    r = requests.get("https://api.open-meteo.com/v1/forecast", params= {
        "latitude": latitude,
        "longitude": longitude, 
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_sum",
        "timezone":"auto"
    }, timeout= 10)
    r.raise_for_status()
    d = r.json()["daily"]
    return[{"jour": j, "t_min":mi, "t_max": ma, "pluie_mm": p}
           for j, mi, ma, p in zip(d["time"], d["temperature_2m_min"], d["temperature_2m_max"], d["precipitation_sum"])
           ]

print(chercher_ville("Bierwart"))
print(chercher_previsions(50.55601, 5.03633))

def importer(nom):
    ville = chercher_ville(nom)
    jours = chercher_previsions(ville["latitude"], ville["longitude"])
    with engine.begin() as conn:
        stmt = sqlite_insert(villes).values(ville)
        stmt = stmt.on_conflict_do_update(
            index_elements=["nom"],
            set_={
                "latitude": stmt.excluded.latitude, 
                "longitude": stmt.excluded.longitude
                })
        conn.execute(stmt)
        ville_id = conn.execute(
            select(villes.c.id).where(villes.c.nom == ville["nom"])).scalar_one()
        stmt = sqlite_insert(prevision)
        stmt = stmt.on_conflict_do_update(
            index_elements=["ville_id", "jour"],
            set_={c: stmt.excluded[c] for c in ("t_min", "t_max", "pluie_mm")})
        conn.execute(stmt, [{"ville_id": ville_id, **j} for j in jours])
    print(f"{ville['nom']} : {len(jours)} jours importés")

for nom in ["Charleroi", "Bierwart", "Bruxelles"]:
    importer(nom)
importer("Charleroi")

stmt = (
    select(villes.c.nom, 
           func.count(prevision.c.id).label("nb_jours"),
           func.round(func.avg(prevision.c.t_max),1).label("moy_max"),
           func.round(func.sum(prevision.c.pluie_mm), 1).label("pluie")
           ).join_from(villes, prevision)
           .group_by(villes.c.id)
           .order_by(func.sum(prevision.c.pluie_mm).desc())
)

with engine.connect() as conn:
    for i in conn.execute(stmt).mappings():
        print(dict(i))