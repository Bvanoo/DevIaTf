from sqlalchemy import (create_engine, text,MetaData, Table, Column, Integer, String, Float, ForeignKey, UniqueConstraint, insert, select, update, delete)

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


